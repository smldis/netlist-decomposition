"""Exercise frozen circuit questions through the new consumer APIs.

Checks source-selected witnesses and abstentions, not whole-circuit accuracy.
The original task sheet remains immutable; this emits a separate outcome sheet.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from recognition_corpus import UNIT, cases, prepare
from netlist_decomposition.analysis import analyze_circuit, save_analysis, load_analysis
from netlist_decomposition.relation_queries import relations, relation_edges, typed_paths, switch_connectivity
from netlist_decomposition.control_drivers import bind_control_logic, logic_prerequisite_audit
from netlist_decomposition.library_profiles import build_sky130_profile
from netlist_decomposition.logic import recognize_logic, evaluate_logic
from spice_canonical.canonical_netlist import from_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    prospective = UNIT / "evaluation/runs/2026-10-05-iterations/prospective.json"
    tasks = json.loads(prospective.read_text())["tasks"]
    inventory = {c["id"]: c for c in cases(UNIT.parent, include_reserve=True)}
    analyses, records = {}, []
    for task in tasks:
        tid, scope = task["task_id"], task["circuit_scope"]
        checks = []
        def check(name, passed):
            checks.append({"name": name, "passed": bool(passed)})
        if scope not in analyses:
            if scope == "example/composed-library-chain":
                profile = build_sky130_profile(UNIT / "evaluation/fixtures/logic-library")
                data = from_file(UNIT / "evaluation/logic-example/input.spice", spice_format="eldo",
                                 external_subcircuits={c.cell: c.pins for c in profile.contracts})
                circuit = next(c for c in data.subcircuits if c.name == "logic_chain")
                high, low = ("VPWR", "VPB"), ("VGND", "VNB")
                logic = recognize_logic(circuit, vdd_nets=high, vss_nets=low,
                                        library=profile.contracts, definitions=profile.definitions)
                analysis = analyze_circuit(circuit, vdd_nets=high, vss_nets=low,
                                           logic_result=logic, include_hdl=True,
                                           source_evidence={"profile": profile.name})
            else:
                case = inventory[scope]
                circuit, evidence = prepare(case["path"], case)
                analysis = analyze_circuit(circuit, **{k: case[k] for k in ("vdd_nets", "vss_nets")},
                                           source_evidence=evidence, include_hdl=True)
            analyses[scope] = analysis
        a = analyses[scope]
        tags = lambda kind: relations(a, kinds=(kind,))
        logic = a.logic_views[0].result
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "analysis.json"
            save_analysis(a, path)
            check("saved_result_roundtrip", load_analysis(path) == a)
        if tid == "U01":
            check("stage_interface", len(tags("amplification_stage")) == 1 and len(a.measurements) == 4)
        elif tid == "U02":
            check("two_stages_with_direct_witness", len(tags("amplification_stage")) == 2 and
                  any(e.kind == "direct" and len(e.witnesses) >= 3 for e in relation_edges(a)))
        elif tid == "U03":
            caps = tags("capacitor_signal_connection")
            check("four_exact_capacitors", {n for t in caps for n in t.devices_for("capacitor")} == {"C0", "C1", "C2", "C4"})
            check("direct_distinct", len(tags("stage_signal_connection")) == 2)
            check("unresolved_leaves_preserved", len(a.source_evidence["boundaries"]) == 7)
            for edge in (e for e in relation_edges(a) if e.kind == "capacitor" and e.space == "block"):
                check("capacitor_not_wire:" + edge.witnesses[0], not typed_paths(a, edge.source, edge.target).paths)
        elif tid == "U04":
            audit = logic_prerequisite_audit(bind_control_logic(a.circuit, result=logic))
            check("no_unjustified_driver", not logic.gates)
            check("missing_body_and_interface_evidence", {"unproved_body_supply", "opaque_or_missing_interface"} <= {i.code for i in audit})
        elif tid == "U05":
            check("automatic_boundary_current", any(dict(t.properties).get("mechanism") == "boundary_terminal"
                  and "ibn_2u5_ai" in dict(t.nets).values() for t in tags("tail_current_path")))
        elif tid == "U06":
            branches = tags("current_transfer_branch")
            got = {(t.devices_for("input_device")[0], t.net_for("junction"), frozenset(t.devices_for("upper_devices"))) for t in branches}
            check("exact_current_interfaces", got == {("XRFP", "drfp", frozenset(("XQ1", "XQ2"))),
                                                       ("XRFN", "drfn", frozenset(("XQ3", "XQ4")))})
            check("complete_disjoint_feed_relation", len(tags("resistor_coupled_current_transfer")) == 1)
            pins = {d.name: {p.pin: p.net for p in d.connections} for d in a.circuit.devices}
            check("independent_literal_terminal_audit", all(pins[lower]["d"] == junction and all(pins[u]["s"] == junction for u in uppers)
                  for lower, junction, uppers in got))
        elif tid in {"U07", "U08"}:
            check("four_channels", len(switch_connectivity(a)) == 4)
            check("unknown_is_unknown", all(s.state == "unknown" for s in switch_connectivity(a)))
            if tid == "U08":
                # Source-inspected straight/crossed phase connectivity; names
                # never imply that either valuation is actually supplied.
                for values, destination in (({"vctl": 1, "vctl_not": 0}, "vb_p"),
                                            ({"vctl": 0, "vctl_not": 1}, "vb_n")):
                    result = typed_paths(a, "va_p", destination, space="net", kinds=("switch",), controls=values)
                    check("conditioned_path:" + destination, len(result.paths) == 1 and bool(result.paths[0].conditions))
                check("unassigned_has_no_proved_path", not typed_paths(a, "va_p", "vb_p", space="net", kinds=("switch",)).paths)
        elif tid == "U09":
            check("topology_without_state_model", len(tags("complementary_switch_channel")) == 8 and
                  len(tags("switched_capacitor_attachment")) == 16 and not logic.gates)
        elif tid == "U10":
            hdl = a.logic_views[0].hdl
            check("buffer_only_partial_hdl", hdl is not None and not hdl.complete and len(hdl.included_gates) == 2 and hdl.inputs == ("n5",))
            check("ring_retained", bool(tags("cmos_signal_cycle")))
        elif tid == "U11":
            devices = [{p.pin: p.net for p in d.connections} for d in a.circuit.devices if d.type == "pmos"]
            check("nonrail_pmos_source_visible", any(p.get("s") == "vctl" for p in devices) and "vctl" not in a.vdd_nets)
            check("no_static_proof", not logic.gates)
        elif tid in {"U12", "U13"}:
            check("literal_loop_and_options", len(tags("regulator_loop_candidate")) == 1 and
                  sum("regulator_loop_candidate" == m.basis for m in a.measurements) >= 5)
        elif tid == "U14":
            check("open_feedback_preserved", not tags("regulator_loop_candidate") and bool(tags("amplification_stage_candidate")))
            check("opaque_passives_preserved", {b["device"] for b in a.source_evidence["boundaries"]} == {"XCfb", "XRfb"})
        elif tid == "U15":
            loops = tags("regulator_loop_candidate")
            check("one_literal_loop", len(loops) == 1 and any(n.startswith("x1/") for n in loops[0].members)
                  and not any(n.startswith("x2/") for n in loops[0].members))
            check("both_occurrences_preserved", all(any(d.name.startswith(prefix) for d in a.circuit.devices) for prefix in ("x1/", "x2/")))
        elif tid == "U16":
            check("local_feedback_only", any(t.members == {"XM1", "XM2"} for t in tags("source_output_local_feedback"))
                  and not tags("amplification_stage") and not tags("amplification_stage_candidate"))
        elif tid == "U17":
            check("combining_junction", any(t.members == {"RMN", "RMP"} and t.net_for("junction") == "cm_sense"
                  for t in tags("resistive_combining_network")))
            check("stage_attachment", bool(tags("resistive_input_connection")))
        elif tid == "U18":
            check("complete_library_hdl", a.logic_views[0].hdl is not None and a.logic_views[0].hdl.complete and len(logic.gates) == 4)
            for i in range(8):
                values = dict(zip(("A", "B", "C"), ((i >> 2) & 1, (i >> 1) & 1, i & 1)))
                check(f"chain_vector:{i}", evaluate_logic(logic, values)["Y"] == int(not ((values["A"] and values["B"]) or values["C"])))
        abstention = tid in {"U04", "U09", "U11"}
        records.append({**task, "after_status": task["current_status"] if abstention else "supported_now",
                        "outcome": "correct_abstention" if abstention else "newly_answerable_task" if task["current_status"] != "supported_now" else "preserved_supported_task",
                        "checks": checks, "passed": all(c["passed"] for c in checks)})
    result = {"scope": "Frozen task acceptance, not accuracy or electrical qualification", "tasks": records,
              "summary": {"passed": sum(r["passed"] for r in records), "total": len(records),
                          "checks_passed": sum(c["passed"] for r in records for c in r["checks"]),
                          "checks_total": sum(len(r["checks"]) for r in records),
                          "outcomes": dict(Counter(r["outcome"] for r in records))},
              "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in [Path(__file__), prospective, *sorted((UNIT / "src/netlist_decomposition").glob("*.py"))]}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    with args.output.with_suffix(".csv").open("w", newline="") as stream:
        fields = ("task_id", "circuit_scope", "user_task", "current_status", "after_status", "outcome", "passed")
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader(); writer.writerows(records)
    print(result["summary"])
    for row in records:
        for check in row["checks"]:
            if not check["passed"]:
                print("FAILED", row["task_id"], check["name"])
    return int(not all(r["passed"] for r in records))


if __name__ == "__main__":
    raise SystemExit(main())
