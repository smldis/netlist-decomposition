"""Standalone source-witness and counterexample checks for neutral transfer inspection.

Prospective literal roles are in fixtures/level-transfer/expectations.json.
This runs no pytest, electrical simulation or reserved OTA verification.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
from itertools import product
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from spice_canonical.canonical_netlist import Circuit, Connection, Device, Parameter, from_file
from netlist_decomposition.analysis import analyze_circuit, save_analysis, load_analysis
from netlist_decomposition.control_drivers import ChannelModel, bind_control_logic
from netlist_decomposition.control_effects import explain_control_effects
from netlist_decomposition.level_transfer import explain_level_transfer
from netlist_decomposition.library_profiles import build_sky130_profile
from netlist_decomposition.logic import export_combinational_verilog
from netlist_decomposition.power_domains import discover_power_domains
from netlist_decomposition.relation_queries import switch_connectivity
from recognition_corpus import cases, prepare


def device(name, kind, d, g, s, b):
    return Device(name, kind, tuple(Connection(pin, net) for pin, net in zip(("d", "g", "s", "b"), (d, g, s, b))))


def fixture(*, inverter=False, identical=False):
    devices = (device("P1", "pmos", "x", "y", "H", "HB"),
               device("P2", "pmos", "y", "x", "H", "HB"),
               device("N1", "nmos", "x", "A", "L", "LB"),
               device("N2", "nmos", "y", "A" if identical else "B", "L", "LB"))
    if inverter:
        devices += (device("PI", "pmos", "B", "A", "I", "IB"),
                    device("NI", "nmos", "B", "A", "L", "LB"))
    return Circuit("authored_recurrence", ("A", "B", "H", "HB", "I", "IB", "L", "LB"), devices)


def change(circuit, name, **pins):
    return replace(circuit, devices=tuple(replace(d, connections=tuple(replace(p, net=pins.get(p.pin, p.net))
        for p in d.connections)) if d.name == name else d for d in circuit.devices))


def bind(circuit):
    return bind_control_logic(circuit, vdd_nets=("H", "HB", "I", "IB"), vss_nets=("L", "LB"))


def structural_signature(result, names=None, nets=None):
    names, nets = names or {}, nets or {}
    name = lambda value: names.get(value, value)
    net = lambda value: nets.get(value, value)
    signatures = []
    for core in result.cores:
        branches = []
        for branch in core.branches:
            paths = tuple(sorted((net(path.start), net(path.endpoint), tuple(name(member) for member in path.members),
                                  tuple(net(control) for control in path.controls)) for path in branch.paths))
            branches.append((paths, tuple(sorted(net(value) for value in branch.common_controls)),
                             tuple(sorted(net(value) for value in branch.recurrence_controls)), branch.entry_controls.status))
        attachments = tuple(sorted((net(a.net), name(a.device), a.device_type, a.terminal) for a in core.attachments))
        signatures.append((tuple(sorted(name(member) for member in core.members)), core.polarity,
                           net(core.source), tuple(sorted(net(value) for value in core.nodes)),
                           tuple(sorted(branches)), attachments, core.paths_truncated))
    return tuple(sorted(signatures))


def run(output):
    output.mkdir(parents=True, exist_ok=True)
    prospective_path = UNIT / "evaluation/fixtures/level-transfer/expectations.json"
    prospective = json.loads(prospective_path.read_text())
    checks = []
    def check(name, value):
        checks.append({"name": name, "passed": bool(value)})
    def rejects(name, action):
        try:
            action()
        except (ValueError, TypeError):
            check(name, True)
        else:
            check(name, False)

    base = fixture()
    view = bind(base)
    neutral = explain_level_transfer(base, control_view=view)
    check("authored/one_neutral_core", len(neutral.cores) == 1)
    core = neutral.cores[0]
    check("authored/exact_members", core.members == ("P1", "P2"))
    check("authored/exact_branches", {path.members for b in core.branches for path in b.paths} == {("N1",), ("N2",)})
    check("authored/body_is_not_channel_supply", {channel.body for channel in core.channels} == {"HB"} and core.source == "H")
    check("authored/independent_ports_not_inferred_complementary", core.branches[0].entry_controls.status == "unproved")
    names_only = change(base, "N2", g="A_b")
    names_only = replace(names_only, pins=tuple("A_b" if p == "B" else p for p in names_only.pins))
    check("authored/complementary_name_proves_nothing", explain_level_transfer(names_only, control_view=bind(names_only)).cores[0].branches[0].entry_controls.status == "unproved")
    same = fixture(identical=True)
    same_comparison = explain_level_transfer(same, control_view=bind(same)).cores[0].branches[0].entry_controls
    check("authored/same_control_not_complementary", same_comparison.status == "not_complementary_binary_functions")
    check("authored/noncomplementarity_counterexample", same_comparison.counterexample == (("A", 0),))
    complement = fixture(inverter=True)
    complementary_view = bind(complement)
    complementary = explain_level_transfer(complement, control_view=complementary_view)
    comparison = complementary.cores[0].branches[0].entry_controls
    check("authored/inverter_relation_proved", comparison.status == "proved_binary_functions")
    check("authored/independent_inverter_oracle", comparison.inputs == ("A",) and comparison.tables == ((0, 1), (1, 0)))
    check("authored/input_domain_preserved", comparison.functions[1].driver.channel_high_nets == ("I",))
    check("authored/no_transfer_claim", all(c.claim == "reciprocal_gate_drain_connections_with_shared_source" for c in complementary.cores)
          and len(complementary.unresolved) == 5)
    with patch("netlist_decomposition.control_drivers.recognize_logic", side_effect=AssertionError("recognition rerun")):
        check("query/no_rerun", explain_level_transfer(complement, control_view=complementary_view) == complementary)
    check("query/no_view_preserves_topology", structural_signature(explain_level_transfer(base)) == structural_signature(neutral))

    invalid_cores = {
        "self_coupling": change(base, "P1", g="x"),
        "same_drain": change(base, "P2", d="x"),
        "unequal_sources": change(base, "P2", s="OTHER"),
        "source_on_node": change(change(base, "P1", s="x"), "P2", s="x"),
        "mixed_polarity": replace(base, devices=tuple(replace(d, type="nmos") if d.name == "P1" else d for d in base.devices)),
        "unknown_polarity": replace(base, devices=tuple(replace(d, type="mosfet") if d.name == "P1" else d for d in base.devices)),
        "empty_explicit_body": change(base, "P1", b=""),
        "extra_isolation": replace(base, devices=tuple(replace(d, connections=d.connections + (Connection("iso", "ISO"),)) if d.name == "P1" else d for d in base.devices)),
        "duplicate_pin": replace(base, devices=tuple(replace(d, connections=d.connections + (Connection("g", "y"),)) if d.name == "P1" else d for d in base.devices)),
    }
    for name, circuit in invalid_cores.items():
        check("counterexample/core/" + name, not explain_level_transfer(circuit).cores)
    for wells in (False, True):
        bodyless = replace(base, devices=tuple(replace(d, connections=tuple(p for p in d.connections if p.pin != "b")
            + ((Connection("pw", "PW"), Connection("nw", "NW")) if wells else ())) for d in base.devices))
        result = explain_level_transfer(bodyless)
        check("body_convention/core_and_branches/" + str(wells), len(result.cores) == 1 and bool(result.cores[0].branches))
        check("body_convention/source_tie/" + str(wells), all(channel.body == channel.source
            and channel.body_basis == "implicit_source_tie" for core in result.cores for channel in core.channels))
        check("body_convention/wells_separate/" + str(wells), all((channel.pwell, channel.nwell) == (("PW", "NW") if wells else (None, None))
            for core in result.cores for channel in core.channels))
    for name, circuit in {
        "reversed_branch": change(base, "N1", d="L", s="x"),
        "different_endpoint": change(base, "N1", s="OTHER"),
        "endpoint_on_core_source": change(change(base, "N1", s="H"), "N2", s="H"),
        "endpoint_on_core_node": change(change(base, "N1", s="y"), "N2", s="y"),
    }.items():
        result = explain_level_transfer(circuit)
        check("counterexample/branch/" + name, len(result.cores) == 1 and not result.cores[0].branches)
    shared = change(change(base, "N1", s="join"), "N2", s="join")
    shared = replace(shared, devices=shared.devices + (device("TAIL", "nmos", "join", "enable", "L", "LB"),))
    shared_result = explain_level_transfer(shared)
    check("counterexample/shared_tail_not_disjoint_branch", all(not any("TAIL" in path.members for path in b.paths) for b in shared_result.cores[0].branches))
    check("counterexample/shared_junction_still_visible", {b.reference for b in shared_result.cores[0].branches} == {"join"})
    no_rails = replace(base, pins=("A", "B"))
    floating = explain_level_transfer(no_rails).cores[0]
    check("analogy/analog_core_source_not_promoted_to_supply", floating.source == "H" and not floating.source_declared_roles and not floating.source_is_port)
    latch = replace(base, devices=base.devices[:2] + (
        device("N1", "nmos", "x", "y", "L", "LB"), device("N2", "nmos", "y", "x", "L", "LB")))
    latch_result = explain_level_transfer(latch)
    check("analogy/latch_retains_two_neutral_cores", len(latch_result.cores) == 2 and all(c.claim.startswith("reciprocal_") for c in latch_result.cores))
    check("analogy/latch_recurrence_controls_explicit", all(b.recurrence_controls for c in latch_result.cores for b in c.branches))
    unapproved = replace(base, devices=tuple(replace(d, parameters=(Parameter("source_type", "unapproved_dmos"),)) for d in base.devices))
    check("model/mapped_dmos_identity_retained_without_behavior", all(channel.model_identities == ("unapproved_dmos",)
        for channel in explain_level_transfer(unapproved).cores[0].channels))
    rejects("scope/stale_view", lambda: explain_level_transfer(change(base, "N1", g="C"), control_view=view))
    rejects("scope/tampered_view", lambda: explain_level_transfer(base, control_view=replace(view, circuit_sha256="wrong")))
    rejects("scope/duplicate_device", lambda: explain_level_transfer(replace(base, devices=base.devices + base.devices[:1])))
    rejects("scope/foreign_power", lambda: explain_level_transfer(base, power_evidence=discover_power_domains(complement)))
    for field, value in (("max_depth", 0), ("max_paths", 0), ("max_control_inputs", 13), ("max_depth", True)):
        rejects("bound/" + field + "/" + str(value), lambda f=field, v=value: explain_level_transfer(base, **{f: v}))
    truncated = explain_level_transfer(shared, max_depth=1)
    check("bound/truncation_visible", truncated.cores[0].paths_truncated)

    # Three pinned source cases, exact expected roles authored before execution.
    sources_path = UNIT / "evaluation/fixtures/bcd/sources.json"
    sources = json.loads(sources_path.read_text())
    actual_records = []
    for source in sources["cases"]:
        path = UNIT / source["path"]
        check("source/hash/" + source["cell"], hashlib.sha256(path.read_bytes()).hexdigest() == source["sha256"])
        circuit, extraction = prepare(path, {"circuit": source["cell"], "spice_format": "eldo"})
        rails = {key: source[key] for key in ("vdd_nets", "vss_nets")}
        control_view = bind_control_logic(circuit, **rails)
        power = discover_power_domains(circuit)
        result = explain_level_transfer(circuit, control_view=control_view, power_evidence=power)
        expected = prospective["cases"][source["cell"]]
        prefix = "source/" + source["cell"] + "/"
        check(prefix + "exact_core_members", {frozenset(c.members) for c in result.cores} == {frozenset(c) for c in expected["cores"]})
        paths = {path.members for core in result.cores for b in core.branches for path in b.paths}
        check(prefix + "prospective_path_members", {tuple(p) for p in expected["opposite_paths"]} <= paths)
        check(prefix + "no_truncation", not any(c.paths_truncated for c in result.cores))
        check(prefix + "still_partial_hdl", not export_combinational_verilog(control_view.result).complete)
        check(prefix + "power_facts_linked", any(b.supply_facts for c in result.cores for b in c.branches))
        check(prefix + "no_power_promotion", all(f.authority == "topology_only" for c in result.cores for b in c.branches for f in b.supply_facts))
        if source["cell"].endswith("refgen_ls"):
            b = result.cores[0].branches[0]
            check(prefix + "explicit_independent_inputs", b.entry_controls.status == "unproved" and set(b.entry_controls.controls) == {"in", "in_n"})
            check(prefix + "output_inverter_attachment", any((a.net, a.device, a.terminal) == tuple(expected["outside_attachment"]) for a in result.cores[0].attachments))
        if source["cell"].endswith("pwrdet_lshv2hv_0"):
            selected = [b for c in result.cores for b in c.branches
                        if {p.members for p in b.paths} == {tuple(p) for p in expected["opposite_paths"]}]
            check(prefix + "exact_controlled_two_branch_group", len(selected) == 1)
            b = selected[0]
            check(prefix + "independently_derived_complementarity", b.entry_controls.status == "proved_binary_functions")
            check(prefix + "shared_enable_preserved", b.common_controls == ("pd_hvb",))
            check(prefix + "distinct_input_output_supply_facts", all(f.driver.channel_high_nets == ("vpwrin",) for f in b.entry_controls.functions)
                  and all(f.high == "vpwrout" for f in b.supply_facts))
            enable = next(f for f in b.controls if f.net == "pd_hvb")
            check(prefix + "enable_function", enable.status == "proved_binary_function" and enable.inputs == ("pd_hv",) and enable.table == (1, 0))
        if source["cell"].endswith("amx_ls_bkp"):
            controls = {f.net for c in result.cores for b in c.branches for f in b.controls}
            check(prefix + "recurrence_and_powerdown_controls_retained", set(expected["remaining_dependencies"]) <= controls)
            check(prefix + "no_unproved_complementarity", not any(b.entry_controls.status == "proved_binary_functions" for c in result.cores for b in c.branches))
        nets = sorted({p.net for d in circuit.devices for p in d.connections} | set(circuit.pins))
        nmap = {net: "q" + str(len(nets) - i) for i, net in enumerate(nets)}
        dmap = {d.name: "z" + str(len(circuit.devices) - i) for i, d in enumerate(circuit.devices)}
        renamed = replace(circuit, name="anonymous", pins=tuple(nmap[p] for p in circuit.pins), devices=tuple(
            replace(d, name=dmap[d.name], connections=tuple(replace(p, net=nmap[p.net]) for p in d.connections)) for d in reversed(circuit.devices)))
        renamed_view = bind_control_logic(renamed, **{key: tuple(nmap[n] for n in values) for key, values in rails.items()})
        renamed_result = explain_level_transfer(renamed, control_view=renamed_view)
        check(prefix + "renaming_and_order_invariant", structural_signature(result) == structural_signature(renamed_result,
            {value: key for key, value in dmap.items()}, {value: key for key, value in nmap.items()}))
        actual_records.append({"source": source, "extraction": extraction, "explanation": result.to_dict()})

    # Compose the existing exact library driver -> oriented clamp -> mirror tags.
    profile = build_sky130_profile(UNIT / "evaluation/fixtures/logic-library")
    mirror_path = UNIT / "evaluation/fixtures/control-drivers/mirror_clamp.spice"
    parsed = from_file(mirror_path, spice_format="eldo", external_subcircuits={c.cell: c.pins for c in profile.contracts})
    circuit = parsed.subcircuits[0]
    models = {"authored_nmos": "nmos", "authored_pmos": "pmos"}
    circuit = replace(circuit, devices=tuple(replace(d, type=models[next(p.value for p in d.parameters if p.name == "model")])
        if d.type == "mosfet" else d for d in circuit.devices))
    authority = tuple(ChannelModel(identity, kind, "Authored ideal fixture; no electrical model qualification") for identity, kind in models.items())
    rails = {"vdd_nets": ("VPWR", "VPB"), "vss_nets": ("VGND", "VNB")}
    view = bind_control_logic(circuit, library=profile.contracts, definitions=profile.definitions, **rails)
    analysis = analyze_circuit(circuit, control_view=view, **rails)
    effects = explain_control_effects(analysis, channel_models=authority)
    check("effects/one_clamp", len(effects.clamps) == 1)
    check("effects/missing_controls_unknown", effects.clamps[0].state == "unknown")
    check("effects/diode_reference_retained", effects.clamps[0].clamp.diode_references == ("MREF",))
    check("effects/opposing_channel_retained", effects.clamps[0].clamp.opposing_rail_attachments == ("MPOS",))
    check("effects/mirror_tags_exposed", any(s.kind in {"current_mirror_block", "current_mirror_block_candidate"} for s in effects.clamps[0].structures))
    check("effects/exact_gate_attachments", {("bias", "MREF", "g"), ("bias", "MOUT", "g")} <=
          {terminal for s in effects.clamps[0].structures for terminal in s.terminals})
    for a, b in product((0, 1), repeat=2):
        outcome = explain_control_effects(analysis, controls={"A": a, "B": b}, channel_models=authority)
        check(f"effects/and_oracle/{a}{b}", outcome.clamps[0].state == ("conducting" if a and b else "open"))
    check("effects/partial_cofactor_off", explain_control_effects(analysis, controls={"A": 0}, channel_models=authority).clamps[0].state == "open")
    check("effects/partial_cofactor_unknown", explain_control_effects(analysis, controls={"A": 1}, channel_models=authority).clamps[0].state == "unknown")
    check("effects/intermediate_condition", explain_control_effects(analysis, controls={"q": 0}, channel_models=authority).clamps[0].state == "conducting")
    check("effects/target_condition", explain_control_effects(analysis, controls={"drive": 0}, channel_models=authority).clamps[0].state == "open")
    rejects("effects/contradictory_target", lambda: explain_control_effects(analysis, controls={"A": 1, "B": 1, "drive": 0}, channel_models=authority))
    rejects("effects/contradictory_intermediate", lambda: explain_control_effects(analysis, controls={"A": 1, "B": 1, "q": 1}, channel_models=authority))
    check("effects/missing_model_authority", not explain_control_effects(analysis).clamps)
    unbound = replace(analysis, logic_views=tuple(replace(v, control_view=None) for v in analysis.logic_views))
    check("effects/unbound_is_explicit", explain_control_effects(unbound).issues == ("no_bound_flat_control_evidence",))
    rejects("effects/foreign_scope", lambda: explain_control_effects(analysis, control_view=complementary_view))
    rejects("effects/foreign_rail_context", lambda: explain_control_effects(replace(analysis, vdd_nets=("VPWR",), logic_views=()), control_view=view))
    for bad in ({"absent": 1}, {"A": True}, {"A": 2}, {"VGND": 1}):
        rejects("effects/invalid_controls/" + str(bad), lambda bad=bad: explain_control_effects(analysis, controls=bad, channel_models=authority))
    with TemporaryDirectory() as temporary:
        saved = Path(temporary) / "analysis.json"
        save_analysis(analysis, saved)
        with patch("netlist_decomposition.control_drivers.recognize_logic", side_effect=AssertionError("recognition rerun")):
            check("effects/saved_query_no_rerun", explain_control_effects(load_analysis(saved), channel_models=authority) == effects)

    inventory = cases(UNIT.parent, include_reserve=True)
    chopper_case = next(case for case in inventory if "chopper" in case["id"].casefold())
    chopper, _ = prepare(chopper_case["path"], chopper_case)
    chopper_analysis = analyze_circuit(chopper, **{key: chopper_case[key] for key in ("vdd_nets", "vss_nets")})
    chopper_records = []
    for controls in ({}, {"vctl": 1, "vctl_not": 0}, {"vctl": 0, "vctl_not": 1}, {"vctl": 1, "vctl_not": 1}):
        result = explain_control_effects(chopper_analysis, controls=controls)
        check("effects/chopper_existing_query/" + str(controls), tuple(s.switch for s in result.switches) == switch_connectivity(chopper_analysis, controls=controls))
        check("effects/chopper_four_channels/" + str(controls), len(result.switches) == 4)
        chopper_records.append(result.to_dict())

    summary = {"passed": sum(c["passed"] for c in checks), "total": len(checks), "source_cases": len(actual_records),
               "scope": "Literal topology and qualified conditional queries; not electrical or whole-circuit equivalence"}
    result = {"date": "2026-10-05", "summary": summary, "checks": checks,
              "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in (
                  Path(__file__), prospective_path, sources_path, UNIT / "src/netlist_decomposition/level_transfer.py",
                  UNIT / "src/netlist_decomposition/control_effects.py")}}
    (output / "evidence.json").write_text(json.dumps(result, indent=2) + "\n")
    (output / "real-cases.json").write_text(json.dumps(actual_records, indent=2, default=str) + "\n")
    (output / "control-effects.json").write_text(json.dumps({"mirror": effects.to_dict(), "chopper": chopper_records}, indent=2) + "\n")
    print(json.dumps(summary))
    for check_row in checks:
        if not check_row["passed"]:
            print("FAIL", check_row["name"])
    return int(summary["passed"] != summary["total"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    raise SystemExit(run(parser.parse_args().output))
