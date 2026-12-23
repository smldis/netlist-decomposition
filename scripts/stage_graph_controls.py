"""Source and counterexample checks for directed stage graphs; no simulation."""
from __future__ import annotations

import argparse
from dataclasses import asdict, replace
import hashlib
import itertools
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from spice_canonical.canonical_netlist import Circuit, Connection, Device, Parameter
from netlist_decomposition.analysis import analyze_circuit, load_analysis, save_analysis
from netlist_decomposition.engine import BlockTag
from netlist_decomposition.graph_algorithms import strongly_connected
from netlist_decomposition.stage_graph import build_stage_graph, common_mode_controls, control_loop_candidates, directed_stage_paths
from recognition_corpus import cases, prepare


def mos(name, d, g, s="lo"):
    return Device(name, "nmos", tuple(Connection(k, n) for k, n in (("d", d), ("g", g), ("s", s), ("b", s))))


def passive(kind, name, a, b, *parameters):
    return Device(name, kind, (Connection("p", a), Connection("n", b)), tuple(parameters))


def stage(name, members, input_net, output_net):
    return BlockTag(name, "amplification_stage_candidate", frozenset(members),
        (("transconductance", tuple(members)),), (("in_1", input_net), ("out_1", output_net)), (),
        "authored interface fixture, not a recognized electrical stage", 4)


def authored(coupling="direct", *, excitation=False, overlap=False):
    first = "o2" if coupling == "direct" else "feedback"
    devices = (mos("M1", "o1", first), mos("M2", "o2", "o1"))
    if coupling != "direct":
        params = (Parameter("dc", "0"),) if coupling == "vsource" else ()
        if excitation:
            params += (Parameter("ac", "1"),)
        devices += (passive(coupling, "K", "o2", "feedback", *params),)
    circuit = Circuit("authored_loop", ("lo", "hi"), devices)
    tags = (stage("a", ("M1", "M2") if overlap else ("M1",), first, "o1"),
            stage("b", ("M2",), "o1", "o2"))
    return analyze_circuit(circuit, tags=tags, vdd_nets=("hi",), vss_nets=("lo",), include_logic=False)


def run(output):
    checks, rows = [], []
    def check(name, condition): checks.append({"name": name, "passed": bool(condition)})
    # All directed graphs on three vertices: compare SCCs with an independently
    # computed reachability equivalence, including self-arcs and disconnected vertices.
    vertices = ("a", "b", "c")
    possible = tuple(itertools.product(vertices, repeat=2))
    for mask in range(1 << len(possible)):
        arcs = tuple(arc for i, arc in enumerate(possible) if mask & (1 << i))
        reach = {(v, v) for v in vertices} | set(arcs)
        for k in vertices:
            for i in vertices:
                for j in vertices:
                    if (i, k) in reach and (k, j) in reach: reach.add((i, j))
        expected = {tuple(v for v in vertices if (start, v) in reach and (v, start) in reach) for start in vertices}
        check(f"scc/{mask}", set(strongly_connected(vertices, arcs)) == expected)
    for coupling in ("direct", "resistor", "capacitor", "vsource"):
        a = authored(coupling)
        for mode in ("dc", "ac"):
            g = build_stage_graph(a, analysis_mode=mode)
            loops = control_loop_candidates(g)
            expected = 0 if coupling == "capacitor" and mode == "dc" else 1
            check(f"authored/{coupling}/{mode}/count", len(loops.candidates) == expected)
            check(f"authored/{coupling}/{mode}/not_operation", all("feedback_sign" in c.unresolved for c in loops.candidates))
            if coupling == "vsource":
                check(f"probe/{mode}/identity", any(s.kind == ("zero_dc_probe" if mode == "dc" else "zero_ac_source") and s.members == {"K"}
                    for e in g.edges for s in e.steps))
    excited = authored("vsource", excitation=True)
    check("probe/excitation_separate_dc_mode", len(control_loop_candidates(build_stage_graph(excited)).candidates) == 1)
    ac_excited = build_stage_graph(excited, analysis_mode="ac")
    check("probe/excitation_ac_boundary", not control_loop_candidates(ac_excited).candidates
          and any(i.code == "source_boundary_not_crossed" for i in ac_excited.issues))
    source = excited.circuit.devices[-1]
    zero_ac = replace(excited.circuit, devices=(*excited.circuit.devices[:-1], replace(source,
        parameters=(Parameter("dc", "20"), Parameter("ac", "0")))))
    offset = analyze_circuit(zero_ac, tags=excited.tags, include_logic=False)
    check("probe/dc_offset_not_dc_wire", not control_loop_candidates(build_stage_graph(offset)).candidates)
    check("probe/zero_ac_keeps_dc_offset", len(control_loop_candidates(build_stage_graph(offset, analysis_mode="ac")).candidates) == 1
          and offset.power_evidence.voltages[0].value == "20")
    direct = build_stage_graph(authored("resistor"))
    paths = directed_stage_paths(direct, "b", "a")
    check("paths/heterogeneous_route", len(paths.paths) == 1 and any(s.kind == "resistor" for e in paths.paths[0].edges for s in e.steps))
    check("paths/depth_bound", directed_stage_paths(direct, "b", "a", max_stages=1).depth_limited)
    check("paths/overlap_rejected", not directed_stage_paths(build_stage_graph(authored(overlap=True)), "a", "b").paths)
    check("ownership/overlap_rejected", not control_loop_candidates(build_stage_graph(authored(overlap=True))).candidates)
    limited = control_loop_candidates(build_stage_graph(authored()), max_stages=1)
    check("bounds/length_reported", not limited.candidates and limited.depth_limited)
    g = build_stage_graph(authored("resistor"), max_passive_hops=0)
    check("bounds/passive_depth_reported", g.truncated and not control_loop_candidates(g).candidates)
    # Internal mirror gate on a stage output is not a transfer around the stage.
    c = Circuit("internal_reference", ("lo", "hi", "input"), (mos("M1", "out", "input"), mos("M2", "inner", "out")))
    a = analyze_circuit(c, tags=(stage("a", ("M1", "M2"), "input", "out"),), include_logic=False)
    check("internal_reference/no_artificial_stage_loop", not control_loop_candidates(build_stage_graph(a)).candidates)
    # The same source topology under arbitrary renaming has the same cycle witnesses.
    a = authored("resistor")
    mapping = {n: "renamed_" + n for d in a.circuit.devices for c in d.connections for n in (c.net,)}
    c = replace(a.circuit, pins=tuple(mapping.get(n, "renamed_" + n) for n in a.circuit.pins),
        devices=tuple(replace(d, name="x_" + d.name, connections=tuple(replace(c, net=mapping[c.net]) for c in d.connections)) for d in a.circuit.devices))
    tags = tuple(replace(t, id="x_" + t.id, members=frozenset("x_" + n for n in t.members),
        roles=tuple((k, tuple("x_" + n for n in names)) for k, names in t.roles),
        nets=tuple((k, mapping[n]) for k, n in t.nets)) for t in a.tags)
    renamed = analyze_circuit(c, tags=tags, include_logic=False)
    check("renaming/same_loop", len(control_loop_candidates(build_stage_graph(renamed)).candidates) == 1)

    inventory = {c["id"]: c for c in cases(UNIT.parent, include_reserve=True)}
    ids = ("ldo/analog_pmic", "regulator/mabrains-divider-ldo", "regulator/sky130-rl-parent-fixture",
           "parallel/cmfb_002_5t_pmos_input", "parallel/current_starved_ring_vco", "additional/infineon-adc-comparator")
    results = {}
    for identifier in ids:
        case = inventory[identifier]
        circuit, source = prepare(case["path"], case)
        a = analyze_circuit(circuit, vdd_nets=case["vdd_nets"], vss_nets=case["vss_nets"], source_evidence=source)
        g = build_stage_graph(a)
        loops = control_loop_candidates(g)
        cmfb = common_mode_controls(a, g, loops)
        results[identifier] = (a, g, loops, cmfb)
        check(identifier + "/every_edge_bound", all(e.source in {n.id for n in g.nodes} and e.target in {n.id for n in g.nodes} for e in g.edges))
        check(identifier + "/no_core_reuse", all(len(set().union(*(next(n.core_members for n in g.nodes if n.id == s) for s in loop.stages)))
            == sum(len(next(n.core_members for n in g.nodes if n.id == s)) for s in loop.stages) for loop in loops.candidates))
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "analysis.json"
            save_analysis(a, p)
            with patch("netlist_decomposition.analysis.decompose", side_effect=AssertionError("reran decomposition")):
                loaded = load_analysis(p)
                check(identifier + "/saved_query", build_stage_graph(loaded) == g)
        rows.append({"id": identifier, "source_sha256": hashlib.sha256(Path(case["path"]).read_bytes()).hexdigest(),
            "nodes": len(g.nodes), "edges": len(g.edges), "loops": asdict(loops), "cmfb": [asdict(v) for v in cmfb]})
    for identifier in ids[:2]:
        check(identifier + "/actual_output_return", any(any(e.output_net == "vout" for e in loop.edges)
            for loop in results[identifier][2].candidates))
    parent = results[ids[2]][2]
    check("parent/literal_feedback_scope", any(any(e.output_net == "vreg" for e in l.edges) for l in parent.candidates))
    check("parent/dc_probe_scope_retained", any(any(s.kind == "zero_dc_probe" and "Vprobe1" in s.members
          for e in l.edges for s in e.steps) for l in parent.candidates))
    ac_parent = control_loop_candidates(build_stage_graph(results[ids[2]][0], analysis_mode="ac"))
    check("parent/excited_probe_separates_ac", not any(any(s.members == {"Vprobe1"} for e in l.edges for s in e.steps) for l in ac_parent.candidates))
    cmfb = results[ids[3]][3]
    check("cmfb/sensing_comparison_interface", bool(cmfb) and all(v.comparison_inputs == ("vref",) for v in cmfb))
    check("cmfb/open_scope_not_closed", all(not v.closed_candidates and not v.actuated_stages for v in cmfb)
          and not results[ids[3]][2].candidates)
    ring = results[ids[4]][2]
    check("vco/five_stage_cycle", any(len(l.stages) == 5 and l.classification == "digital_recurrence_topology" for l in ring.candidates))
    adc = results[ids[5]][0]
    dc, ac = build_stage_graph(adc), build_stage_graph(adc, analysis_mode="ac")
    check("adc/capacitors_only_ac", not any(s.kind == "capacitor" for e in dc.edges for s in e.steps)
          and {next(iter(s.members)) for e in ac.edges for s in e.steps if s.kind == "capacitor"} >= {"C0", "C1", "C2", "C4"})
    source_files = [Path(__file__), *(UNIT / "src/netlist_decomposition" / name for name in ("stage_graph.py", "graph_algorithms.py", "power_domains.py"))]
    data = {"scope": "Bounded directed-interface graph evidence; authored tag fixtures are query controls, not circuit recognition claims",
        "checks": checks, "passed": sum(c["passed"] for c in checks), "total": len(checks), "cases": rows,
        "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files}}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(data, indent=2, default=lambda x: sorted(x) if isinstance(x, frozenset) else str(x)) + "\n")
    print(f"{data['passed']}/{data['total']}")
    for c in checks:
        if not c["passed"]: print("FAIL", c["name"])
    return 0 if data["passed"] == data["total"] else 1


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    raise SystemExit(run(p.parse_args().output))
