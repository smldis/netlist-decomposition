"""Standalone source and one-connection controls for compound bias geometry."""
from __future__ import annotations
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys
UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))
from netlist_decomposition import decompose
from netlist_decomposition.engine import BlockCandidate, BlockIndex, CircuitGraph
from netlist_decomposition.compound_bias import resolve_compound_bias
from bias_network_controls import source_cases, prepared, renamed


KINDS = {"coupled_gate_source_reference", "multi_reference_controlled_stacks"}


def recognized(circuit, rails):
    index = BlockIndex()
    for t in decompose(circuit, **rails):
        if t.kind not in KINDS:
            index.add(BlockCandidate(t.kind, t.members, t.roles, t.nets, t.properties), rule=t.rule)
    resolve_compound_bias(CircuitGraph(circuit, **rails), index)
    return tuple(t for t in index if t.kind in KINDS)


def main():
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(); args.output.mkdir(parents=True, exist_ok=True)
    checks, examples = [], {}
    def check(name, value): checks.append({"name": name, "passed": bool(value)})
    expected = json.loads((UNIT / "evaluation/runs/2026-10-05-pipeline-expansion/analog/expectations.json").read_text())
    for case in source_cases():
        if not case["id"].startswith("loadbench/"): continue
        c = prepared(case); rails = {"vdd_nets": case["vdd_nets"], "vss_nets": case["vss_nets"]}
        tags = recognized(c, rails); key = case["id"]
        examples[key] = [dict(id=t.id, kind=t.kind, members=sorted(t.members), roles=t.roles, nets=t.nets, properties=t.properties) for t in tags]
        if key.endswith("12"):
            target = tuple(t for t in tags if t.kind == "coupled_gate_source_reference"
                           and t.devices_for("consumer") == (expected["compound"]["sym12"]["consumer"],))
            check(key + "/exact_coupled_reference", len(target) == 1 and target[0].devices_for("feeding_branch") == ("XNormalTransistorPmos12",)
                  and target[0].devices_for("gate_reference") == ("XDiodeTransistorPmos5",)
                  and target[0].devices_for("source_reference") == ("XDiodeTransistorPmos4",))
            changes = [("XNormalTransistorPmos9", "s", "wrong_source"), ("XNormalTransistorPmos9", "g", "wrong_gate"),
                       ("XDiodeTransistorPmos5", "s", "wrong_join"), ("XNormalTransistorPmos12", "g", "wrong_reference")]
            wanted_kind = "coupled_gate_source_reference"
        else:
            e = expected["compound"]["sym13"]
            target = tuple(t for t in tags if t.kind == "multi_reference_controlled_stacks"
                           and {t.devices_for("branch_1"), t.devices_for("branch_2")} == {tuple(e["reference_path"]), tuple(e["output_path"])})
            check(key + "/exact_multi_reference_stacks", len(target) == 1 and target[0].net_for("shared_upper_control") == e["upper_shared_gate"])
            check(key + "/separate_lower_controls", bool(target) and {target[0].net_for("lower_control_1"), target[0].net_for("lower_control_2")} == set(e["lower_distinct_gates"]))
            changes = [("XNormalTransistorNmos7", "g", "wrong_upper"), ("XNormalTransistorNmos7", "s", "wrong_join"),
                       ("XDiodeTransistorNmos1", "g", "broken_diode"), ("XNormalTransistorNmos8", "g", e["lower_distinct_gates"][0])]
            wanted_kind = "multi_reference_controlled_stacks"
        wanted_members = target[0].members if target else frozenset()
        for name, role, net in changes:
            changed = replace(c, devices=tuple(replace(d, connections=tuple(replace(p, net=net) if p.pin == role else p for p in d.connections))
                                                if d.name == name else d for d in c.devices))
            negative = recognized(changed, rails)
            check(key + f"/one_connection/{name}/{role}", not any(t.kind == wanted_kind and t.members == wanted_members for t in negative))
        other, nm, dm = renamed(c)
        renamed_tags = recognized(other, {k: tuple(nm[n] for n in values) for k, values in rails.items()})
        actual = {(t.kind, frozenset(t.members), tuple(t.nets)) for t in renamed_tags}
        projected = {(t.kind, frozenset(dm[n] for n in t.members), tuple((r, nm[n]) for r, n in t.nets)) for t in tags}
        check(key + "/rename", actual == projected)
        check(key + "/no_ratio_or_operation_claim", all(dict(t.properties).get("operation") == "unresolved" for t in tags))
    data = {"scope": "Exact compound reference geometry; not electrical generator or named mirror-variant proof",
            "checks": len(checks), "passed": sum(c["passed"] for c in checks), "results": checks, "examples": examples,
            "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in (
                Path(__file__).resolve(), UNIT / "src/netlist_decomposition/compound_bias.py")}}
    path = args.output / "compound-bias-controls.json"; path.write_text(json.dumps(data, indent=2) + "\n")
    first = args.output / "compound-bias-first-use.json"
    if not first.exists(): first.write_text(path.read_text())
    print(f"{data['passed']}/{data['checks']} pass")
    for c in checks:
        if not c["passed"]: print("FAIL", c["name"])
    return data["passed"] != data["checks"]


if __name__ == "__main__": raise SystemExit(main())
