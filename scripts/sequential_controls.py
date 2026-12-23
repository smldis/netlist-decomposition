"""Bounded state contracts checked against independently pinned upstream UDPs.

Binary settled transitions are exhaustive over prior state, prior/current event,
data and reset. X/Z controls are separately conservative, not claimed equivalent
to every upstream four-state pessimism-reduction row.
"""
from __future__ import annotations
import argparse
from dataclasses import replace
import hashlib
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / 'src'))
from spice_canonical.canonical_netlist import Circuit, Device, Connection, BlackBox
from netlist_decomposition.sequential import (build_sky130_sequential_library, recognize_sequential,
    step_sequential, export_sequential_verilog)
from netlist_decomposition.logic import LogicExportError


def occurrence(contract, name='X', *, positional=False, low='vss', high='vdd', signals=None):
    signals = signals or {}
    pins = [(p, high if p in contract.high_pins else low if p in contract.low_pins else signals.get(p, p)) for p in contract.pins]
    if positional:
        pins = [(f'@{i}', n) for i, (_, n) in enumerate(pins, 1)][::-1]
    return Device(name, contract.cell, tuple(Connection(*p) for p in pins), black_box=BlackBox(contract.cell, 'positional' if positional else 'named'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--iverilog', required=True)
    parser.add_argument('--vvp', required=True)
    parser.add_argument('--sources', type=Path, default=UNIT / 'evaluation/runs/2026-10-05-pipeline-expansion/digital/upstream')
    args = parser.parse_args(); args.output.mkdir(parents=True, exist_ok=True)
    contracts = build_sky130_sequential_library(args.sources)
    checks, examples, commands = [], {}, []
    def check(name, value): checks.append({'name': name, 'passed': bool(value)})
    def rejects(name, action):
        try: action()
        except (ValueError, TypeError, LogicExportError): check(name, True)
        else: check(name, False)
    def identify(circuit): return recognize_sequential(circuit, library=contracts, vdd_nets=('vdd', 'vdd2'), vss_nets=('vss', 'vss2'))
    for contract in contracts:
        short = 'dff' if contract.kind == 'dff_posedge' else 'latch'
        circuit = Circuit(short, (*contract.inputs, 'Q', 'vdd', 'vss'), (occurrence(contract),))
        result = identify(circuit); cell, = result.cells
        check(short + '/known_exact_identity', cell.contract == contract and not result.remainder)
        positional = identify(replace(circuit, devices=(occurrence(contract, positional=True),)))
        check(short + '/scrambled_ordinal_binding', positional.cells[0].bindings == cell.bindings)
        generic = identify(replace(circuit, devices=(replace(circuit.devices[0], type='subcircuit'),)))
        check(short + '/generic_preserved_subcircuit', generic.cells == result.cells)
        hdl = export_sequential_verilog(result, module_name='derived_state', require_complete=True)
        check(short + '/complete_hdl', hdl.complete and hdl.included == ('X',))
        folder = args.output / short; folder.mkdir(exist_ok=True)
        (folder / 'derived.v').write_text(hdl.verilog)
        (folder / 'export.json').write_text(json.dumps(hdl.to_dict(), indent=2) + '\n')
        names = dict(hdl.net_identifiers)
        signals = {p: p for p in contract.inputs}
        bench = ['`timescale 1ns/1ps', 'module testbench;', 'reg ' + ', '.join(contract.inputs) + ';', 'wire observed, reference;',
            'derived_state dut (' + ', '.join(f'.{names[n]}({"observed" if n == "Q" else n})' for n in (*hdl.inputs, *hdl.outputs)) + ');',
            ('sky130_fd_sc_hd__dfrtp source (.Q(reference), .CLK(CLK), .D(D), .RESET_B(RESET_B));' if short == 'dff'
             else 'sky130_fd_sc_hd__dlxtp source (.Q(reference), .D(D), .GATE(GATE));'), 'initial begin']
        rows = []
        if short == 'dff':
            for q, old, current, data, reset in product((0, 1), repeat=5):
                expected = 0 if reset == 0 else data if old == 0 and current == 1 else q
                transition = step_sequential(contract, q, {'CLK': old}, {'CLK': current, 'D': data, 'RESET_B': reset})
                check(f'dff/python/{len(rows)}', transition.after == expected)
                bench += [f'CLK=0; D={q}; RESET_B=0; #2; RESET_B=1; #2; CLK=1; #2;',
                    f'CLK={old}; #2; D={data}; #2; RESET_B={reset}; #2; CLK={current}; #2;',
                    f'$display("ROW {len(rows)} %b %b", observed, reference);']
                rows.append({'prior_state': q, 'previous': old, 'current': current, 'data': data, 'reset_b': reset, 'expected': expected})
        else:
            for q, event, data in product((0, 1), repeat=3):
                expected = data if event else q
                transition = step_sequential(contract, q, {}, {'GATE': event, 'D': data})
                check(f'latch/python/{len(rows)}', transition.after == expected)
                bench += [f'GATE=1; D={q}; #2; GATE=0; #2; D={data}; #2; GATE={event}; #2;',
                          f'$display("ROW {len(rows)} %b %b", observed, reference);']
                rows.append({'prior_state': q, 'gate': event, 'data': data, 'expected': expected})
        bench += ['$finish;', 'end', 'endmodule', '']
        (folder / 'bench.v').write_text('\n'.join(bench))
        upstream = args.sources / ('cells/dfrtp/sky130_fd_sc_hd__dfrtp.functional.v' if short == 'dff' else 'cells/dlxtp/sky130_fd_sc_hd__dlxtp.functional.v')
        for command in ([args.iverilog, '-g2012', '-grelative-include', '-DUNIT_DELAY=', '-s', 'testbench', '-o', str(folder / 'oracle.vvp'), str(folder / 'derived.v'), str(upstream), str(folder / 'bench.v')], [args.vvp, str(folder / 'oracle.vvp')]):
            run = subprocess.run(command, text=True, capture_output=True)
            commands.append({'argv': command, 'returncode': run.returncode, 'stdout': run.stdout, 'stderr': run.stderr})
            check(short + '/command/' + Path(command[0]).name, run.returncode == 0)
            if run.returncode: raise RuntimeError(json.dumps(commands[-1]))
        observed = [line.split() for line in run.stdout.splitlines() if line.startswith('ROW ')]
        check(short + '/oracle_row_count', len(observed) == len(rows))
        for item, row in zip(observed, rows):
            check(short + '/upstream/' + item[1], item[3] == str(row['expected']))
            check(short + '/generated/' + item[1], item[2] == item[3])
            row['upstream'], row['generated'] = item[3], item[2]
        examples[short] = {'result': result.to_dict(), 'rows': rows, 'export': hdl.to_dict()}
        normal = {contract.event: 0, contract.data: 1, **({contract.reset: 1} if contract.reset else {})}
        check(short + '/unknown_initial_hold', step_sequential(contract, None, {contract.event: 0}, normal).after is None)
        check(short + '/hold_ignores_unknown_data', step_sequential(contract, 1, {contract.event: 0}, normal | {contract.data: 'x'}).after == 1)
        for value in ('x', 'z', None, True, 0.5):
            check(short + '/invalid_event/' + repr(value), step_sequential(contract, 0, {}, normal | {contract.event: value}).after is None)
        capture = normal | {contract.event: 1, contract.data: 0}
        check(short + '/unknown_initial_capture', step_sequential(contract, None, {contract.event: 0}, capture).after == 0)
        check(short + '/unknown_sampled_data', step_sequential(contract, 1, {contract.event: 0}, capture | {contract.data: 'z'}).status == 'invalid_inputs')
        if contract.reset:
            check(short + '/reset_beats_unknown_data_clock', step_sequential(contract, None, {}, {contract.reset: 0}).after == 0)
            check(short + '/unknown_reset', step_sequential(contract, 1, {}, normal | {contract.reset: 'x'}).after is None)
            check(short + '/ambiguous_clock', step_sequential(contract, 0, {}, capture).event == 'ambiguous_clock_edge')
        fake = replace(circuit, devices=(replace(circuit.devices[0], type=contract.cell + '_fake', black_box=None),))
        check(short + '/no_name_guess', not identify(fake).cells)
        check(short + '/contradictory_type', not identify(replace(circuit, devices=(replace(circuit.devices[0], type='nmos'),))).cells)
        wrong = replace(circuit, devices=(replace(circuit.devices[0], connections=circuit.devices[0].connections[:-1]),))
        check(short + '/wrong_interface', not identify(wrong).cells)
        empty = replace(circuit, devices=(replace(circuit.devices[0], connections=tuple(replace(p, net='') if p.pin == contract.data else p for p in circuit.devices[0].connections)),))
        check(short + '/empty_net', not identify(empty).cells)
        unknown = Device('opaque', 'unknown', (Connection('a', 'unrelated'),))
        partial = export_sequential_verilog(identify(replace(circuit, devices=(*circuit.devices, unknown))))
        check(short + '/partial_unknown_remainder', not partial.complete and partial.remainder == ('opaque',))
        rejects(short + '/require_complete', lambda: export_sequential_verilog(identify(replace(circuit, devices=(*circuit.devices, unknown))), require_complete=True))
        unsafe = replace(unknown, connections=(Connection('a', 'Q'),))
        rejects(short + '/malformed_gate_load', lambda: export_sequential_verilog(identify(replace(circuit, devices=(*circuit.devices, Device('incomplete','nmos',(Connection('g','Q'),)))))))
        rejects(short + '/unsafe_load', lambda: export_sequential_verilog(identify(replace(circuit, devices=(*circuit.devices, unsafe)))))
        duplicate = replace(circuit, devices=(*circuit.devices, replace(circuit.devices[0], name='Y')))
        rejects(short + '/multiple_drivers', lambda: export_sequential_verilog(identify(duplicate)))
        selfevent = replace(circuit, devices=(occurrence(contract, signals={contract.event: 'Q'}),))
        rejects(short + '/self_event', lambda: export_sequential_verilog(identify(selfevent)))
        rejects(short + '/stale_result', lambda: export_sequential_verilog(replace(result, circuit_sha256='0'*64)))
        rejects(short + '/module_keyword', lambda: export_sequential_verilog(result, module_name='logic'))
        second = occurrence(contract, 'Y', positional=True, signals={contract.data: 'Q', contract.output: 'Q2'})
        chain = identify(replace(circuit, devices=(*circuit.devices, second)))
        check(short + '/state_chain_positional_load', export_sequential_verilog(chain).complete)
        cross = identify(replace(circuit, devices=(*circuit.devices, occurrence(contract, 'Y', high='vdd2', low='vss2', signals={contract.data: 'Q', contract.output: 'Q2'}))))
        export = export_sequential_verilog(cross)
        check(short + '/domain_crossing', export.excluded == ('Y',) and any(i.code == 'unproved_state_domain_crossing' for i in export.unresolved))
    rejects('contract/reserved_primitive',lambda:replace(contracts[0],cell='vdmos'))
    sr = replace(contracts[0], cell='authored_set_reset', pins=(*contracts[0].pins, 'SET_B'), set_pin='SET_B')
    check('async/both_active_invalid', step_sequential(sr, 1, {}, {'RESET_B': 0, 'SET_B': 0}).event == 'conflicting_async_controls')
    check('async/set_authority', step_sequential(sr, None, {}, {'RESET_B': 1, 'SET_B': 0}).after == 1)
    ring = Circuit('ring', ('vdd', 'vss'), (Device('m', 'nmos', (Connection('d', 'q'), Connection('g', 'q'), Connection('s', 'vss'))),))
    check('recurrence_is_not_state', not identify(ring).cells)
    report = {'date': '2026-10-05', 'passed': sum(c['passed'] for c in checks), 'total': len(checks), 'checks': checks, 'examples': examples, 'commands': commands,
        'source_sha256': {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in (UNIT/'src/netlist_decomposition/sequential.py', Path(__file__))},
        'scope': 'Binary settled transition equivalence; conservative unknown handling separately checked; no transistor timing/electrical simulation'}
    (args.output / 'evidence.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: report[k] for k in ('passed', 'total')}))
    if report['passed'] != report['total']:
        print(json.dumps([c for c in checks if not c['passed']], indent=2)); raise SystemExit(1)

if __name__ == '__main__': main()
