"""Exact library-first boundaries, residual logic, state loads and scope controls."""
from __future__ import annotations
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / 'src'))
from spice_canonical.canonical_netlist import Circuit, Device, Connection, Parameter, BlackBox
from netlist_decomposition.digital_frontend import prepare_digital_front, validate_digital_front, digital_front_candidates
from netlist_decomposition.library_profiles import build_sky130_profile
from netlist_decomposition.logic import recognize_logic, LogicOutput, LogicExportError, export_combinational_verilog
from netlist_decomposition.control_drivers import explain_control_driver, bind_control_logic, conditional_rail_clamps
from netlist_decomposition.sequential import build_sky130_sequential_library
from netlist_decomposition.analysis import analyze_circuit, save_analysis, load_analysis
from sequential_controls import occurrence


def mos(name, kind, drain, gate, source, parameters=()):
    return Device(name, kind, tuple(Connection(p,n) for p,n in (('d',drain),('g',gate),('s',source),('b',source))), parameters=parameters)

def main():
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(); args.output.mkdir(parents=True, exist_ok=True)
    profile = build_sky130_profile(UNIT / 'evaluation/fixtures/logic-library')
    state = build_sky130_sequential_library(UNIT / 'evaluation/runs/2026-10-05-pipeline-expansion/digital/upstream')
    inv = next(c for c in profile.contracts if c.cell == 'sky130_fd_sc_hd__inv_1')
    devices = (Device('INV', inv.cell, tuple(Connection(p, {'A':'a','Y':'q','VPWR':'vdd','VPB':'vdd','VGND':'vss','VNB':'vss'}[p]) for p in inv.pins), black_box=BlackBox(inv.cell,'named')),
        mos('MP','pmos','z','q','vdd'), mos('MN','nmos','z','q','vss'),
        mos('ANA','nmos','out','analog','tail'), Device('opaque','unknown',(Connection('p','other'),)))
    circuit = Circuit('front', ('a','q','z','out','analog','vdd','vss','vdd2','vss2'), devices)
    checks, examples = [], {}
    def check(name, value): checks.append({'name':name,'passed':bool(value)})
    def rejects(name, action):
        try: action()
        except (ValueError, TypeError, LogicExportError): check(name, True)
        else: check(name, False)
    def prepare(circuit, **kw): return prepare_digital_front(circuit, library=profile.contracts, definitions=profile.definitions, vdd_nets=('vdd','vdd2'), vss_nets=('vss','vss2'), **kw)
    front = prepare(circuit)
    check('library_first/exact', [c.instance for c in front.cells] == ['INV'] and len(front.library_result.gates)==1)
    from netlist_decomposition.logic import _static_gates
    def scoped_static(candidate, *args):
        if candidate == circuit: raise AssertionError('primitive search in first pass')
        return _static_gates(candidate, *args)
    with patch('netlist_decomposition.logic._static_gates', side_effect=scoped_static):
        only = recognize_logic(circuit, library=profile.contracts, definitions=profile.definitions, vdd_nets=('vdd',), vss_nets=('vss',), recognize_transistors=False)
    check('library_first/no_transistor_search', len(only.gates)==1)
    check('complete/residual_static_retained', len(front.complete_logic.gates)==2 and {g.basis for g in front.complete_logic.gates} == {'static_cmos', front.library_result.gates[0].basis})
    check('projection/all_occurrences_ports', len(front.analog_circuit.devices)==len(circuit.devices) and all(a.connections==b.connections and a.parameters==b.parameters and a.black_box==b.black_box for a,b in zip(circuit.devices, front.analog_circuit.devices)))
    check('projection/only_exact_known_mask', front.analog_circuit.devices[0].type=='recognized_digital_boundary' and front.analog_circuit.devices[1:]==circuit.devices[1:])
    check('projection/remainder', front.remainder==('MP','MN','ANA','opaque'))
    check('projection/correspondence', front.correspondence == (('INV',('INV',)),))
    check('driver/full_scope', explain_control_driver(front.control_view,'z').status=='proved_from_binary_ports')
    candidates = digital_front_candidates(front)
    check('boundary/physical_power_ports', len(candidates)==1 and len(candidates[0].nets)==len(inv.pins))
    analysis = analyze_circuit(circuit, vdd_nets=('vdd','vdd2'), vss_nets=('vss','vss2'), digital_front=front, include_hdl=True)
    check('integration/known_boundary_tag', any(t.kind=='known_digital_cell' and t.members==frozenset(('INV',)) for t in analysis.tags))
    check('integration/full_logic_view', analysis.logic_views[0].result==front.complete_logic)
    path=args.output/'front-analysis.json';save_analysis(analysis,path)
    check('integration/saved_roundtrip',load_analysis(path)==analysis)
    automatic=analyze_circuit(circuit,vdd_nets=('vdd','vdd2'),vss_nets=('vss','vss2'), library=profile.contracts,definitions=profile.definitions)
    check('integration/library_default',automatic.digital_front==front)
    examples['front']=analysis.to_dict()
    position=replace(devices[0],connections=tuple(Connection(f'@{i}', dict((p.pin,p.net) for p in devices[0].connections)[pin]) for i,pin in enumerate(inv.pins,1))[::-1],black_box=BlackBox(inv.cell,'positional'))
    check('interface/scrambled_ordinal',prepare(replace(circuit,devices=(position,*devices[1:]))).cells==front.cells)
    check('interface/generic_preserved_subcircuit',prepare(replace(circuit,devices=(replace(devices[0],type='subcircuit'),*devices[1:]))).cells==front.cells)
    for name, altered in (
        ('contradictory_type',replace(devices[0],type='nmos')),
        ('wrong_interface',replace(devices[0],connections=devices[0].connections[:-1])),
        ('wrong_power',replace(devices[0],connections=tuple(replace(p,net='analog') if p.pin=='VPB' else p for p in devices[0].connections))),
        ('instance_override',replace(devices[0],parameters=(Parameter('choice','1'),))),
        ('name_prefix',replace(devices[0],type=inv.cell+'_counterfeit',black_box=None))):
        bad=prepare(replace(circuit,devices=(altered,*devices[1:])))
        check('abstain/'+name,not bad.cells and bad.analog_circuit.devices[0]==altered)
    rejects('contract/reserved_primitive',lambda:replace(inv,cell='nmos'))
    false=replace(inv,outputs=(LogicOutput('Y',(0,1)),))
    wrong=prepare_digital_front(circuit,library=(false,),definitions=profile.definitions,vdd_nets=('vdd',),vss_nets=('vss',))
    check('abstain/false_verified_function',not wrong.cells)
    for label, corrupt in (
        ('source_name',replace(front,original_circuit=replace(circuit,name='other'))),
        ('projection_pins',replace(front,analog_circuit=replace(front.analog_circuit,pins=()))),
        ('remainder',replace(front,remainder=())),
        ('correspondence',replace(front,correspondence=())),
        ('boundary_role',replace(front,cells=(replace(front.cells[0],inputs=(('A','analog'),)),))),
        ('boundary_identity',replace(front,cells=(replace(front.cells[0],cell='fake'),))),
        ('unknown_projection',replace(front,analog_circuit=replace(front.analog_circuit,devices=front.analog_circuit.devices[:-1])))):
        rejects('scope/'+label,lambda corrupt=corrupt:validate_digital_front(circuit,corrupt))
    badload=replace(circuit,devices=(*devices,Device('load','unknown',(Connection('q','q'),))))
    loaded=prepare(badload)
    check('loading/unsafe_output_visible',any(i.code=='unresolved_output_attachment' and 'load' in i.members for i in loaded.complete_logic.unresolved))
    malformed=prepare(replace(circuit,devices=(*devices,Device('incomplete','nmos',(Connection('g','q'),)))))
    check('loading/malformed_gate_abstains',explain_control_driver(malformed.control_view,'q').status!='proved_from_binary_ports')
    check('loading/unsafe_driver_abstains',explain_control_driver(loaded.control_view,'q').status!='proved_from_binary_ports')
    for positional in (False,True):
        seq=occurrence(state[0],'FF',positional=positional,signals={'CLK':'q','D':'data','RESET_B':'reset','Q':'state'})
        mixed=replace(circuit,pins=(*circuit.pins,'data','reset','state'),devices=(*devices,seq))
        mixedfront=prepare(mixed,sequential_library=state)
        check(f'state/{positional}/separate_known_boundary',[(c.instance,c.kind) for c in mixedfront.cells]==[('INV','combinational'),('FF','sequential')])
        check(f'state/{positional}/no_combinational_state',all('FF' not in g.members for g in mixedfront.complete_logic.gates))
        check(f'state/{positional}/known_clock_load',explain_control_driver(mixedfront.control_view,'q').status=='proved_from_binary_ports')
        check(f'state/{positional}/no_state_as_binary_source',explain_control_driver(mixedfront.control_view,'state').status!='proved_from_binary_ports')
        check(f'state/{positional}/exact_input_load',mixedfront.complete_logic.input_loads[0].device=='FF')
        cross=replace(mixed,devices=(*devices,occurrence(state[0],'FF',high='vdd2',low='vss2',signals={'CLK':'q','D':'data','RESET_B':'reset','Q':'state'})))
        crossed=prepare(cross,sequential_library=state)
        check(f'state/{positional}/cross_domain_clock',any(i.code=='unproved_input_load_domain' for i in crossed.complete_logic.unresolved) and explain_control_driver(crossed.control_view,'q').status!='proved_from_binary_ports')
        binding=analyze_circuit(mixed,vdd_nets=('vdd','vdd2'),vss_nets=('vss','vss2'),digital_front=mixedfront)
        path=args.output/f'state-{positional}.json';save_analysis(binding,path)
        check(f'state/{positional}/roundtrip',load_analysis(path)==binding)
    for marker in ('technology_ancillary_roles','technology_channel_behavior'):
        value='isolation' if marker=='technology_ancillary_roles' else 'unproved'
        topology=Circuit('projected',('a','q','vdd','vss'),(mos('MP','pmos','q','a','vdd',(Parameter(marker,value),)),mos('MN','nmos','q','a','vss',(Parameter(marker,value),)),mos('CL','nmos','bias','q','vss')))
        view=bind_control_logic(topology,vdd_nets=('vdd',),vss_nets=('vss',))
        check(marker+'/local_table',len(view.result.gates)==1)
        rejects(marker+'/no_export',lambda:export_combinational_verilog(view.result))
        check(marker+'/no_driver',explain_control_driver(view,'q').status!='proved_from_binary_ports')
        check(marker+'/no_clamp',not conditional_rail_clamps(view).clamps)
    old=UNIT/'evaluation/runs/2026-10-05-body-wells/logic/native_explicit-analysis.json'
    if old.exists():
        check('preservation/historical_bound_digest',load_analysis(old).circuit.name=='body_convention')
    report={'date':'2026-10-05','passed':sum(c['passed'] for c in checks),'total':len(checks),'checks':checks,'examples':examples,
        'source_sha256':{str(p.relative_to(UNIT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (UNIT/'src/netlist_decomposition/digital_frontend.py',UNIT/'src/netlist_decomposition/logic.py',UNIT/'src/netlist_decomposition/control_drivers.py',Path(__file__))}}
    (args.output/'evidence.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:report[k] for k in ('passed','total')}))
    if report['passed']!=report['total']:
        print(json.dumps([c for c in checks if not c['passed']],indent=2));raise SystemExit(1)
if __name__=='__main__':main()
