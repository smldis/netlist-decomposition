"""Standalone controls for saved analysis identity and typed relation queries."""
from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from spice_canonical.canonical_netlist import BlackBox, Circuit, Connection, Device
from netlist_decomposition.analysis import (IdentityCorrespondence, analyze_circuit,
    analyze_logic_view, load_analysis, save_analysis)
from netlist_decomposition.engine import BlockTag, decompose
from netlist_decomposition.explanations import explain_pair_from_tags
from netlist_decomposition.logic import recognize_logic
from netlist_decomposition.relation_queries import relations, relation_edges, switch_connectivity, typed_paths


def device(name, kind, **pins):
    return Device(name, kind, tuple(Connection(pin, net) for pin, net in pins.items()))


def fixture():
    devices = (
        device("M1", "nmos", d="a", g="i1", s="tail", b="low"),
        device("M2", "nmos", d="b", g="i2", s="tail", b="low"),
        device("MT", "nmos", d="tail", g="bias", s="low", b="low"),
        device("R1", "resistor", p="a", n="high"), device("R2", "resistor", p="high", n="b"),
        device("N", "nmos", d="left", g="cn", s="right", b="low"),
        device("P", "pmos", d="right", g="cp", s="left", b="high"),
        device("C", "capacitor", p="a", n="i1"),
        device("RA", "resistor", p="left", n="sense"),
        device("RB", "resistor", p="sense", n="right"),
        device("NI", "nmos", d="logic_out", g="logic_in", s="low", b="low"),
        device("PI", "pmos", d="logic_out", g="logic_in", s="high", b="high"),
    )
    return Circuit("authored", ("left", "right", "cn", "cp", "sense", "high", "low"), devices)


def tag(identifier, kind, members=(), roles=(), nets=(), properties=()):
    return BlockTag(identifier, kind, frozenset(members), tuple(roles), tuple(nets), tuple(properties), "authored", 4)


def extra_tags():
    return (
        tag("SA", "authored_stage", ("M1",), nets=(("out", "a"),)),
        tag("SB", "authored_stage", ("M2",), nets=(("in", "a"), ("out", "b"))),
        tag("SC", "authored_stage", ("MT",), nets=(("in", "i1"),)),
        tag("direct1", "stage_signal_connection", ("M1", "M2"), nets=(("signal", "a"),),
            properties=(("producer_tag", "SA"), ("consumer_tag", "SB"))),
        tag("direct2", "stage_signal_connection", ("M1", "M2"), nets=(("signal", "a"),),
            properties=(("producer_tag", "SA"), ("consumer_tag", "SB"), ("alternative", "yes"))),
        tag("cap", "capacitor_signal_connection", ("M2", "MT", "C"), roles=(("capacitor", ("C",)),),
            nets=(("producer_output", "b"), ("consumer_input", "i1")),
            properties=(("producer_tag", "SB"), ("consumer_tag", "SC"))),
        tag("future", "future_relation", ("M1", "MT"), nets=(("source", "a"),)),
    )


def run():
    checks = []
    def check(name, condition):
        checks.append({"name": name, "passed": bool(condition)})
    def rejected(name, action):
        try:
            action()
        except (ValueError, TypeError):
            check(name, True)
        else:
            check(name, False)
    rails = {"vdd_nets": ("high",), "vss_nets": ("low",)}
    circuit = fixture()
    tags = decompose(circuit, **rails) + extra_tags()
    logic = recognize_logic(circuit, **rails)
    source = {"boundaries": [{"device": "external", "status": "unresolved"}],
              "occurrences": [{"device": "M1", "path": ["X", "M1"]}], "truncated": False}
    with patch("netlist_decomposition.analysis.run_decomposition", side_effect=AssertionError("rerun")), \
         patch("netlist_decomposition.analysis.recognize_logic", side_effect=AssertionError("rerun")), \
         patch("netlist_decomposition.explanations.decompose", side_effect=AssertionError("rerun")):
        result = analyze_circuit(circuit, tags=tags, logic_result=logic, source_evidence=source,
                                 include_hdl=True, **rails)
        check("supplied_tags_preserved", result.tags == tags)
        check("supplied_logic_reused", result.logic_views[0].result is logic)
        check("supplied_provenance_explicit", dict(result.provenance)["tags"] == "trusted_supplied_snapshot")
        check("explanations_no_rerun", explain_pair_from_tags(circuit, tags, "M1", "M2", **rails).status == "stage_recognized")
        check("measurements_exist", bool(result.measurements))
        check("all_alternatives", len(relations(result, kinds=("stage_signal_connection",))) == 2)
        check("generic_future_kind", relations(result, kinds=("future_relation",)) == (tags[-1],))
        check("net_member_query", relations(result, kinds=("future_relation",), members=("M1",), nets=("a",)) == (tags[-1],))
        check("direct_paths", len(typed_paths(result, "SA", "SB").paths) == 2)
        check("no_cap_as_direct", not typed_paths(result, "SA", "SC").paths)
        mixed = typed_paths(result, "SA", "SC", kinds=("direct", "capacitor"))
        check("typed_cap_paths", len(mixed.paths) == 2 and all(tuple(e.kind for e in p.edges) == ("direct", "capacitor") for p in mixed.paths))
        check("path_count_truncation", typed_paths(result, "SA", "SB", max_paths=1).truncated)
        check("path_hop_bound", not typed_paths(result, "SA", "SC", kinds=("direct", "capacitor"), max_hops=1).paths)
        check("combining_literal_edges", len([e for e in relation_edges(result) if e.kind == "combining"]) >= 2)
        check("partial_hdl", result.logic_views[0].hdl is not None and not result.logic_views[0].hdl.complete)
        check("source_boundary_preserved", result.source_evidence == source)
        source["boundaries"].clear()
        projected = result.source_evidence
        projected["occurrences"].clear()
        check("source_immutable", bool(result.source_evidence["boundaries"]) and bool(result.source_evidence["occurrences"]))
        payload = result.to_dict()
        payload["tags"].clear()
        check("projection_immutable", result.tags == tags)
        with TemporaryDirectory() as temporary:
            target = Path(temporary) / "analysis.json"
            save_analysis(result, target)
            restored = load_analysis(target)
            check("roundtrip_exact", restored == result)
            check("roundtrip_queries", typed_paths(restored, "SA", "SC", kinds=("direct", "capacitor")) == mixed)
            stale = result.to_dict()
            stale["circuit"]["devices"][0]["connections"][0]["net"] = "changed"
            target.write_text(json.dumps(stale))
            rejected("reject_changed_circuit_digest", lambda: load_analysis(target))
    for n in (None, 0, 1):
        for p in (None, 0, 1):
            controls = {k: v for k, v in (("cn", n), ("cp", p)) if v is not None}
            expected = "conducting" if n == 1 or p == 0 else "open" if n == 0 and p == 1 else "unknown"
            state = switch_connectivity(result, controls=controls)[0]
            check(f"switch_state_{n}_{p}", state.state == expected)
            paths = typed_paths(result, "left", "right", space="net", kinds=("switch",), controls=controls)
            check(f"conditional_path_{n}_{p}", bool(paths.paths) == (expected == "conducting"))
            if paths.paths:
                check(f"path_assumptions_{n}_{p}", paths.paths[0].conditions == (state,) and bool(state.assumptions))
            check(f"unknown_report_{n}_{p}", bool(paths.unresolved_switches) == (expected == "unknown"))
    check("switch_reverse", bool(typed_paths(result, "right", "left", space="net", kinds=("switch",), controls={"cn": 1}).paths))
    for label, controls in (("unknown_net", {"missing": 1}), ("nonbinary", {"cn": 2}),
                            ("bool", {"cn": True}), ("high_rail", {"high": 0}), ("low_rail", {"low": 1})):
        rejected("reject_" + label, lambda controls=controls: switch_connectivity(result, controls=controls))
    for label, kwargs in (("invalid_space", {"space": "scope"}), ("invalid_kind", {"kinds": ("wire_guess",)}),
                          ("zero_hops", {"max_hops": 0}), ("zero_paths", {"max_paths": 0})):
        rejected(label, lambda kwargs=kwargs: typed_paths(result, "SA", "SB", **kwargs))
    rejected("absent_path_endpoint", lambda: typed_paths(result, "absent", "SB"))
    rejected("duplicate_tag_ids", lambda: analyze_circuit(circuit, tags=(*tags, tags[0]), include_logic=False, **rails))
    rejected("absent_tag_member", lambda: analyze_circuit(circuit, tags=(tag("bad", "future", ("missing",)),), include_logic=False, **rails))
    rejected("absent_tag_net", lambda: analyze_circuit(circuit, tags=(tag("bad", "future", nets=(("x", "missing"),)),), include_logic=False, **rails))
    rejected("absent_tag_witness", lambda: analyze_circuit(circuit, tags=(tag("bad", "future", properties=(("stage_tag", "missing"),)),), include_logic=False, **rails))
    rejected("stale_logic_name", lambda: analyze_circuit(circuit, tags=tags, logic_result=replace(logic, circuit="other"), **rails))
    rejected("stale_logic_rails", lambda: analyze_circuit(circuit, tags=tags, logic_result=replace(logic, vss_nets=("other",)), **rails))
    rejected("scope_collision", lambda: analyze_circuit(circuit, tags=tags, hierarchy=result.logic_views, **rails))
    rejected("ambiguous_disabled_logic", lambda: analyze_circuit(circuit, tags=tags, logic_result=logic, include_logic=False, **rails))
    top = Circuit("preserved", ("logic_in", "logic_out", "high", "low"), (
        Device("XINV", "subcircuit", tuple(Connection(pin, net) for pin, net in
            (("A", "logic_in"), ("Y", "logic_out"), ("VP", "high"), ("VN", "low"))),
            black_box=BlackBox("known_inv", "named")),))
    from netlist_decomposition.logic import LogicCellContract, LogicOutput
    contract = LogicCellContract("known_inv", ("A", "Y", "VP", "VN"), ("A",),
        (LogicOutput("Y", (1, 0)),), ("VP",), ("VN",), "authored trusted Boolean interface")
    view = analyze_logic_view("hierarchical", top, library=(contract,), include_hdl=True, **rails)
    links = (IdentityCorrespondence("device", "NI", "hierarchical", "XINV", "authored expansion map"),
             IdentityCorrespondence("device", "PI", "hierarchical", "XINV", "authored expansion map"),
             IdentityCorrespondence("net", "logic_out", "hierarchical", "logic_out", "authored port map"))
    joined = analyze_circuit(circuit, tags=tags, logic_result=logic, hierarchy=(view,), correspondence=links, **rails)
    check("hierarchy_preserved", joined.logic_views[1] == view and view.hdl.complete)
    check("explicit_many_to_one", joined.correspondence == links)
    without = analyze_circuit(circuit, tags=tags, logic_result=logic, hierarchy=(view,), **rails)
    check("no_string_join", not without.correspondence)
    for label, bad in (("absent_flat", replace(links[0], flat_name="missing")),
                       ("absent_target", replace(links[0], scoped_name="missing")),
                       ("absent_scope", replace(links[0], scope="missing")),
                       ("no_basis", replace(links[0], basis=""))):
        rejected(label, lambda bad=bad: analyze_circuit(circuit, tags=tags, logic_result=logic, hierarchy=(view,), correspondence=(bad,), **rails))
    with TemporaryDirectory() as temporary:
        target = Path(temporary) / "hierarchy.json"
        save_analysis(joined, target)
        check("hierarchy_roundtrip", load_analysis(target) == joined)
    # Renaming cannot create an implicit join or alter channel conditions.
    names = {d.name: f"dev_{i}" for i, d in enumerate(circuit.devices)}
    nets = {c.net for d in circuit.devices for c in d.connections} | set(circuit.pins)
    netmap = {net: f"net_{i}" for i, net in enumerate(sorted(nets))}
    renamed = replace(circuit, pins=tuple(netmap[n] for n in circuit.pins), devices=tuple(
        replace(d, name=names[d.name], connections=tuple(replace(c, net=netmap[c.net]) for c in reversed(d.connections))) for d in circuit.devices))
    renamed_result = analyze_circuit(renamed, vdd_nets=(netmap["high"],), vss_nets=(netmap["low"],), include_logic=False)
    check("renamed_switch_count", len(switch_connectivity(renamed_result)) == 1)
    check("renamed_condition", switch_connectivity(renamed_result, controls={netmap["cn"]: 1})[0].state == "conducting")
    # Shared controls are a single supplied variable; the ideal parallel channel
    # remains conducting for either binary value, but unknown stays unknown.
    shared = replace(circuit, devices=tuple(replace(d, connections=tuple(
        replace(c, net="cn") if c.net == "cp" else c for c in d.connections)) for d in circuit.devices))
    shared_result = analyze_circuit(shared, include_logic=False, **rails)
    for value in (0, 1):
        state = switch_connectivity(shared_result, controls={"cn": value})[0]
        check(f"shared_control_{value}", state.state == "conducting" and state.controls == (("cn", value),))
    check("shared_unknown", switch_connectivity(shared_result)[0].state == "unknown")
    body_unknown = replace(circuit, devices=tuple(replace(d, connections=tuple(
        replace(c, net="well") if c.pin == "b" else c for c in d.connections)) if d.name == "N" else d for d in circuit.devices))
    unknown_result = analyze_circuit(body_unknown, include_logic=False, **rails)
    state = switch_connectivity(unknown_result, controls={"cn": 1})[0]
    check("unknown_body_retained", "N:body_rail_membership=unresolved" in state.qualifications and state.state == "conducting")
    # Gate-level unresolved issues use gate IDs, distinct from device IDs.
    cycle = Circuit("cycle", ("high", "low"), (
        device("N1", "nmos", d="x", g="y", s="low", b="low"),
        device("P1", "pmos", d="x", g="y", s="high", b="high"),
        device("N2", "nmos", d="y", g="x", s="low", b="low"),
        device("P2", "pmos", d="y", g="x", s="high", b="high")))
    cycle_result = analyze_circuit(cycle, include_hdl=True, **rails)
    check("cycle_gate_id_issues", any(issue.code == "combinational_cycle" for issue in cycle_result.logic_views[0].result.unresolved))
    check("cycle_no_hdl", cycle_result.logic_views[0].hdl is None and bool(cycle_result.logic_views[0].hdl_error))
    from netlist_decomposition.control_drivers import bind_control_logic, explain_control_driver
    bound = bind_control_logic(circuit, **rails)
    with patch("netlist_decomposition.control_drivers.recognize_logic", side_effect=AssertionError("rerun")):
        with_control = analyze_circuit(circuit, tags=tags, control_view=bound, **rails)
        check("control_binding_reused", with_control.logic_views[0].control_view is bound)
        with TemporaryDirectory() as temporary:
            target = Path(temporary) / "controls.json"
            save_analysis(with_control, target)
            restored = load_analysis(target)
            check("control_view_roundtrip", restored == with_control)
            check("saved_driver_no_rerun", explain_control_driver(restored.logic_views[0].control_view, "logic_out") == explain_control_driver(bound, "logic_out"))
    rejected("stale_control_binding", lambda: analyze_circuit(circuit, tags=tags,
        control_view=replace(bound, result_sha256="0" * 64), **rails))
    path_source = analyze_circuit(circuit, tags=tags, include_logic=False,
        source_evidence={"location": Path("some/source.sp")}, **rails)
    check("canonical_path_evidence", path_source.source_evidence["location"] == "some/source.sp")
    sources = [Path(__file__), *(UNIT / "src/netlist_decomposition" / name for name in ("analysis.py", "relation_queries.py", "explanations.py"))]
    return {"scope": "Authored immutable analysis and ideal typed-connectivity controls; no electrical simulation",
            "checks": checks, "passed": sum(c["passed"] for c in checks), "total": len(checks),
            "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(f"{result['passed']}/{result['total']} analysis controls pass")
    raise SystemExit(result["passed"] != result["total"])
