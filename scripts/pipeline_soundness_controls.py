"""Independent structural counterexamples for the parallel pipeline expansion.

Authored stage/mirror tags are explicit consumer fixtures. Their use does not
claim that those fixtures were recognized electrical amplifiers or mirrors.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from spice_canonical.canonical_netlist import BlackBox, Circuit, Connection, Device, Parameter
from netlist_decomposition.analysis import analyze_circuit, load_analysis, save_analysis
from netlist_decomposition.bias_networks import build_bias_network, explain_bias
from netlist_decomposition.compound_bias import resolve_compound_bias
from netlist_decomposition.device_capabilities import VoltageLimit
from netlist_decomposition.domain_qualification import qualify_device_domains
from netlist_decomposition.domain_transfer import (LevelTransferContract, TransferRequirement,
    qualify_domain_transfers, evaluate_domain_transfer, build_sky130_transfer_contract)
from netlist_decomposition.control_drivers import conditional_rail_clamps, technology_channel_authorities
from netlist_decomposition.engine import BlockCandidate, BlockIndex, BlockTag, CircuitGraph
from netlist_decomposition.engine import decompose
from netlist_decomposition.digital_frontend import prepare_digital_front
from netlist_decomposition.modes import mode_views
from netlist_decomposition.sequential import (SequentialCellContract, recognize_sequential,
    export_sequential_verilog, step_sequential)
from netlist_decomposition.logic import LogicCellContract, LogicExportError, LogicOutput, circuit_digest
from netlist_decomposition.stage_graph import (CouplingStep, StageEdge, StageGraph, StageNode,
    build_stage_graph, common_mode_controls, control_loop_candidates, directed_stage_paths)
from netlist_decomposition.technology import DeviceContract, TechnologyRegistry, load_technology, resolve_technology


def mos(name, d, g, s, *, kind="nmos", body=None, extras=()):
    pins = (("d", d), ("g", g), ("s", s)) + ((("b", body),) if body is not None else ()) + extras
    return Device(name, kind, tuple(Connection(*p) for p in pins))


def source(name, p, n, value):
    return Device(name, "vsource", (Connection("p", p), Connection("n", n)), (Parameter("dc", value),))


def analyze(circuit, **kwargs):
    return analyze_circuit(circuit, vdd_nets=("hi",), vss_nets=("lo",), include_logic=False, **kwargs)


def ring():
    nodes = tuple(StageNode(name, "amplification_stage_candidate", frozenset({name}), frozenset({name}),
        frozenset(), (("in", prior),), (("out", name),), ()) for name, prior in (("A", "C"), ("B", "A"), ("C", "B")))
    edges = tuple(StageEdge(a + b, a, b, "out", "in", "signal", a, a, (), (a, b), ())
        for a, b in (("A", "B"), ("B", "C"), ("C", "A")))
    return StageGraph("0" * 64, "dc", nodes, edges, (("A", "B", "C"),), (), 4, 100, False, ())


def compound(circuit, branch_size=1):
    index = BlockIndex()
    ref, out = (("R",), ("F",)) if branch_size == 1 else (("F", "D"), ("R", "C"))
    index.add(BlockCandidate("current_mirror_block_candidate", frozenset((*ref, *out)),
        (("voltage_branch", ref), ("current_branch", out)), (), ()), rule="authored parent-interface fixture")
    resolve_compound_bias(CircuitGraph(circuit), index)
    return tuple(t for t in index if t.kind == "coupled_gate_source_reference"
        and t.devices_for("source_reference") == ("R",) and t.devices_for("feeding_branch") == ("F",)
        and t.devices_for("gate_reference") == ("D",) and t.devices_for("consumer") == ("C",))


def exact_coupled(circuit):
    p = {d.name: {c.pin: c.net for c in d.connections} for d in circuit.devices}
    r, f, d, c = (p[n] for n in ("R", "F", "D", "C"))
    return (len({x.type for x in circuit.devices}) == 1 and r["d"] == r["g"] == f["g"]
        and r["s"] == f["s"] and d["s"] == f["d"] and d["d"] == d["g"] == c["g"]
        and c["s"] == r["d"] and len({r["s"], r["d"], f["d"], d["d"], c["d"]}) == 5)


def run(output):
    checks, records = [], {}
    def check(name, condition): checks.append({"name": name, "passed": bool(condition)})
    def rejects(name, action):
        try: action()
        except (ValueError, TypeError, LogicExportError): check(name, True)
        else: check(name, False)

    # Literal compound geometry checked independently over one-pin mutations.
    for kind in ("nmos", "pmos"):
        circuit = Circuit("coupled", (), (mos("R", "x", "x", "root", kind=kind),
            mos("F", "i", "x", "root", kind=kind), mos("D", "y", "y", "i", kind=kind),
            mos("C", "z", "y", "x", kind=kind)))
        for branch_size in (1, 2):
            check(f"compound/{kind}/{branch_size}/positive", len(compound(circuit, branch_size)) == 1)
            for device in circuit.devices:
                for terminal in ("d", "g", "s"):
                    for net in ("root", "x", "i", "y", "z", "fresh"):
                        changed = replace(circuit, devices=tuple(replace(d, connections=tuple(
                            replace(p, net=net) if p.pin == terminal else p for p in d.connections))
                            if d.name == device.name else d for d in circuit.devices))
                        tags = compound(changed, branch_size)
                        check(f"compound/{kind}/{branch_size}/{device.name}.{terminal}/{net}", bool(tags) == exact_coupled(changed))
                        if tags:
                            check(f"compound/{kind}/{branch_size}/{device.name}.{terminal}/{net}/claim",
                                all(dict(t.properties).get("operation") == "unresolved" for t in tags))
            wrong = replace(circuit, devices=(replace(circuit.devices[0], type="pmos" if kind == "nmos" else "nmos"), *circuit.devices[1:]))
            check(f"compound/{kind}/{branch_size}/wrong_polarity", not compound(wrong, branch_size))

    # Three-stage graph exercises interactions that pairwise edge checks miss.
    graph = ring()
    check("graph/three_stage_ring", len(control_loop_candidates(graph).candidates) == 1)
    support = replace(graph, nodes=tuple(replace(n, members=n.members | {"support"}, support_members=frozenset({"support"})) for n in graph.nodes))
    loops = control_loop_candidates(support)
    check("graph/shared_support_allowed", len(loops.candidates) == 1 and loops.candidates[0].shared_support == {"support"})
    for index in range(3):
        conflict = replace(support, nodes=tuple(replace(n, core_members=n.core_members | {"support"}, support_members=frozenset()) if i == index else n for i, n in enumerate(support.nodes)))
        check(f"graph/support_is_other_core/{index}", not control_loop_candidates(conflict).candidates)
    for first in range(3):
        for second in range(first + 1, 3):
            edges = tuple(replace(e, steps=(CouplingStep("resistor", e.output_net, e.input_net, frozenset({"Rshared"})),)) if i in {first, second} else e for i, e in enumerate(graph.edges))
            check(f"graph/repeated_coupling/{first}/{second}", not control_loop_candidates(replace(graph, edges=edges)).candidates)
            edges = tuple(replace(e, conditions=(("enable", 0 if i == first else 1),)) if i in {first, second} else e for i, e in enumerate(graph.edges))
            check(f"graph/incompatible_guards/{first}/{second}", not control_loop_candidates(replace(graph, edges=edges)).candidates)
    for i, edge in enumerate(graph.edges):
        for node in graph.nodes:
            changed = replace(graph, edges=tuple(replace(e, steps=(CouplingStep("resistor", e.output_net, e.input_net, node.members),)) if j == i else e for j, e in enumerate(graph.edges)))
            check(f"graph/coupling_reuses_stage/{i}/{node.id}", not control_loop_candidates(changed).candidates)
    for bound in (1, 2):
        loops = control_loop_candidates(graph, max_stages=bound)
        check(f"graph/visible_depth/{bound}", not loops.candidates and loops.depth_limited)
    check("graph/path_direction", directed_stage_paths(graph, "A", "C").paths[0].stages == ("A", "B", "C"))
    local = analyze(Circuit("no_stages", ("hi", "lo"), ()))
    local_graph = build_stage_graph(local)
    loops = control_loop_candidates(local_graph)
    if hasattr(loops, "graph_sha256"):
        rejects("graph/foreign_cmfb_loops", lambda: common_mode_controls(local, local_graph, replace(loops, graph_sha256="f" * 64)))
    else:
        check("graph/foreign_cmfb_loops", False)

    # A declared source-output signal interface must not become a fixed bias.
    follower = Circuit("follower", ("input", "output", "hi", "lo"), (mos("M", "hi", "input", "output"),))
    tag = BlockTag("follower", "source_follower_stage", frozenset({"M"}), (("follower", ("M",)),),
        (("input", "input"), ("output", "output")), (), "authored recognized interface", 3)
    network = build_bias_network(follower, (tag,), vdd_nets=("hi",), vss_nets=("lo",))
    provenance = explain_bias(network, "input")
    check("bias/follower_signal_boundary", any(b.net == "input" and b.kind == "signal_input_port" for b in network.boundaries))
    check("bias/follower_signal_not_fixed", "recognized_signal_dependency" in provenance.dependency_classes and provenance.fixed_bias == "unproved")
    isolated = build_bias_network(follower, (), vdd_nets=("hi",), vss_nets=("lo",))
    check("bias/unknown_gate_not_signal_by_name", not any(b.kind == "signal_input_port" for b in isolated.boundaries))

    # Complementary source outputs can have a shared input; role names alone
    # do not establish a gain, crossover behavior or independent drive signals.
    for shared in (False, True):
        circuit = Circuit("source_pair", ("hi", "lo", "input", "other", "output"),
            (mos("N", "hi", "input", "output"), mos("P", "lo", "input" if shared else "other", "output", kind="pmos")))
        tags = tuple(t for t in decompose(circuit, vdd_nets=("hi",), vss_nets=("lo",)) if t.kind == "complementary_source_output_pair")
        check(f"output/shared{int(shared)}/geometry", len(tags) == 1 and tags[0].members == {"N", "P"})
        check(f"output/shared{int(shared)}/qualified_claim", bool(tags) and dict(tags[0].properties).get("operation") == "unresolved"
            and dict(tags[0].properties).get("controls") == ("shared" if shared else "distinct"))
        swapped = replace(circuit, devices=tuple(replace(d, connections=tuple(replace(p, net="lo" if d.name == "N" else "hi")
            if p.pin == "d" else p for p in d.connections)) for d in circuit.devices))
        check(f"output/shared{int(shared)}/oriented_rails_required", not any(t.kind == "complementary_source_output_pair"
            for t in decompose(swapped, vdd_nets=("hi",), vss_nets=("lo",))))

    # Bounded numeric source interpretation must never absorb an expression or
    # contradictory duplicate field into a DC/AC equality witness.
    good_sources = (
        ((Parameter("source", "0"),), "0", True, True),
        ((Parameter("source", "dc 0 ac 1"),), "0", True, False),
        ((Parameter("source", "AC 1 DC 0"),), "0", True, False),
        ((Parameter("source", "dc 12 ac 0"),), "12", False, True),
        ((Parameter("source", "ac 0 90 dc 0"),), "0", True, True),
        ((Parameter("source", "dc 0 ac 0 -90"),), "0", True, True),
        ((Parameter("source", "dc 1k ac 0"),), "1000", False, True),
        ((Parameter("dc", "0"), Parameter("ac", "symbolic")), "0", True, False),
    )
    bad_sources = tuple((Parameter("source", value),) for value in (
        "dc 0 dc 0", "dc 0 ac 0 ac 1", "dc 0 pulse(0 1)", "dc {voltage}", "ac 0", "dc 0 ac {amplitude}",
        "dc 0 ac 0 phase 0", "dc 0 ac 0 0 junk", "dc 0 ac 0 0 0", "dc0ac0", "dc 0junk", "dc 0 ac", "dc")) + (
        (Parameter("dc", "0"), Parameter("source", "dc 0 ac 0")),
        (Parameter("source", "dc 0 ac 0"), Parameter("waveform", "pulse")),
        (Parameter("source", "dc 0 ac 0"), Parameter("raw", "unknown")),
        (Parameter("dc", "0"), Parameter("ac", "1"), Parameter("acmag", "0")),
        (Parameter("dc", "0"), Parameter("acphase", "0"), Parameter("acphase", "90")),
    )
    source_cases = (*good_sources, *((parameters, None, False, False) for parameters in bad_sources))
    for index, (parameters, value, dc_cross, ac_cross) in enumerate(source_cases):
        probe = Device("PROBE", "vsource", (Connection("p", "second"), Connection("n", "feedback")), parameters)
        circuit = Circuit("source_modes", ("hi", "lo"), (mos("A", "first", "feedback", "lo"),
            mos("B", "second", "first", "lo"), probe))
        tags = tuple(BlockTag(name, "amplification_stage_candidate", frozenset({name}), (("transconductance", (name,)),),
            (("in_1", input_net), ("out_1", output_net)), (), "authored source-boundary consumer fixture", 4)
            for name, input_net, output_net in (("A", "feedback", "first"), ("B", "first", "second")))
        analysis = analyze(circuit, tags=tags)
        actual = analysis.power_evidence.voltages
        check(f"source/{index}/numeric_constraint", ([v.value for v in actual] == [value]) if value is not None else not actual)
        for mode, expected in (("dc", dc_cross), ("ac", ac_cross)):
            graph = build_stage_graph(analysis, analysis_mode=mode)
            loops = control_loop_candidates(graph)
            check(f"source/{index}/{mode}/contextual_crossing", bool(loops.candidates) == expected)
            if expected:
                check(f"source/{index}/{mode}/source_identity", any(s.members == {"PROBE"} for e in graph.edges for s in e.steps))
            else:
                check(f"source/{index}/{mode}/boundary_issue", any("source_boundary" in issue.code for issue in graph.issues))

    # Opaque DMOS regions: full contact multiplicity survives functional projection.
    for role in ("substrate", "isolation", "pwell", "nwell"):
        for common in (False, True):
            for explicit_body in (False, True):
                pins = ("D", "G", "S", "R1", "R2") + (("B",) if explicit_body else ())
                roles = ("drain", "gate", "source", role, role) + (("body",) if explicit_body else ())
                nets = ("drain", "gate", "floating", "region", "region" if common else "other_region") + (("body",) if explicit_body else ())
                limits = (VoltageLimit(role, "body", "0", "0", "authored contact equality requirement"),
                    VoltageLimit("body", "source", "0", "0", "authored body-source equality requirement"))
                contract = DeviceContract("wrapped", "regions", "mos", pins, roles,
                    "Independent authored counterexample, not a foundry rating", "n", "dmos", "oriented", limits)
                registry = TechnologyRegistry("review", (contract,))
                device = Device("X", "wrapped", tuple(Connection(p, n) for p, n in zip(pins, nets)), black_box=BlackBox("wrapped", "named"))
                sources = (source("VFLOAT", "floating", "lo", "1000000"), source("VG", "gate", "floating", "3"),
                    source("VR1", "region", "floating", "0"), source("VR2", "other_region", "floating", "0"))
                if explicit_body: sources += (source("VB", "body", "floating", "1"),)
                analysis = analyze(Circuit("regions", ("hi", "lo"), (device, *sources)), technology=registry)
                qualification = next(v for v in qualify_device_domains(analysis).devices if v.device == "X")
                prefix = f"domain/{role}/same{int(common)}/body{int(explicit_body)}"
                expected = "unresolved" if not common else "contradicted" if explicit_body else "established"
                check(prefix + "/region_limit", qualification.checks[0].status == expected)
                check(prefix + "/body_precedence", qualification.checks[1].status == ("contradicted" if explicit_body else "established"))
                binding = analysis.technology_resolution.bindings[0]
                check(prefix + "/all_contacts", len([t for t in binding.terminals if t.role == role]) == 2)
                check(prefix + "/no_junction_operation", "region_junction_and_isolation_behavior" in qualification.unresolved)
                if not common:
                    check(prefix + "/equal_voltage_not_contact_merge", qualification.checks[0].reason == "missing_or_multiple_role_nets")

    # Conditional digital connectivity must not ignore explicit third-body domains.
    for kind, matching, opposite in (("nmos", "lo", "hi"), ("pmos", "hi", "lo")):
        for body, known in ((None, True), ("source", True), (matching, True), (opposite, False), ("unproved_body", False)):
            circuit = Circuit("mode_body", ("hi", "lo", "gate", "drain", "source", "unproved_body"), (mos("M", "drain", "gate", "source", kind=kind, body=body),))
            result = mode_views(analyze(circuit), binary_inputs=("gate",))
            states = {c.state for m in result.modes for c in m.channels}
            check(f"mode/{kind}/body={body}", states == ({"open", "conducting"} if known else {"unknown"}))
        circuit = Circuit("mode_region", ("hi", "lo", "gate"), (mos("M", "drain", "gate", "source", kind=kind, extras=(("pw", "source"),)),))
        result = mode_views(analyze(circuit), binary_inputs=("gate",))
        check(f"mode/{kind}/well_still_unproved", {c.state for m in result.modes for c in m.channels} == {"unknown"})

    # Exact state authority still needs safe event, load and domain boundaries.
    contract = SequentialCellContract("known_dff", ("D", "CLK", "Q", "VP", "VN"), "D", "CLK", "Q", "dff_posedge",
        ("VP",), ("VN",), "VP", "VN", "Independent authored binary state authority")
    def state_device(name="FF", data="d", event="clk", output="q", high="hi", low="lo"):
        return Device(name, contract.cell, tuple(Connection(p, n) for p, n in zip(contract.pins, (data, event, output, high, low))), black_box=BlackBox(contract.cell, "named"))
    def state_result(devices, *, highs=("hi",), lows=("lo",)):
        return recognize_sequential(Circuit("state", ("d", "clk", "q", "hi", "lo", "hi2", "lo2"), tuple(devices)),
            library=(contract,), vdd_nets=highs, vss_nets=lows)
    positive = state_result((state_device(),))
    check("state/one_exact_contract", export_sequential_verilog(positive, require_complete=True).complete)
    for role in ("s", "d", "b"):
        load = mos("load", "ld", "lg", "ls", body="lb")
        load = replace(load, connections=tuple(replace(p, net="q") if p.pin == role else p for p in load.connections))
        rejects("state/unsafe_load/" + role, lambda load=load: export_sequential_verilog(state_result((state_device(), load))))
    gate_load = mos("load", "ld", "q", "ls")
    partial = export_sequential_verilog(state_result((state_device(), gate_load)))
    check("state/gate_load_partial", partial.included == ("FF",) and not partial.complete and partial.remainder == ("load",))
    rejects("state/gate_load_not_complete", lambda: export_sequential_verilog(state_result((state_device(), gate_load)), require_complete=True))
    rejects("state/self_event", lambda: export_sequential_verilog(state_result((state_device(event="q"),))))
    rejects("state/duplicate_output", lambda: export_sequential_verilog(state_result((state_device(), state_device("FF2")))))
    cross = export_sequential_verilog(state_result((state_device(), state_device("FF2", data="q", output="q2", high="hi2", low="lo2")), highs=("hi", "hi2"), lows=("lo", "lo2")))
    check("state/cross_domain_receiver_excluded", cross.included == ("FF",) and cross.excluded == ("FF2",) and not cross.complete)
    for old in (None, "x", 0, 1):
        for new in (None, "x", 0, 1):
            transition = step_sequential(contract, 0, {"CLK": old}, {"CLK": new, "D": 1})
            if new == 1 and old == 0: expected = 1
            elif new not in (0, 1) or new == 1 and old not in (0, 1): expected = None
            else: expected = 0
            check(f"state/clock/{old}/{new}", transition.after == expected)

    # Mutually recursive definitions cannot self-certify caller-authored tables.
    pins = ("I", "O", "VP", "VN")
    def cell_instance(name, identity, input_net="I", output_net="O", high="VP", low="VN"):
        return Device(name, identity, tuple(Connection(p, n) for p, n in zip(pins, (input_net, output_net, high, low))), black_box=BlackBox(identity, "named"))
    definitions = (Circuit("cell_a", pins, (cell_instance("X", "cell_b"),)),
        Circuit("cell_b", pins, (cell_instance("X", "cell_a"),)))
    contracts = tuple(LogicCellContract(d.name, pins, ("I",), (LogicOutput("O", (1, 0)),), ("VP",), ("VN",),
        "Authored recursive counterexample", circuit_digest(d)) for d in definitions)
    circuit = Circuit("recursive", ("input", "out", "hi", "lo"), (cell_instance("TOP", "cell_a", "input", "out", "hi", "lo"),))
    front = prepare_digital_front(circuit, library=contracts, definitions=definitions, vdd_nets=("hi",), vss_nets=("lo",))
    check("digital/recursive_definitions_not_authority", not front.cells and not front.complete_logic.gates and front.remainder == ("TOP",))
    check("digital/recursive_occurrence_preserved", front.analog_circuit == circuit)

    # Follow-up review: technology channel authority is occurrence/variant
    # scoped, not a permission attached globally to a shared model identity.
    good_contract = DeviceContract("opaque_n", "three", "mos", ("D", "G", "S"), ("drain", "gate", "source"),
        "Authored ideal CMOS interface for independent conditional-query controls", "n", "cmos", "ideal_bidirectional")
    bad_contract = replace(good_contract, variant="four", pins=("D", "G", "S", "B"),
        roles=("drain", "gate", "source", "body"), channel_behavior="unproved")
    registry = TechnologyRegistry("same_identity_different_authority", (good_contract, bad_contract))
    good = Device("GOOD", "opaque_n", (Connection("D", "target"), Connection("G", "control"), Connection("S", "lo")),
        black_box=BlackBox("opaque_n", "named"))
    bad = replace(good, name="BAD", connections=(*good.connections[:1], Connection("G", "control"), Connection("S", "lo"), Connection("B", "lo")))
    native_driver = (mos("DP", "control", "input", "hi", kind="pmos"), mos("DN", "control", "input", "lo"))
    literal = Circuit("scoped_authority", ("input", "target", "hi", "lo"), (*native_driver, good, bad))
    qualified = analyze_circuit(literal, technology=registry, vdd_nets=("hi",), vss_nets=("lo",))
    resolution = qualified.technology_resolution
    scoped = technology_channel_authorities(qualified.circuit, resolution)
    check("technology/variant_authority_not_identity", set(scoped) == {"GOOD"})
    modes = mode_views(qualified, binary_inputs=("input",))
    check("technology/exact_variant_mode", {c.state for m in modes.modes for c in m.channels if c.device == "GOOD"} == {"open", "conducting"})
    check("technology/other_variant_stays_unknown", {c.state for m in modes.modes for c in m.channels if c.device == "BAD"} == {"unknown"})
    view = next(v.control_view for v in qualified.logic_views if v.control_view is not None)
    clamps = conditional_rail_clamps(view, technology_resolution=resolution)
    check("technology/exact_variant_clamp", {c.device for c in clamps.clamps} == {"GOOD"})
    check("technology/no_snapshot_no_named_clamp", not conditional_rail_clamps(view).clamps)
    unbound = mode_views(replace(qualified, technology_resolution=None), binary_inputs=("input",))
    check("technology/no_snapshot_no_named_mode", all(c.state == "unknown" for m in unbound.modes for c in m.channels))
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "scoped.json"
        save_analysis(qualified, path)
        with patch("netlist_decomposition.analysis.decompose", side_effect=AssertionError("recognizer rerun")), \
                patch("netlist_decomposition.analysis.resolve_technology", side_effect=AssertionError("registry resolver rerun")):
            loaded = load_analysis(path)
            check("technology/saved_mode_same_authority", mode_views(loaded, binary_inputs=("input",)) == modes)
            loaded_view = next(v.control_view for v in loaded.logic_views if v.control_view is not None)
            check("technology/saved_clamp_same_authority", conditional_rail_clamps(loaded_view, technology_resolution=loaded.technology_resolution) == clamps)
    rejects("technology/stale_functional_scope", lambda: technology_channel_authorities(replace(qualified.circuit, name="different"), resolution))
    damaged = replace(resolution, bindings=tuple(replace(b, variant="four") if b.device == "GOOD" else b for b in resolution.bindings))
    rejects("technology/wrong_bound_variant", lambda: technology_channel_authorities(qualified.circuit, damaged))
    contradictory = replace(good, type="vdmos")
    unresolved = resolve_technology(replace(literal, devices=(contradictory,)), registry)
    check("technology/native_vdmos_not_cmos", not unresolved.bindings and any(i.code == "canonical_type_conflict" for i in unresolved.issues))

    # Local transfer qualification: exact reviewed authority plus every static
    # prerequisite, with body groups linked to a declared reference.
    authority = "Independent authored ideal level-transfer requirements, not foundry ratings"
    requirements = (
        TransferRequirement("IH", "IL", "1", "2", "input_supply", authority),
        TransferRequirement("OH", "OL", "3", "4", "output_supply", authority),
        TransferRequirement("OL", "IL", "0", "0", "reference", authority),
        TransferRequirement("B1", "B2", "0", "0", "body", authority),
        TransferRequirement("B2", "OH", "0", "0", "body", authority),
    )
    transfer_contract = LevelTransferContract("opaque_shift", ("A", "Y", "IH", "IL", "OH", "OL", "B1", "B2"),
        "A", "Y", "IH", "IL", "OH", "OL", ("B1", "B2"), (0, 1), requirements, True, authority)
    occurrence = Device("SHIFT", transfer_contract.cell, tuple(Connection(p, p) for p in transfer_contract.pins),
        black_box=BlackBox(transfer_contract.cell, "named"))
    sources = (source("VI", "IH", "IL", "1.5"), source("VO", "OH", "OL", "3.5"),
        source("VR", "OL", "IL", "0"), source("VB12", "B1", "B2", "0"), source("VBREF", "B2", "OH", "0"))
    transfer_circuit = Circuit("transfer_review", (), (occurrence, *sources))
    def transfer_query(circuit=transfer_circuit, contract=transfer_contract):
        return qualify_domain_transfers(analyze_circuit(circuit, include_logic=False), library=(contract,))
    transfer = transfer_query().transfers[0]
    check("transfer/chained_body_reference", transfer.status == "qualified")
    check("transfer/explicit_binary_function", tuple(evaluate_domain_transfer(transfer, bit) for bit in (0, 1)) == (0, 1))
    # Canonical's sanctioned generic subcircuit marker carries no conflicting
    # primitive semantics: its exact BlackBox identity still supplies authority.
    inv_contract = LogicCellContract("reviewed_inverter", ("I", "O", "VP", "VN"), ("I",),
        (LogicOutput("O", (1, 0)),), ("VP",), ("VN",), "Authored exact opaque inverter authority",
        channel_high_pins=("VP",), channel_low_pins=("VN",))
    inv_device = Device("INV", "subcircuit", tuple(Connection(p, n) for p, n in zip(inv_contract.pins, ("input", "out", "hi", "lo"))),
        black_box=BlackBox(inv_contract.cell, "named"))
    def generic(device, pin_order, positional):
        mapped = {p.pin: p.net for p in device.connections}
        return replace(device, type="subcircuit", connections=tuple(Connection(f"@{i}", mapped[p])
            for i, p in enumerate(pin_order, 1))[::-1] if positional else device.connections,
            black_box=replace(device.black_box, pin_basis="positional" if positional else "named"))
    for positional in (False, True):
        generic_transfer = generic(occurrence, transfer_contract.pins, positional)
        check(f"transfer/generic_subcircuit/{positional}", transfer_query(replace(transfer_circuit,
            devices=(generic_transfer, *sources))).transfers == (transfer,))
        generic_state = generic(positive.circuit.devices[0], positive.cells[0].contract.pins, positional)
        recognized = recognize_sequential(replace(positive.circuit, devices=(generic_state,)),
            library=(positive.cells[0].contract,), vdd_nets=("hi",), vss_nets=("lo",))
        check(f"state/generic_subcircuit/{positional}", len(recognized.cells) == 1 and export_sequential_verilog(recognized).complete)
        generic_inv = generic(inv_device, inv_contract.pins, positional)
        inv_circuit = Circuit("generic_logic", ("input", "out", "hi", "lo"), (generic_inv,))
        front = prepare_digital_front(inv_circuit, library=(inv_contract,), vdd_nets=("hi",), vss_nets=("lo",))
        check(f"digital/generic_subcircuit/{positional}", len(front.cells) == 1
            and front.cells[0].cell == inv_contract.cell and front.complete_logic.gates[0].outputs[0].table == (1, 0))
    check("transfer/generic_without_identity_abstains", not transfer_query(replace(transfer_circuit,
        devices=(replace(occurrence, type="subcircuit", black_box=None), *sources))).transfers)
    missing_state = replace(positive.circuit.devices[0], type="subcircuit", black_box=None)
    check("state/generic_without_identity_abstains", not recognize_sequential(replace(positive.circuit, devices=(missing_state,)),
        library=(positive.cells[0].contract,), vdd_nets=("hi",), vss_nets=("lo",)).cells)
    missing_inv = Circuit("missing_generic_identity", ("input", "out", "hi", "lo"), (replace(inv_device, black_box=None),))
    check("digital/generic_without_identity_abstains", not prepare_digital_front(missing_inv,
        library=(inv_contract,), vdd_nets=("hi",), vss_nets=("lo",)).cells)
    for primitive in ("nmos", "vdmos", "resistor", "NMoS"):
        rejects("transfer/reserved_native_identity/" + primitive, lambda primitive=primitive: replace(transfer_contract, cell=primitive))
        rejects("state/reserved_native_identity/" + primitive, lambda primitive=primitive: replace(positive.cells[0].contract, cell=primitive))
        rejects("digital/reserved_native_identity/" + primitive, lambda primitive=primitive: LogicCellContract(primitive,
            ("I", "O", "VP", "VN"), ("I",), (LogicOutput("O", (1, 0)),), ("VP",), ("VN",), "Authored collision counterexample"))
    floating_contract = replace(transfer_contract, requirements=requirements[:-1])
    floating = transfer_query(contract=floating_contract).transfers[0]
    check("transfer/body_group_must_reach_reference", floating.status == "unresolved" and any("body" in issue for issue in floating.unresolved))
    rejects("transfer/floating_body_not_evaluable", lambda: evaluate_domain_transfer(floating, 1))
    for kind in ("nmos", "pmos", "vdmos", "mosfet", "npn", "resistor", "different_wrapper", "unknown"):
        wrong = replace(transfer_circuit, devices=(replace(occurrence, type=kind), *sources))
        result = transfer_query(wrong)
        check("transfer/conflicting_identity/" + kind, not result.transfers and bool(result.issues))
    for label, load in (
        ("g_only", Device("LOAD", "nmos", (Connection("g", "Y"),))),
        ("duplicate_role", Device("LOAD", "nmos", (Connection("d", "ld"), Connection("g", "Y"), Connection("g", "other"), Connection("s", "ls")))),
        ("unknown_extra", Device("LOAD", "nmos", (Connection("d", "ld"), Connection("g", "Y"), Connection("s", "ls"), Connection("unproved", "other")))),
        ("opaque_g_only", Device("LOAD", "nmos", (Connection("g", "Y"),), black_box=BlackBox("unrelated", "named"))),
    ):
        result = transfer_query(replace(transfer_circuit, devices=(*transfer_circuit.devices, load))).transfers[0]
        check("transfer/malformed_load/" + label, result.status == "unresolved" and "unproved_output_attachment:LOAD" in result.unresolved)
    valid_load = mos("LOAD", "ld", "Y", "ls")
    check("transfer/full_mos_gate_load", transfer_query(replace(transfer_circuit, devices=(*transfer_circuit.devices, valid_load))).transfers[0].status == "qualified")
    for role in ("s", "d", "b", "pw", "nw"):
        load = mos("LOAD", "ld", "lg", "ls", body="lb", extras=(("pw", "lpw"), ("nw", "lnw")))
        load = replace(load, connections=tuple(replace(p, net="Y") if p.pin == role else p for p in load.connections))
        check("transfer/non_gate_attachment/" + role, transfer_query(replace(transfer_circuit, devices=(*transfer_circuit.devices, load))).transfers[0].status == "unresolved")
    for raw in ("dc 1.5 ac 0 ac 0", "dc {supply}", "dc 1.5 pulse(0 1)"):
        changed = replace(transfer_circuit, devices=tuple(replace(d, parameters=(Parameter("source", raw),)) if d.name == "VI" else d for d in transfer_circuit.devices))
        result = transfer_query(changed).transfers[0]
        check("transfer/unresolved_source/" + raw, result.status == "unresolved")
        rejects("transfer/unresolved_source_no_function/" + raw, lambda result=result: evaluate_domain_transfer(result, 0))
    contrary = replace(transfer_circuit, devices=(*transfer_circuit.devices, source("VCONFLICT", "IH", "IL", "2")))
    check("transfer/source_contradiction", transfer_query(contrary).transfers[0].status == "contradicted")
    analysis = analyze_circuit(transfer_circuit, include_logic=False)
    rejects("transfer/stale_power_scope", lambda: qualify_domain_transfers(replace(analysis,
        power_evidence=replace(analysis.power_evidence, circuit_sha256="f" * 64)), library=(transfer_contract,)))
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "transfer.json"
        save_analysis(analysis, path)
        with patch("netlist_decomposition.analysis.decompose", side_effect=AssertionError("recognizer rerun")):
            check("transfer/saved_numeric_witnesses", qualify_domain_transfers(load_analysis(path), library=(transfer_contract,)).transfers == (transfer,))
    real_contract = build_sky130_transfer_contract(UNIT / "evaluation/runs/2026-10-05-pipeline-expansion/digital/transfer")
    real = Device("REAL", real_contract.cell, tuple(Connection(p, p) for p in real_contract.pins), black_box=BlackBox(real_contract.cell, "named"))
    result = transfer_query(Circuit("real_incomplete", (), (real,)), real_contract).transfers[0]
    check("transfer/real_sky_no_fabricated_operating_limits", result.status == "unresolved" and not result.checks and not real_contract.requirements_complete)
    rejects("transfer/real_sky_not_behaviorally_qualified", lambda: evaluate_domain_transfer(result, 1))

    # Primary GF180 catalog receipt cross-check. No alias or rating is derived
    # from the manual's family name; the source body is not opened by resolution.
    gf_catalog = UNIT / "examples/technology/gf180-ldmos.toml"
    gf_registry = load_technology(gf_catalog)
    receipt = json.loads((UNIT / "evaluation/runs/2026-10-05-pipeline-expansion/bcd-source-review.json").read_text())
    check("gf180/exact_receipt_mapping", [(c.identity, list(c.pins)) for c in gf_registry.contracts] == [(r["identity"], r["pins"]) for r in receipt["exact_catalog_targets"]])
    for contract in gf_registry.contracts:
        device = Device("DMOS", contract.identity, tuple(Connection(p, p) for p in contract.pins), black_box=BlackBox(contract.identity, "named"))
        c = Circuit("gf180", ("d", "g", "s", "b"), (device,))
        a = analyze_circuit(c, technology=gf_registry, include_logic=False)
        check("gf180/" + contract.identity + "/oriented_without_limits", a.circuit.devices[0].type == "vdmos" and contract.channel_behavior == "oriented" and not contract.voltage_limits)
        check("gf180/" + contract.identity + "/no_cmos_authority", not technology_channel_authorities(a.circuit, a.technology_resolution))
        check("gf180/" + contract.identity + "/no_switch_promotion", all(not mode.channels for mode in mode_views(a, binary_inputs=("g",)).modes))
    for identity in ("nfet_10v0_asym", "pfet_10v0_asym"):
        c = Circuit("alias", (), (Device("X", identity, (Connection("d", "d"), Connection("g", "g"), Connection("s", "s"), Connection("b", "b")), black_box=BlackBox(identity, "named")),))
        check("gf180/no_alias/" + identity, not resolve_technology(c, gf_registry).bindings)

    files = (Path(__file__), *(UNIT / "src/netlist_decomposition" / name for name in
        ("compound_bias.py", "bias_networks.py", "output_composition.py", "stage_graph.py", "domain_qualification.py", "power_domains.py", "modes.py", "sequential.py", "digital_frontend.py",
         "control_drivers.py", "logic.py", "technology.py", "device_capabilities.py", "mos_interfaces.py", "domain_transfer.py")), gf_catalog)
    report = {"date": "2026-10-05", "scope": __doc__, "passed": sum(c["passed"] for c in checks), "total": len(checks),
        "checks": checks, "records": records, "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
        "limits": "Finite independent controls do not establish universal recognition soundness or electrical operation."}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n")
    first = output.with_name("first-use.json")
    if not first.exists(): first.write_text(output.read_text())
    print(f"{report['passed']}/{report['total']}")
    for c in checks:
        if not c["passed"]: print("FAIL", c["name"])
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    raise SystemExit(run(parser.parse_args().output))
