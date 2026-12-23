"""Independent operator tasks across technology, bias, modes and saved queries.

Questions were recorded before execution. These controls check useful answers
and retained limits on actual source circuits; they establish no electrical
equivalence and are separate from each producer's own implementation controls.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from spice_canonical.canonical_netlist import BlackBox, Circuit, Connection, Device, Parameter
from netlist_decomposition.analysis import analyze_circuit, load_analysis, save_analysis
from netlist_decomposition.bias_networks import explain_bias, trace_bias
from netlist_decomposition.control_drivers import ChannelModel, bind_control_logic, explain_control_driver
from netlist_decomposition.device_capabilities import device_capabilities
from netlist_decomposition.logic import LogicCellContract, LogicOutput, evaluate_logic, export_combinational_verilog
from netlist_decomposition.modes import mode_views
from netlist_decomposition.mos_interfaces import resolve_mos_terminals
from netlist_decomposition.relation_queries import typed_paths
from netlist_decomposition.stage_graph import build_stage_graph, control_loop_candidates
from netlist_decomposition.technology import TechnologyRegistry, load_technology, resolve_technology
from recognition_corpus import cases, prepare


def json_value(value):
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    if isinstance(value, Path):
        return str(value)
    raise TypeError(type(value).__name__)


def opaque(name, cell, pins, nets, *, positional=False):
    return Device(name, cell,
        tuple(Connection(f"@{i}" if positional else pin, net) for i, (pin, net) in enumerate(zip(pins, nets), 1)),
        (), BlackBox(cell, "positional" if positional else "named"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    checks, observations, saved = [], [], {}

    def check(name, value):
        checks.append({"name": name, "passed": bool(value)})

    def rejects(name, action):
        try:
            action()
        except (ValueError, TypeError):
            check(name, True)
        else:
            check(name, False)

    def remember(key, analysis):
        path = args.output / (key.replace("/", "--") + ".analysis.json")
        save_analysis(analysis, path)
        saved[key] = (path, analysis)

    inventory = {c["id"]: c for c in cases(UNIT.parent, include_reserve=True)}
    passive = load_technology(UNIT / "examples/technology/sky130-passives.toml")
    source_hashes = {}
    for key in ("ldo/sky130_ldo_rl", "regulator/sky130-rl-parent-fixture"):
        case = inventory[key]
        circuit, source = prepare(case["path"], case)
        source_hashes[str(case["path"])] = hashlib.sha256(Path(case["path"]).read_bytes()).hexdigest()
        a = analyze_circuit(circuit, vdd_nets=case["vdd_nets"], vss_nets=case["vss_nets"], technology=passive,
                            source_evidence=source, include_logic=False)
        resolution = a.technology_resolution
        remember(key, a)
        check(key + "/literal_scope_is_original", resolution.literal_circuit == circuit)
        check(key + "/every_physical_occurrence_retained", tuple(d.name for d in circuit.devices) == tuple(d.name for d in a.circuit.devices))
        check(key + "/extraction_not_truncated", not source["truncated"])
        prefixes = ("",) if key.startswith("ldo/") else ("x1/", "x2/")
        bindings = {b.device: b for b in resolution.bindings}
        expected = {frozenset((p + "XRfb", p + "XCfb")) for p in prefixes}
        check(key + "/exact_series_RC_recovered", {t.members for t in a.tags if t.kind == "series_rc"} == expected)
        for p in prefixes:
            resistor, capacitor = bindings[p + "XRfb"], bindings[p + "XCfb"]
            physical = {t.pin: t.net for t in resistor.terminals}
            core = {c.pin: c.net for c in resistor.functional_connections}
            check(key + "/" + p + "resistor_first_two_only", core == {"p": physical["r0"], "n": physical["r1"]}
                  and resistor.ancillary[0].net == physical["b"])
            check(key + "/" + p + "substrate_not_an_edge", all(e.device != resistor.device or
                  {e.source, e.target} == set(core.values()) for e in a.bias_network.dependencies))
            check(key + "/" + p + "opaque_body_not_opened", len(resistor.terminals) == 3
                  and len(capacitor.terminals) == 2 and all(d.name in {x.name for x in circuit.devices} for d in a.circuit.devices))
        if key.startswith("ldo/"):
            check(key + "/source_endpoint_roles", {c.pin: c.net for c in bindings["XRfb"].functional_connections} == {"p": "net2", "n": "net1"}
                  and {c.pin: c.net for c in bindings["XCfb"].functional_connections} == {"p": "net2", "n": "vreg"})
        graph = build_stage_graph(a)
        loops = control_loop_candidates(graph)
        if key.startswith("regulator/"):
            check(key + "/actual_vreg_return_visible", any(any(e.output_net == "vreg" for e in l.edges) for l in loops.candidates))
            ac_graph = build_stage_graph(a, analysis_mode="ac")
            ac_loops = control_loop_candidates(ac_graph)
            check(key + "/AC_excited_probe_not_wire", all("Vprobe1" not in s.members for e in ac_graph.edges for s in e.steps))
            check(key + "/separate_local_RC_loop_retained", any(any(e.output_net == "vreg1" and
                  {m for s in e.steps for m in s.members} == {"x2/XRfb", "x2/XCfb"}
                  for e in l.edges) for l in ac_loops.candidates))
            check(key + "/DC_probe_identity_preserved", any("Vprobe1" in s.members and s.kind == "zero_dc_probe"
                  and s.assumptions for e in graph.edges for s in e.steps))
        observations.append({"question": "PU01", "case": key, "bindings": [asdict(b) for b in resolution.bindings],
            "diagnostics": source["diagnostics"], "loops": asdict(loops), "graph_issues": [asdict(i) for i in graph.issues]})

    # Own exact six-contact catalogue, independent of the author's seven-pin
    # example. No model bodies, includes, or circuit-dependent annotations.
    catalog = args.output / "six-contact-review.toml"
    entries = ['schema_version = 1\nname = "Independent six-contact and source-body review"\n']
    for identity, polarity in (("opaque_n", "n"), ("opaque_p", "p")):
        for variant, pins, roles in (
            ("six", ('D', 'G', 'S', 'B', 'PW', 'NW'), ('drain', 'gate', 'source', 'body', 'pwell', 'nwell')),
            ("three", ('D', 'G', 'S'), ('drain', 'gate', 'source')),
        ):
            entries.append(f'''\n[[devices]]
identity = "{identity}"
variant = "{variant}"
kind = "mos"
polarity = "{polarity}"
family = "cmos"
channel_behavior = "ideal_bidirectional"
pins = {json.dumps(pins)}
roles = {json.dumps(roles)}
provenance = "Independent authored exact interface and ideal-channel authority; wells remain unqualified"
''')
            if variant == "three":
                entries.append('''
[[devices.voltage_limits]]
positive_role = "body"
negative_role = "source"
minimum = "0"
maximum = "0"
basis = "User absent-body source tie, not a process voltage rating"
''')
    catalog.write_text("".join(entries))
    registry = load_technology(catalog)
    six = Circuit("six_contact_inverter", ("a", "y", "hi", "lo", "pw_n", "nw_n", "pw_p", "nw_p"), (
        opaque("XN", "opaque_n", ("D", "G", "S", "B", "PW", "NW"), ("y", "a", "lo", "lo", "pw_n", "nw_n"), positional=True),
        opaque("XP", "opaque_p", ("D", "G", "S", "B", "PW", "NW"), ("y", "a", "hi", "hi", "pw_p", "nw_p")),
    ))
    well = analyze_circuit(six, technology=registry, vdd_nets=("hi",), vss_nets=("lo",), include_hdl=True)
    remember("authored/six-contact", well)
    check("PU02/six_physical_contacts_retained", well.technology_resolution.literal_circuit == six
          and all(len(b.terminals) == 6 for b in well.technology_resolution.bindings))
    for device in well.circuit.devices:
        terminals = resolve_mos_terminals(device)
        suffix = "n" if device.name == "XN" else "p"
        check("PU02/independent_regions/" + device.name, len(device.connections) == 6 and terminals.body == terminals.source
              and terminals.body_basis == "explicit_terminal" and terminals.pwell == "pw_" + suffix and terminals.nwell == "nw_" + suffix)
    result = well.logic_views[0].result
    check("PU02/local_table_retained", any(g.outputs[0].table == (1, 0) for g in result.gates))
    check("PU02/unproved_wells_visible", any(i.code == "unproved_well_domain" for i in result.unresolved))
    check("PU02/no_well_qualified_HDL", well.logic_views[0].hdl is None or not well.logic_views[0].hdl.included_gates)
    rejects("PU02/no_well_qualified_evaluation", lambda: evaluate_logic(result, {"a": 0}))
    well_view = well.logic_views[0].control_view
    check("PU02/analysis_bound_controls_available", well_view is not None)
    check("PU02/no_well_qualified_driver", explain_control_driver(well_view, "y").status == "unresolved")
    simple = Circuit("three_contact_inverter", ("a", "y", "hi", "lo"), (
        opaque("XN", "opaque_n", ("D", "G", "S"), ("y", "a", "lo")),
        opaque("XP", "opaque_p", ("D", "G", "S"), ("y", "a", "hi")),
    ))
    simple_a = analyze_circuit(simple, technology=registry, vdd_nets=("hi",), vss_nets=("lo",), include_hdl=True)
    remember("authored/three-contact", simple_a)
    check("PU02/absent_body_automatic", all(b.body_basis == "implicit_source_tie" and b.effective_body ==
          next(c.net for c in b.functional_connections if c.pin == "s") for b in simple_a.technology_resolution.bindings))
    check("PU02/ordinary_inverter_usable", evaluate_logic(simple_a.logic_views[0].result, {"a": 0})["y"] == 1
          and evaluate_logic(simple_a.logic_views[0].result, {"a": 1})["y"] == 0 and simple_a.logic_views[0].hdl.complete)
    switched = replace(simple, name="catalog_inverter_controls_native_switch", pins=(*simple.pins, "bias_node"), devices=(*simple.devices,
        Device("Mclamp", "nmos", (Connection("d", "bias_node"), Connection("g", "y"), Connection("s", "lo")))))
    switched_a = analyze_circuit(switched, technology=registry, vdd_nets=("hi",), vss_nets=("lo",))
    switched_modes = mode_views(switched_a)
    remember("authored/automatic-mode-driver", switched_a)
    check("PU06/automatic_recognized_driver", switched_modes.inputs == ("a",) and len(switched_modes.modes) == 2
          and {(v[0], c.state) for m in switched_modes.modes for v in m.guard.valuations
               for c in m.channels if c.device == "Mclamp"} == {(0, "conducting"), (1, "open")})
    caps = device_capabilities(simple_a.circuit, profiles=simple_a.technology_resolution.capability_profiles)
    check("PU04/effective_body_limits_preserved", len(caps) == 2 and all(c.net("body") == c.net("source") and
          len(c.voltage_limits) == 1 and c.voltage_limits[0].positive_role == "body" for c in caps))
    override = replace(six, devices=(replace(six.devices[0], connections=tuple(replace(c, net="body_override") if c.pin == "@4" else c for c in six.devices[0].connections)), six.devices[1]))
    override_r = resolve_technology(override, registry)
    check("PU02/explicit_body_overrides_convention", override_r.bindings[0].effective_body == "body_override"
          and override_r.bindings[0].body_basis == "explicit_terminal")

    base = next(c for c in registry.contracts if c.identity == "opaque_n" and c.variant == "three")
    for native in ("vdmos", "bjt"):
        literal = replace(simple, devices=(replace(simple.devices[0], type=native),))
        conflict = resolve_technology(literal, registry)
        check("PU04/native_family_conflict/" + native, bool(conflict.issues) and not conflict.bindings
              and conflict.functional_circuit == literal)
    malformed = replace(simple, devices=(replace(simple.devices[0], connections=simple.devices[0].connections[:-1]),))
    bad = resolve_technology(malformed, registry)
    check("PU04/wrong_arity_retained_unresolved", bool(bad.issues) and bad.functional_circuit == malformed)
    rejects("PU04/duplicate_channel_role_rejected", lambda: replace(base, roles=("drain", "gate", "drain")))
    alternate = replace(base, variant="alternate", pins=("DD", "GG", "SS"))
    ambiguous = TechnologyRegistry("ambiguous independent review", (base, alternate))
    positional = Circuit("ambiguous", (), (opaque("X", "opaque_n", base.pins, ("d", "g", "s"), positional=True),))
    check("PU04/positional_variant_not_guessed", resolve_technology(positional, ambiguous).issues[0].code == "ambiguous_interface")
    check("PU04/explicit_variant_usable", bool(resolve_technology(positional, ambiguous, variants={"X": "alternate"}).bindings))
    invalid = args.output / "invalid-review.toml"
    invalid.write_text('schema_version=1\nname="invalid review"\ndevices=[]\nexecute="must remain data"\n')
    rejects("PU04/unknown_schema_field_rejected", lambda: load_technology(invalid))
    observations.append({"question": "PU02+PU04", "case": "authored/six-contact", "resolution": well.technology_resolution.to_dict(),
                         "logic_issues": [asdict(i) for i in result.unresolved]})

    contract = LogicCellContract("review_inv", ("A", "Y", "VP", "VN"), ("A",), (LogicOutput("Y", (1, 0)),),
        ("VP",), ("VN",), "Independent exact reviewed inverter contract; no hidden internals")
    mixed = Circuit("digital_boundary_review", ("input", "enable", "unknown_input", "unknown", "hi", "lo"), (
        opaque("Xknown", contract.cell, contract.pins, ("input", "enable", "hi", "lo"), positional=True),
        opaque("Xunreviewed", "review_inv_unreviewed", contract.pins, ("unknown_input", "unknown", "hi", "lo")),
    ))
    digital = analyze_circuit(mixed, library=(contract,), vdd_nets=("hi",), vss_nets=("lo",))
    remember("authored/digital-front", digital)
    front = digital.digital_front
    check("PU05/exact_cell_only", tuple(c.instance for c in front.cells) == ("Xknown",) and front.remainder == ("Xunreviewed",))
    check("PU05/every_physical_port_retained", all(a.connections == b.connections for a, b in zip(mixed.devices, front.analog_circuit.devices)))
    check("PU05/known_boundary_explicit", front.analog_circuit.devices[0].type == "recognized_digital_boundary"
          and front.analog_circuit.devices[1] == mixed.devices[1])
    driver = explain_control_driver(front.control_view, "enable")
    check("PU05/bound_control_function", driver.status == "proved_from_binary_ports" and driver.table == (1, 0) and driver.inputs == ("input",))
    observations.append({"question": "PU05", "cells": [asdict(c) for c in front.cells], "remainder": front.remainder,
                         "driver": driver.to_dict()})

    key = "parallel/sw_002_chopper_diff"
    case = inventory[key]
    circuit, source = prepare(case["path"], case)
    source_hashes[str(case["path"])] = hashlib.sha256(Path(case["path"]).read_bytes()).hexdigest()
    chop = analyze_circuit(circuit, vdd_nets=case["vdd_nets"], vss_nets=case["vss_nets"], source_evidence=source)
    remember(key, chop)
    authorities = tuple(ChannelModel(identity, kind, "Independent ideal-channel scenario; no process electrical qualification")
        for identity, kind in (("sg13_lv_nmos", "nmos"), ("sg13_lv_pmos", "pmos")))
    mode = mode_views(chop, binary_inputs=("vctl", "vctl_not"), channel_models=authorities)
    per_assignment = {values: row for row in mode.modes for values in row.guard.valuations}
    check("PU06/all_four_phase_combinations_retained", set(per_assignment) == {(0, 0), (0, 1), (1, 0), (1, 1)})
    ports = {"va_p", "va_n", "vb_p", "vb_n"}
    connections = lambda row: {frozenset(c.nets) & ports for c in row.connections if len(set(c.nets) & ports) > 1}
    check("PU06/straight_phase", connections(per_assignment[(1, 0)]) == {frozenset(("va_p", "vb_p")), frozenset(("va_n", "vb_n"))})
    check("PU06/crossed_phase", connections(per_assignment[(0, 1)]) == {frozenset(("va_p", "vb_n")), frozenset(("va_n", "vb_p"))})
    check("PU06/no_complementary_phase_assumption", all(connections(per_assignment[v]) == {frozenset(ports)} for v in ((0, 0), (1, 1))))
    unmodeled = mode_views(chop, binary_inputs=("vctl", "vctl_not"))
    check("PU06/no_named_model_authority_no_conduction", all(c.state == "unknown" for m in unmodeled.modes for c in m.channels)
          and all(not m.connections for m in unmodeled.modes))
    unconditioned = mode_views(chop, channel_models=authorities)
    check("PU06/no_phase_values_guessed", all(c.state == "unknown" for m in unconditioned.modes for c in m.channels))
    observations.append({"question": "PU06", "case": key, "modes": mode.to_dict()})

    key = "additional/infineon-vcomp-amplifier"
    case = inventory[key]
    circuit, source = prepare(case["path"], case)
    source_hashes[str(case["path"])] = hashlib.sha256(Path(case["path"]).read_bytes()).hexdigest()
    bias = analyze_circuit(circuit, vdd_nets=case["vdd_nets"], vss_nets=case["vss_nets"], source_evidence=source)
    remember(key, bias)
    question = explain_bias(bias.bias_network, "ibn_2u5_ai")
    check("PU03/automatic_current_boundary", any(b.kind == "external_current_path" and b.net == "ibn_2u5_ai" for b in bias.bias_network.boundaries))
    check("PU03/no_fixed_bias_claim", question.fixed_bias == "unproved")

    # Save/load and downstream queries must function when every source/producer
    # route is unavailable. These patches are independent of decoder internals.
    producers = (
        "spice_canonical.canonical_netlist.from_file", "spice_canonical.canonical_netlist.from_text",
        "netlist_decomposition.analysis.decompose", "netlist_decomposition.analysis.resolve_technology",
        "netlist_decomposition.analysis.discover_power_domains", "netlist_decomposition.analysis.build_bias_network",
        "netlist_decomposition.analysis.prepare_digital_front", "netlist_decomposition.logic.recognize_logic",
        "netlist_decomposition.control_drivers.recognize_logic",
    )
    with ExitStack() as stack:
        for producer in producers:
            stack.enter_context(patch(producer, side_effect=AssertionError("Saved query reran producer " + producer)))
        for key, (path, original) in saved.items():
            loaded = load_analysis(path)
            check("PU03/saved_roundtrip/" + key, loaded == original)
            check("PU03/saved_graph/" + key, build_stage_graph(loaded) == build_stage_graph(original))
            check("PU03/saved_loop/" + key, control_loop_candidates(build_stage_graph(loaded)) == control_loop_candidates(build_stage_graph(original)))
            check("PU03/saved_power/" + key, loaded.power_evidence == original.power_evidence)
            if loaded.bias_network.consumers:
                net = loaded.bias_network.consumers[0].gate
                check("PU03/saved_bias/" + key, explain_bias(loaded.bias_network, net) == explain_bias(original.bias_network, net))
            if key == "authored/digital-front":
                check("PU03/saved_driver", explain_control_driver(loaded.digital_front.control_view, "enable") == driver)
            if key == "authored/automatic-mode-driver":
                check("PU03/saved_automatic_mode_driver", mode_views(loaded) == switched_modes)
            if key == "parallel/sw_002_chopper_diff":
                check("PU03/saved_modes", mode_views(loaded, binary_inputs=("vctl", "vctl_not"), channel_models=authorities) == mode)
                actual = typed_paths(loaded, "va_p", "vb_p", space="net", kinds=("switch",), controls={"vctl": 1, "vctl_not": 0})
                check("PU03/saved_conditional_paths", bool(actual.paths) and all(p.conditions for p in actual.paths))

    output = {
        "date": "2026-10-05", "scope": "Independent operator review against prospective questions; no electrical qualification or universal accuracy claim",
        "passed": sum(c["passed"] for c in checks), "total": len(checks), "checks": checks, "observations": observations,
        "question_sha256": hashlib.sha256((args.output / "questions.json").read_bytes()).hexdigest(),
        "sources": source_hashes,
        "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in (
            Path(__file__), *[UNIT / "src/netlist_decomposition" / (name + ".py") for name in
                ("technology", "analysis", "bias_networks", "digital_frontend", "modes", "stage_graph", "logic", "control_drivers")])},
        "limits": ["Source metadata and explicit reviewed interface/model contracts remain authority.",
                   "Authored contacts test projection and uncertainty, not a foundry process.",
                   "Stage loops retain unresolved sign, operating point and stability.",
                   "Chopper phases are query conditions; no nonoverlap, sampled voltage or timing is inferred."]}
    path = args.output / "controls.json"
    path.write_text(json.dumps(output, indent=2, default=json_value) + "\n")
    first = args.output / "first-use.json"
    if not first.exists():
        first.write_text(path.read_text())
    print(f"{output['passed']}/{output['total']} pass")
    for row in checks:
        if not row["passed"]:
            print("FAIL", row["name"])
    return int(output["passed"] != output["total"])


if __name__ == "__main__":
    raise SystemExit(main())
