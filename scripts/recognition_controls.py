"""Run small topology controls independently of dataset-provided annotations.

This is an executable recognition experiment, not a simulator. The expected
distinction is between an input differential pair, reciprocal gate/drain
cross-coupling, and a one-sided connection that satisfies neither predicate.
Both MOS polarities are exercised. No dataset labels or device-name semantics
are available to the recognizer. Use the containing ASS Python environment.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys

UNIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(UNIT / "src"))

from spice_canonical.canonical_netlist import from_text  # noqa: E402
from netlist_decomposition import decompose, suppress_false_stacks  # noqa: E402
from recognition_corpus import renamed_match  # noqa: E402


def cases():
    """Authored connectivity controls; expected pairs always concern M1/M2."""
    for polarity in ("N", "P"):
        source, opposite = ("0", "vdd") if polarity == "N" else ("vdd", "0")
        load_type = "P" if polarity == "N" else "N"
        for variant, gate1, gate2, differential, coupled in (
            ("input_pair", "in1", "in2", True, False),
            ("reciprocal", "right", "left", False, True),
            ("one_cross_left", "right", "in2", False, False),
            ("one_cross_right", "in1", "left", False, False),
        ):
            yield {
                "name": f"{polarity.lower()}_{variant}",
                "differential_pair": differential,
                "cross_coupled_pair": coupled,
                "netlist": f"""* Authored pair control: {polarity} {variant}
.model N NMOS
.model P PMOS
Mref bias bias {source} {source} {polarity}
Mtail tail bias {source} {source} {polarity}
M1 left {gate1} tail {source} {polarity}
M2 right {gate2} tail {source} {polarity}
ML1 left pBias {opposite} {opposite} {load_type}
ML2 right pBias {opposite} {opposite} {load_type}
MPref pBias pBias {opposite} {opposite} {load_type}
""",
            }
    for name, netlist in (
        ("split_sources", "M1 left right source1 0 N\nM2 right left source2 0 N\n"),
        ("unknown_polarity", "M1 left right tail 0 U\nM2 right left tail 0 U\n"),
        ("collapsed_nodes", "M1 node node tail 0 N\nM2 node node tail 0 N\n"),
        ("opposite_polarity", "M1 left right tail 0 N\nM2 right left tail vdd P\n"),
    ):
        yield {
            "name": name,
            "differential_pair": False,
            "cross_coupled_pair": False,
            "netlist": "* Authored exclusion control\n.model N NMOS\n.model P PMOS\n" + netlist,
        }
    for polarity in ("N", "P"):
        rail, opposite = ("0", "vdd") if polarity == "N" else ("vdd", "0")
        for variant, source, gate1, gate2, rails, candidate, coupled, supported in (
            ("declared_source_rail", rail, "in1", "in2", {"vdd_nets": ["vdd"], "vss_nets": ["0"]}, False, False, False),
            ("other_declared_rail", opposite, "in1", "in2", {"vdd_nets": ["vdd"], "vss_nets": ["0"]}, False, False, False),
            ("undeclared_rail_name", rail, "in1", "in2", {"vdd_nets": [], "vss_nets": []}, True, False, False),
            ("external_tail_port", "tail", "in1", "in2", {"vdd_nets": ["vdd"], "vss_nets": ["0"]}, True, False, True),
            ("reciprocal_on_rail", rail, "right", "left", {"vdd_nets": ["vdd"], "vss_nets": ["0"]}, False, True, False),
        ):
            yield {
                "name": f"{polarity.lower()}_{variant}", "differential_pair": False,
                "cross_coupled_pair": coupled, "differential_pair_candidate": candidate,
                "differential_input": supported, "rails": rails,
                "pins": ("tail",) if supported else (),
                "netlist": f"* Authored rail exclusion control\n.model N NMOS\n.model P PMOS\n"
                           f"M1 left {gate1} {source} {rail} {polarity}\n"
                           f"M2 right {gate2} {source} {rail} {polarity}\n",
            }
        # An unrelated channel reaches the rail: it must not make arbitrary
        # rail-sharing devices a pair or drive the optional pair-stack filter.
        yield {
            "name": f"{polarity.lower()}_stack_crossing_rail", "differential_pair": False,
            "cross_coupled_pair": False, "differential_pair_candidate": False,
            "retained_stack": ["Mbridge", "M1"],
            "netlist": f"* Authored optional-filter control\n.model N NMOS\n.model P PMOS\n"
                       f"Mbridge {rail} drive external {rail} {polarity}\n"
                       f"M1 left in1 {rail} {rail} {polarity}\n"
                       f"M2 right in2 {rail} {rail} {polarity}\n",
        }

    # Candidate evidence may omit a bias witness, but it must preserve the
    # same valid input geometry as stronger pair and stage interpretations.
    for polarity in ("N", "P"):
        rail, opposite = ("0", "vdd") if polarity == "N" else ("vdd", "0")
        load_type = "P" if polarity == "N" else "N"

        def biased_pair(first="left in1 tail", body=None, source="tail", bias_source=None):
            body = rail if body is None else body
            bias_source = rail if bias_source is None else bias_source
            return (f"* Authored shared input-geometry control\n.model N NMOS\n.model P PMOS\n"
                    f"Mref bias bias {bias_source} {rail} {polarity}\n"
                    f"Mtail {source} bias {bias_source} {rail} {polarity}\n"
                    f"M1 {first} {body} {polarity}\n"
                    f"M2 right in2 {source} {rail} {polarity}\n"
                    f"ML1 left load_bias {opposite} {opposite} {load_type}\n"
                    f"ML2 right load_bias {opposite} {opposite} {load_type}\n")

        for label, first in (("drain_gate", "left left tail"),
                             ("gate_source", "left tail tail"),
                             ("drain_source", "tail in1 tail")):
            yield {"name": f"{polarity.lower()}_self_connection_{label}",
                   "differential_pair": False, "cross_coupled_pair": False,
                   "check_input_projections": True, "netlist": biased_pair(first)}
        for label, source in (("matching", rail), ("opposite", opposite)):
            yield {"name": f"{polarity.lower()}_strict_bias_on_{label}_rail",
                   "differential_pair": False, "cross_coupled_pair": False,
                   "check_input_projections": True,
                   "netlist": biased_pair(f"left in1 {source}", source=source,
                                          bias_source="external_return")}
        yield {"name": f"{polarity.lower()}_distinct_body_biases",
               "differential_pair": True, "cross_coupled_pair": False,
               "differential_input": True, "netlist": biased_pair(body="body_bias")}
        for mutation in ("missing", "empty", "duplicate"):
            for pin in ("d", "g", "s"):
                yield {"name": f"{polarity.lower()}_{mutation}_{pin}",
                       "differential_pair": False, "cross_coupled_pair": False,
                       "check_input_projections": True,
                       "terminal_mutation": (mutation, pin), "netlist": biased_pair()}


def run():
    rows = []
    for case in cases():
        circuit = from_text(case["netlist"], spice_format="ngspice")
        top = replace(circuit.top, pins=case.get("pins", circuit.top.pins))
        if "terminal_mutation" in case:
            mutation, pin = case["terminal_mutation"]
            devices = []
            for device in top.devices:
                if device.name == "M1":
                    connections = device.connections
                    target = next(c for c in connections if c.pin == pin)
                    if mutation == "missing":
                        connections = tuple(c for c in connections if c.pin != pin)
                    elif mutation == "empty":
                        connections = tuple(replace(c, net="") if c.pin == pin else c
                                            for c in connections)
                    else:
                        connections = (*connections, replace(target, net="contradictory_net"))
                    device = replace(device, connections=connections)
                devices.append(device)
            top = replace(top, devices=tuple(devices))
        rails = case.get("rails", {"vdd_nets": ["vdd"], "vss_nets": ["0"]})
        tags = decompose(top, **rails)
        pair_members = frozenset({"M1", "M2"})
        observed = {
            kind: any(t.kind == kind and t.members == pair_members for t in tags)
            for kind in ("differential_pair", "cross_coupled_pair", "differential_pair_candidate")
        }
        if "differential_input" in case:
            observed["differential_input"] = any(t.kind == "differential_input" and t.members == pair_members for t in tags)
        if case.get("check_input_projections"):
            for kind in ("differential_input", "tail_current_path", "amplification_stage_candidate"):
                observed[kind] = any(t.kind == kind and pair_members <= t.members for t in tags)
        stage_claim = any(
            t.kind in {"transconductance", "amplification_stage"}
            and pair_members <= t.members for t in tags
        )
        expected = {kind: case.get(kind, case["differential_pair"]) for kind in observed}
        rename_ok = renamed_match(top, tags, rails)
        retained = tuple(case.get("retained_stack", ()))
        filter_ok = not retained or all(any(t.kind == "transistor_stack" and t.devices_for("ordered_devices") == retained
                                           for t in view) for view in (tags, suppress_false_stacks(tags)))
        rows.append({
            "name": case["name"], "netlist": case["netlist"],
            **({"terminal_mutation": case["terminal_mutation"]}
               if "terminal_mutation" in case else {}),
            "expected": expected, "observed": observed,
            "pair_promoted_to_stage_or_transconductance": stage_claim,
            "diagnostics": [d.message for d in circuit.diagnostics],
            "rails": rails, "pins": list(top.pins), "rename_invariant": rename_ok,
            "optional_stack_filter_preserves_rail_crossing": filter_ok,
            "passed": observed == expected
                and (case["differential_pair"] or not stage_claim)
                and not circuit.diagnostics and rename_ok and filter_ok,
        })
    sources = [Path(__file__), UNIT / "scripts/recognition_corpus.py", *sorted((UNIT / "src/netlist_decomposition").glob("*.py"))]
    return {
        "scope": "Authored structural controls; no simulation or independent circuit-accuracy estimate",
        "reference": "https://arxiv.org/html/2012.09051v2#S4.SS4 (Eq. 13)",
        "source_sha256": {
            str(path.relative_to(UNIT)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sources
        },
        "cases": rows,
        "passed": sum(row["passed"] for row in rows), "total": len(rows),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{result['passed']}/{result['total']} controls match the intended predicates; {args.output}")
    return 0 if result["passed"] == result["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
