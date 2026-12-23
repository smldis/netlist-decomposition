"""Authored logic controls, independent switch checks and optional HDL execution.

Use the containing ASS Python. This is a standalone structural experiment;
it neither invokes pytest nor establishes analog timing/electrical behavior.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
from itertools import product
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))

from spice_canonical.canonical_netlist import BlackBox, Circuit, Connection, Device, Parameter, from_text
from netlist_decomposition import decompose
from netlist_decomposition.logic import (
    HDLExport, LogicCellContract, LogicExportError, LogicOutput, circuit_digest,
    evaluate_logic, export_combinational_verilog, recognize_logic, verify_logic_cell,
)


def mos(name, kind, d, g, s, body=None):
    return Device(name, kind, tuple(Connection(pin, net) for pin, net in zip(
        ("d", "g", "s", "b"), (d, g, s, body or ("vdd" if kind == "pmos" else "vss")))))


def inv(prefix="", a="a", y="y"):
    return (mos(prefix + "MP", "pmos", y, a, "vdd"), mos(prefix + "MN", "nmos", y, a, "vss"))


def nand(prefix="", a="a", b="b", y="y"):
    return (mos(prefix + "MP1", "pmos", y, a, "vdd"), mos(prefix + "MP2", "pmos", y, b, "vdd"),
            mos(prefix + "MN1", "nmos", y, a, prefix + "n"), mos(prefix + "MN2", "nmos", prefix + "n", b, "vss"))


def nor(prefix="", a="a", b="b", y="y"):
    return (mos(prefix + "MP1", "pmos", y, a, prefix + "p"), mos(prefix + "MP2", "pmos", prefix + "p", b, "vdd"),
            mos(prefix + "MN1", "nmos", y, a, "vss"), mos(prefix + "MN2", "nmos", y, b, "vss"))


def aoi21():
    # Pull-down: (a AND b) OR c. Pull-up: (not a OR not b) AND not c.
    return (mos("PA", "pmos", "y", "a", "p"), mos("PB", "pmos", "y", "b", "p"),
            mos("PC", "pmos", "p", "c", "vdd"), mos("NA", "nmos", "y", "a", "n"),
            mos("NB", "nmos", "n", "b", "vss"), mos("NC", "nmos", "y", "c", "vss"))


def circuit(devices, pins=("a", "b", "c", "y", "vdd", "vss"), name="DUT"):
    return Circuit(name, pins, tuple(devices))


def recognized(c, **kwargs):
    return recognize_logic(c, vdd_nets=("vdd",), vss_nets=("vss",), **kwargs)


def reverse_channels(c):
    return replace(c, devices=tuple(replace(d, connections=tuple(
        Connection(p.pin, next(q.net for q in d.connections if q.pin == {"d": "s", "s": "d"}.get(p.pin, p.pin)))
        for p in d.connections)) for d in c.devices))


def rename(c):
    nets = dict.fromkeys(p.net for d in c.devices for p in d.connections)
    net_map = {net: f"z{len(nets)-i}" for i, net in enumerate(nets)}
    devices = tuple(replace(d, name=f"q{len(c.devices)-i}", connections=tuple(
        replace(p, net=net_map[p.net]) for p in d.connections)) for i, d in enumerate(c.devices))
    return replace(c, devices=devices, pins=tuple(net_map.get(pin, pin) for pin in c.pins)), net_map


def switch_oracle(c, inputs, outputs, assignment):
    """Independent undirected union-find over all authored switch edges.

    This does not use the recognizer's cone traversal, function table or gate
    partition. Intermediate gate controls use previously settled oracle values.
    """
    known = {"vdd": 1, "vss": 0, **assignment}
    wanted = set(outputs)
    while wanted - known.keys():
        parent = {}

        def find(x):
            parent.setdefault(x, x)
            if parent[x] != x:
                parent[x] = find(parent[x])
            return parent[x]

        def union(a, b):
            parent[find(a)] = find(b)

        unresolved_controls = set()
        for d in c.devices:
            pins = {p.pin: p.net for p in d.connections}
            if pins["g"] not in known:
                unresolved_controls.update((pins["d"], pins["s"]))
                continue
            if known[pins["g"]] == (1 if d.type == "nmos" else 0):
                union(pins["d"], pins["s"])
        updated = False
        for net in wanted - known.keys():
            if net in unresolved_controls:
                continue
            high, low = find(net) == find("vdd"), find(net) == find("vss")
            if high == low:
                raise AssertionError(f"Oracle contention/floating at {net}")
            known[net] = int(high)
            updated = True
        if not updated:
            raise AssertionError("Oracle has unresolved feedback or missing outputs")
    return {net: known[net] for net in outputs}


def compile_and_check(export: HDLExport, vectors, iverilog, vvp):
    names = dict(export.net_identifiers)
    ports = (*export.inputs, *export.outputs)
    lines = ["module tb;"]
    for net in export.inputs:
        lines.append(f"reg t_{names[net]};")
    for net in export.outputs:
        lines.append(f"wire t_{names[net]};")
    lines.append(f"{export.module} dut (" + ", ".join(f".{names[net]}(t_{names[net]})" for net in ports) + ");")
    lines.append("initial begin")
    for index, (inputs, outputs) in enumerate(vectors):
        for net in export.inputs:
            lines.append(f"t_{names[net]} = 1'b{inputs[net]};")
        lines.append("#1;")
        for net in export.outputs:
            lines.append(f"if (t_{names[net]} !== 1'b{outputs[net]}) $fatal(1, \"vector {index}: {names[net]}\");")
    lines.extend(("$display(\"PASS\");", "$finish;", "end", "endmodule"))
    with tempfile.TemporaryDirectory(prefix="ass-logic-hdl-") as path:
        root = Path(path)
        (root / "dut.v").write_text(export.verilog)
        (root / "tb.v").write_text("\n".join(lines) + "\n")
        compiled = subprocess.run([iverilog, "-g2012", "-s", "tb", "-o", str(root / "run"), str(root / "dut.v"), str(root / "tb.v")],
                                  capture_output=True, text=True, timeout=30)
        if compiled.returncode:
            raise AssertionError(compiled.stderr)
        ran = subprocess.run([vvp, str(root / "run")], capture_output=True, text=True, timeout=30)
        if ran.returncode or "PASS" not in ran.stdout:
            raise AssertionError(ran.stdout + ran.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--iverilog", default=shutil.which("iverilog"))
    parser.add_argument("--vvp", default=shutil.which("vvp"))
    args = parser.parse_args()
    results, examples = [], {}

    def check(name, condition):
        results.append({"check": name, "pass": bool(condition)})

    def fails(name, operation, kind=(ValueError, LogicExportError)):
        try:
            operation()
        except kind:
            check(name, True)
        else:
            check(name, False)

    positives = [
        ("inv", circuit(inv()), "INV", lambda x: {"y": 1 - x["a"]}),
        ("nand", circuit(nand()), "NAND", lambda x: {"y": 1 - (x["a"] & x["b"])}),
        ("nor", circuit(nor()), "NOR", lambda x: {"y": 1 - (x["a"] | x["b"])}),
        ("aoi21", circuit(aoi21()), "TRUTH_TABLE", lambda x: {"y": 1 - ((x["a"] & x["b"]) | x["c"])}),
        ("buffer", circuit(inv("first_", y="internal") + inv("last_", a="internal")), None,
         lambda x: {"internal": 1 - x["a"], "y": x["a"]}),
        ("nand_inv_nor", circuit(nand("one_", y="n1") + inv("two_", a="n1", y="n2") + nor("three_", a="n2", b="c")), None,
         lambda x: {"n1": 1 - (x["a"] & x["b"]), "n2": x["a"] & x["b"], "y": 1 - ((x["a"] & x["b"]) | x["c"])}),
        ("constant_zero", circuit(inv(a="vdd")), "TRUTH_TABLE", lambda x: {"y": 0}),
        ("constant_one", circuit(inv(a="vss")), "TRUTH_TABLE", lambda x: {"y": 1}),
    ]
    for name, c, kind, expected in positives:
        for suffix, candidate in (("", c), ("_ds_reversed", reverse_channels(c))):
            result = recognized(candidate)
            exported = export_combinational_verilog(result, require_complete=True)
            check(name + suffix + "/complete", exported.complete and not result.remainder)
            check(name + suffix + "/membership", {d.name for d in c.devices} == set().union(*(g.members for g in result.gates)))
            if kind:
                check(name + suffix + "/function", len(result.gates) == 1 and result.gates[0].function == kind)
            vectors = []
            for bits in product((0, 1), repeat=len(exported.inputs)):
                assignment = dict(zip(exported.inputs, bits))
                wanted = expected(assignment)
                actual = evaluate_logic(result, assignment)
                oracle = switch_oracle(candidate, exported.inputs, exported.outputs, assignment)
                check(name + suffix + f"/table_{bits}", actual == wanted == oracle)
                vectors.append((assignment, wanted))
            if args.iverilog and args.vvp:
                compile_and_check(exported, vectors, args.iverilog, args.vvp)
                check(name + suffix + "/hdl", True)
            other, mapping = rename(candidate)
            renamed = recognize_logic(other, vdd_nets=(mapping["vdd"],), vss_nets=(mapping["vss"],))
            for assignment, wanted in vectors:
                check(name + suffix + f"/rename_{tuple(assignment.values())}",
                      evaluate_logic(renamed, {mapping[k]: v for k, v in assignment.items()}) == {mapping[k]: v for k, v in wanted.items()})
            examples[name + suffix] = result.to_dict()

    # Each is adjacent to a supported shape; no valid Boolean output may be
    # silently invented from malformed terminals, rail or clock states.
    negatives = {
        "no_pmos": circuit(inv()[1:]),
        "no_nmos": circuit(inv()[:1]),
        "wrong_body": circuit((replace(inv()[0], connections=inv()[0].connections[:-1] + (Connection("b", "body"),)), inv()[1])),
        "empty_body": circuit((replace(inv()[0], connections=inv()[0].connections[:-1] + (Connection("b", ""),)), inv()[1])),
        "duplicate_gate": circuit((replace(inv()[0], connections=inv()[0].connections + (Connection("g", "a"),)), inv()[1])),
        "empty_terminal": circuit((replace(inv()[0], connections=(Connection("d", ""), *inv()[0].connections[1:])), inv()[1])),
        "unknown_polarity": circuit((replace(inv()[0], type="mosfet"), inv()[1])),
        "independent_gates": circuit((mos("MP", "pmos", "y", "a", "vdd"), mos("MN", "nmos", "y", "b", "vss"))),
        "nmos_to_high": circuit((inv()[0], mos("MN", "nmos", "y", "a", "vdd"))),
        "shorted_channel": circuit((inv()[0], mos("MN", "nmos", "y", "a", "y"))),
        "floating_tail": circuit((inv()[0], mos("MN", "nmos", "y", "a", "floating"))),
        "internal_port": replace(circuit(nand()), pins=("a", "b", "y", "n", "vdd", "vss")),
        "clocked_tail": circuit((inv()[0], mos("MN", "nmos", "y", "a", "n"), mos("MT", "nmos", "n", "clock", "vss"))),
        "internal_load": circuit((*nand(), Device("R", "resistor", (Connection("p", "n"), Connection("n", "vss"))))),
        "local_feedback": circuit((mos("MP", "pmos", "y", "y", "vdd"), mos("MN", "nmos", "y", "y", "vss"))),
        "output_source_load": circuit((*inv(), mos("MX", "nmos", "other", "b", "y"))),
        "output_resistor": circuit((*inv(), Device("R", "resistor", (Connection("p", "y"), Connection("n", "vss"))))),
    }
    for name, c in negatives.items():
        result = recognized(c)
        fails(name + "/no_hdl", lambda: export_combinational_verilog(result))
        check(name + "/unresolved", bool(result.unresolved))
    missing_body = circuit((replace(inv()[0], connections=inv()[0].connections[:-1]), inv()[1]))
    bodyless_result = recognized(missing_body)
    check("missing_body/source_tie_convention", export_combinational_verilog(bodyless_result, require_complete=True).complete
          and bodyless_result.gates[0].outputs[0].table == (1, 0)
          and "body_basis=implicit_source_tie:MP" in bodyless_result.gates[0].evidence)
    fails("supplies/overlap", lambda: recognize_logic(circuit(inv()), vdd_nets=("vdd",), vss_nets=("vdd",)))
    ambiguous_tags = decompose(circuit(inv()), vdd_nets=("vdd",), vss_nets=("vdd", "vss"))
    check("supplies/ambiguous_decomposition_survives", not any(t.kind == "logic_gate" for t in ambiguous_tags))
    fails("supplies/no_name_guess", lambda: export_combinational_verilog(recognize_logic(circuit(inv()))))
    fails("bounds/inputs", lambda: export_combinational_verilog(recognized(circuit(nand()), max_inputs=1)))
    fails("bounds/devices", lambda: export_combinational_verilog(recognized(circuit(nand()), max_devices=3)))
    fails("bounds/invalid", lambda: recognized(circuit(inv()), max_inputs=13))
    fails("duplicate_occurrences", lambda: recognized(circuit(inv() + inv())))

    # Explicit library contracts are independent of naming. Generic truth tables
    # support a function such as XOR without evaluating any expression strings.
    contracts = (
        LogicCellContract("opaque_17", ("I", "Y", "P", "G"), ("I",), (LogicOutput("Y", (1, 0)),), ("P",), ("G",), "authored INV contract"),
        LogicCellContract("opaque_42", ("I", "Y", "P", "G"), ("I",), (LogicOutput("Y", (0, 1)),), ("P",), ("G",), "authored BUF contract"),
        LogicCellContract("opaque_31", ("A", "B", "Y", "P", "G"), ("A", "B"), (LogicOutput("Y", (1, 1, 1, 0)),), ("P",), ("G",), "authored NAND contract"),
        LogicCellContract("opaque_32", ("A", "B", "Y", "P", "G"), ("A", "B"), (LogicOutput("Y", (1, 0, 0, 0)),), ("P",), ("G",), "authored NOR contract"),
        LogicCellContract("opaque_99", ("A", "B", "Y", "P", "G"), ("A", "B"), (LogicOutput("Y", (0, 1, 1, 0)),), ("P",), ("G",), "authored XOR table contract"),
    )

    def instance(contract, name="X", outputs=("y",), inputs=("a", "b"), positional=False):
        binding = dict(zip(contract.inputs, inputs)) | {"P": "vdd", "G": "vss"} | dict(zip((out.pin for out in contract.outputs), outputs))
        return Device(name, contract.cell, tuple(Connection(f"@{i}" if positional else pin, binding[pin])
                                                for i, pin in enumerate(contract.pins, 1)),
                      black_box=BlackBox(contract.cell, "positional" if positional else "named"))

    for contract in contracts:
        for positional in (False, True):
            name = contract.cell + ("_positional" if positional else "_named")
            inst = instance(contract, positional=positional)
            result = recognized(circuit((inst,)), library=contracts)
            exported = export_combinational_verilog(result, require_complete=True)
            check(name + "/identity", result.gates[0].members == frozenset({"X"}) and result.gates[0].cell == contract.cell)
            check(name + "/provenance", result.gates[0].provenance == (contract.provenance,))
            vectors = []
            for bits in product((0, 1), repeat=len(exported.inputs)):
                row = 0
                for bit in bits:
                    row = row * 2 + bit
                assignment = dict(zip(exported.inputs, bits))
                wanted = {"y": contract.outputs[0].table[row]}
                check(name + f"/table_{bits}", evaluate_logic(result, assignment) == wanted)
                vectors.append((assignment, wanted))
            if args.iverilog and args.vvp:
                compile_and_check(exported, vectors, args.iverilog, args.vvp)
                check(name + "/hdl", True)

    dual = LogicCellContract("both_directions", ("A", "Y", "YN", "P", "G"), ("A",),
                             (LogicOutput("Y", (0, 1)), LogicOutput("YN", (1, 0))), ("P",), ("G",),
                             "authored complementary outputs")
    multi = recognized(circuit((instance(dual, outputs=("y", "yn")),)), library=(dual,))
    check("library/multi_output", evaluate_logic(multi, {"a": 0}) == {"y": 0, "yn": 1}
          and evaluate_logic(multi, {"a": 1}) == {"y": 1, "yn": 0})
    if args.iverilog and args.vvp:
        compile_and_check(export_combinational_verilog(multi), [({"a": bit}, {"y": bit, "yn": 1-bit}) for bit in (0, 1)], args.iverilog, args.vvp)
        check("library/multi_output_hdl", True)
    tied = recognized(circuit((instance(contracts[2], inputs=("a", "a")),)), library=contracts)
    check("library/tied_inputs", evaluate_logic(tied, {"a": 0}) == {"y": 1} and evaluate_logic(tied, {"a": 1}) == {"y": 0})
    fixed = recognized(circuit((instance(contracts[2], inputs=("a", "vdd")),)), library=contracts)
    check("library/constant_input", evaluate_logic(fixed, {"a": 0}) == {"y": 1} and evaluate_logic(fixed, {"a": 1}) == {"y": 0})
    rail_broken_feedback = recognized(circuit((instance(contracts[2], inputs=("y", "vss")),)), library=contracts)
    check("library/rail_cofactor_removes_false_cycle", export_combinational_verilog(rail_broken_feedback, require_complete=True).complete
          and evaluate_logic(rail_broken_feedback, {}) == {"y": 1})
    if args.iverilog and args.vvp:
        compile_and_check(export_combinational_verilog(rail_broken_feedback), [({}, {"y": 1})], args.iverilog, args.vvp)
        check("library/rail_cofactor_hdl", True)
    if args.iverilog and args.vvp:
        compile_and_check(export_combinational_verilog(fixed), [({"a": bit}, {"y": 1-bit}) for bit in (0, 1)], args.iverilog, args.vvp)
        check("library/constant_input_hdl", True)
    aliased = recognized(circuit((instance(dual, outputs=("y", "y")),)), library=(dual,))
    fails("library/aliased_outputs", lambda: export_combinational_verilog(aliased))
    independent = LogicCellContract("independent_outputs", ("A", "B", "Y", "Z", "P", "G"), ("A", "B"),
                                     (LogicOutput("Y", (1, 1, 0, 0)), LogicOutput("Z", (1, 0, 1, 0))),
                                     ("P",), ("G",), "authored independent inverter outputs")
    local_chain = recognized(circuit((instance(independent, inputs=("a", "y"), outputs=("y", "z")),)), library=(independent,))
    check("library/output_function_dependencies", export_combinational_verilog(local_chain, require_complete=True).complete
          and evaluate_logic(local_chain, {"a": 0}) == {"y": 1, "z": 0}
          and evaluate_logic(local_chain, {"a": 1}) == {"y": 0, "z": 1})
    if args.iverilog and args.vvp:
        compile_and_check(export_combinational_verilog(local_chain), [({"a": bit}, {"y": 1-bit, "z": bit}) for bit in (0, 1)], args.iverilog, args.vvp)
        check("library/output_function_dependency_hdl", True)

    known = instance(contracts[0])
    extracted_call = from_text("* Real canonical positional interface\nX a y vdd vss opaque_17\n").top
    check("library/canonical_positional_pins", tuple(pin.pin for pin in extracted_call.devices[0].connections) == ("@1", "@2", "@3", "@4"))
    extracted_result = recognized(extracted_call, library=contracts)
    check("library/canonical_positional_function", evaluate_logic(extracted_result, {"a": 0}) == {"y": 1})
    for name, inst, library in (
        ("unknown_cell", known, ()),
        ("name_is_not_function", replace(known, type="INV", black_box=BlackBox("INV", "named")), contracts),
        ("pin_mismatch", replace(known, connections=known.connections[:-1]), contracts),
        ("duplicate_pin", replace(known, connections=known.connections + (Connection("I", "a"),)), contracts),
        ("power_mismatch", replace(known, connections=tuple(replace(p, net="unknown") if p.pin == "P" else p for p in known.connections)), contracts),
        ("output_on_rail", replace(known, connections=tuple(replace(p, net="vdd") if p.pin == "Y" else p for p in known.connections)), contracts),
        ("override", replace(known, parameters=(Parameter("f", "other"),)), contracts),
    ):
        result = recognized(circuit((inst,)), library=library)
        fails("library/" + name, lambda: export_combinational_verilog(result))
        check("library/" + name + "/remainder", result.remainder == ("X",))
    fails("library/duplicate_contract", lambda: recognized(circuit((known,)), library=(contracts[0], contracts[0])))
    fails("library/incomplete_table", lambda: replace(contracts[0], outputs=(LogicOutput("Y", (1,)),)))
    fails("library/nonbinary_table", lambda: LogicOutput("Y", (0, 2)))
    fails("library/missing_provenance", lambda: replace(contracts[0], provenance=""))

    definition = circuit(inv("first_", y="internal") + inv("last_", a="internal"),
                         pins=("a", "y", "vdd", "vss"), name="buffer_definition")
    verified = verify_logic_cell(definition, inputs=("a",), outputs=("y",), high_pins=("vdd",), low_pins=("vss",), provenance="authored full buffer definition")
    check("verified/buffer_table", verified.outputs == (LogicOutput("y", (0, 1)),))
    check("verified/digest", verified.definition_sha256 == circuit_digest(definition))
    occurrence = Device("XBUF", definition.name, tuple(Connection(pin, pin) for pin in definition.pins))
    result = recognized(circuit((occurrence,)), library=(verified,), definitions=(definition,))
    check("verified/preserved_hierarchy", result.gates[0].basis == "verified_definition" and result.gates[0].members == frozenset({"XBUF"}))
    outer = Circuit("nested_buffer", definition.pins, (occurrence,))
    nested = verify_logic_cell(outer, inputs=("a",), outputs=("y",), high_pins=("vdd",), low_pins=("vss",),
                              provenance="authored nested definition", library=(verified,), definitions=(definition,))
    outer_instance = replace(occurrence, name="XOUTER", type=outer.name)
    nested_result = recognized(circuit((outer_instance,)), library=(verified, nested), definitions=(definition, outer))
    check("verified/nested_hierarchy", nested_result.gates[0].members == frozenset({"XOUTER"})
          and nested_result.gates[0].outputs[0].table == (0, 1))
    assumed_parent = Circuit("assumed_parent", ("a", "y", "vdd", "vss"), (known,))
    conditional = verify_logic_cell(assumed_parent, inputs=("a",), outputs=("y",), high_pins=("vdd",), low_pins=("vss",),
                                   provenance="parent definition source", library=contracts)
    conditional_instance = replace(occurrence, type=assumed_parent.name)
    conditional_result = recognized(circuit((conditional_instance,)), library=(*contracts, conditional), definitions=(assumed_parent,))
    check("verified/conditional_authority_label", conditional_result.gates[0].basis == "conditional_verified_definition")
    check("verified/transitive_authority_retained", any(dep.cell == contracts[0].cell and dep.provenance == (contracts[0].provenance,)
          and dep.basis == "approved_library_contract" for dep in conditional_result.gates[0].dependencies))
    check("verified/pure_verified_dependencies", all(dep.basis == "verified_definition" for dep in nested_result.gates[0].dependencies))
    fails("verified/missing_definition", lambda: export_combinational_verilog(recognized(circuit((occurrence,)), library=(verified,))))
    altered = replace(definition, devices=definition.devices[:-1])
    fails("verified/definition_changed", lambda: export_combinational_verilog(recognized(circuit((occurrence,)), library=(verified,), definitions=(altered,))))
    fabricated = replace(verified, outputs=(LogicOutput("y", (1, 0)),))
    fails("verified/hash_does_not_prove_function", lambda: export_combinational_verilog(recognized(circuit((occurrence,)), library=(fabricated,), definitions=(definition,))))
    unverified = replace(verified, definition_sha256="")
    fails("verified/unbound_definition", lambda: export_combinational_verilog(recognized(circuit((occurrence,)), library=(unverified,), definitions=(definition,))))
    fails("verified/invalid_directions", lambda: verify_logic_cell(definition, inputs=("y",), outputs=("a",), high_pins=("vdd",), low_pins=("vss",), provenance="bad directions"))
    fails("verified/parameterized", lambda: verify_logic_cell(replace(definition, parameter_defaults=(Parameter("mode", "0"),)), inputs=("a",), outputs=("y",), high_pins=("vdd",), low_pins=("vss",), provenance="parameterized"))
    fails("verified/unknown_extra_device", lambda: verify_logic_cell(replace(definition, devices=definition.devices + (Device("R", "resistor", (Connection("p", "vdd"), Connection("n", "vss"))),)), inputs=("a",), outputs=("y",), high_pins=("vdd",), low_pins=("vss",), provenance="extra device"))

    # Realized feedback and multiple drivers block only their exported gates;
    # an independent island remains available with an explicit partial result.
    cycle = circuit(inv("first_", a="q", y="qb") + inv("last_", a="qb", y="q") + inv("good_", a="a", y="good"))
    result = recognized(cycle)
    exported = export_combinational_verilog(result)
    check("cycle/local_gates_retained", len(result.gates) == 3)
    check("cycle/partial_island", not exported.complete and exported.outputs == ("good",) and len(exported.excluded_gates) == 2)
    check("cycle/reported", any(issue.code == "combinational_cycle" for issue in exported.unresolved))
    fails("cycle/complete_refused", lambda: export_combinational_verilog(result, require_complete=True))
    double = circuit((instance(contracts[0], "X1"), instance(contracts[0], "X2"), *inv("good_", y="good")))
    result = recognized(double, library=contracts)
    exported = export_combinational_verilog(result)
    check("multidriver/partial", exported.outputs == ("good",) and any(issue.code == "multiple_logic_drivers" for issue in exported.unresolved))
    fails("multidriver/complete_refused", lambda: export_combinational_verilog(result, require_complete=True))
    dependent = circuit((*cycle.devices, *inv("after_", a="q", y="z")))
    exported = export_combinational_verilog(recognized(dependent))
    check("cycle/downstream_boundary", "q" in exported.inputs and any(b.net == "q" and b.kind == "omitted_driver_input" for b in exported.boundaries))

    # Original names cannot inject HDL syntax, even in comments. HDL ports use
    # generated identifiers and the reversible mapping is out-of-band data.
    weird = circuit(inv(a="input;\nendmodule", y="\\Y*/ comment\nmodule bad"))
    result = recognized(weird)
    exported = export_combinational_verilog(result)
    check("identifiers/mapping", set(dict(exported.net_identifiers)) == {"input;\nendmodule", "\\Y*/ comment\nmodule bad"})
    check("identifiers/no_injection", "module bad" not in exported.verilog and "input;" not in exported.verilog)
    fails("identifiers/module_keyword", lambda: export_combinational_verilog(result, module_name="module"))
    for keyword in ("uwire", "logic", "priority", "interface", "always_ff", "package", "bool", "interconnect"):
        fails("identifiers/module_keyword_" + keyword, lambda keyword=keyword: export_combinational_verilog(result, module_name=keyword))
    fails("identifiers/module_injection", lambda: export_combinational_verilog(result, module_name="ok; endmodule"))
    if args.iverilog and args.vvp:
        vectors = [({"input;\nendmodule": bit}, {"\\Y*/ comment\nmodule bad": 1 - bit}) for bit in (0, 1)]
        compile_and_check(exported, vectors, args.iverilog, args.vvp)
        check("identifiers/hdl", True)
    fails("empty/no_output", lambda: export_combinational_verilog(recognized(circuit(()))))
    result = recognized(circuit(inv()))
    fails("evaluation/missing_input", lambda: evaluate_logic(result, {}))
    fails("evaluation/nonbinary_input", lambda: evaluate_logic(result, {"a": 2}))
    detached = result.to_dict()
    detached["gates"][0]["members"].append("invented")
    check("serialization/fresh", "invented" not in result.gates[0].members)

    evidence = {
        "scope": "Authored structural and binary-switch controls; not analog electrical validation or independent accuracy",
        "source_sha256": {str(path.relative_to(UNIT)): hashlib.sha256(path.read_bytes()).hexdigest()
                          for path in (Path(__file__).resolve(), UNIT / "src/netlist_decomposition/logic.py")},
        "hdl_compiler": args.iverilog or "unavailable", "hdl_runtime": args.vvp or "unavailable",
        "checks": len(results), "passed": sum(row["pass"] for row in results), "results": results, "examples": examples,
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps({key: evidence[key] for key in ("checks", "passed", "hdl_compiler", "hdl_runtime")}))
    for row in results:
        if not row["pass"]:
            print("FAIL " + row["check"])
    return int(evidence["checks"] != evidence["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
