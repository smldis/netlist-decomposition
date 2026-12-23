"""First-use source-witness evaluation of four reserved domain/output scopes.

Checks exact source predicates and explicit limits, not electrical correctness.
The prospective sheet is immutable; each run writes a separate outcome record.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import quote

from recognition_corpus import UNIT, prepare
from netlist_decomposition import (
    analyze_circuit, bind_control_logic, discover_power_domains,
    explain_control_effects, explain_level_transfer, load_analysis, save_analysis,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    frozen = UNIT / "evaluation/fixtures/domain-heldout/expectations.json"
    cases = json.loads(frozen.read_text())["cases"]
    records = []
    for case in cases:
        checks = []
        def check(name, value):
            checks.append({"name": name, "passed": bool(value)})
        path = UNIT / case["path"]
        check("prospective_source_unchanged", hashlib.sha256(path.read_bytes()).hexdigest() == case["sha256"])
        circuit, source = prepare(path, case)
        rails = {key: tuple(case[key]) for key in ("vdd_nets", "vss_nets")}
        controls = bind_control_logic(circuit, **rails)
        analysis = analyze_circuit(circuit, control_view=controls, include_hdl=True,
                                   source_evidence=source, **rails)
        power = analysis.power_evidence
        transfer = explain_level_transfer(circuit, control_view=controls, power_evidence=power)
        effects = explain_control_effects(analysis)
        pins = {d.name: {p.pin: p.net for p in d.connections} for d in circuit.devices}
        caps = {d.device: d for d in power.devices}
        kinds = Counter(t.kind for t in analysis.tags)
        check("complete_expansion", not source["truncated"])
        check("automatic_power_requires_no_rail_arguments", power == discover_power_domains(circuit))
        check("no_numeric_or_declared_supply_authority_in_bare_source",
              all(p.authority == "topology_only" for p in power.pairs))
        hdl = analysis.logic_views[0].hdl
        check("no_complete_hdl_for_unproved_source", hdl is None or not hdl.complete)
        with TemporaryDirectory() as temporary:
            saved = Path(temporary) / "analysis.json"
            save_analysis(analysis, saved)
            with patch("netlist_decomposition.analysis.decompose", side_effect=AssertionError("rerun")), \
                 patch("netlist_decomposition.analysis.recognize_logic", side_effect=AssertionError("rerun")), \
                 patch("netlist_decomposition.analysis.discover_power_domains", side_effect=AssertionError("rerun")):
                restored = load_analysis(saved)
                check("saved_analysis_roundtrip_without_recognition", restored == analysis)
                check("saved_transfer_reuse", explain_level_transfer(restored.circuit,
                      control_view=restored.logic_views[0].control_view,
                      power_evidence=restored.power_evidence) == transfer)
                check("saved_effect_reuse", explain_control_effects(restored) == effects)
            old_data = analysis.to_dict()
            del old_data["power_evidence"]
            saved.write_text(json.dumps(old_data))
            check("older_snapshot_without_power_loads", load_analysis(saved).power_evidence is None)
        expected = case["expected"]
        if case["circuit"] == "sg13g2_LevelUp":
            matches = [c for c in transfer.cores if set(c.members) == set(expected["core_members"])]
            check("exact_reciprocal_core", len(matches) == 1 and set(matches[0].nodes) == set(expected["core_nodes"]))
            branches = matches[0].branches if matches else ()
            check("exact_entry_branches", any({n for p in b.paths for n in p.members} == set(expected["entry_devices"])
                  and {n for p in b.paths for n in p.controls} == set(expected["entry_controls"]) for b in branches))
            check("body_role_gap_blocks_complementarity", all(b.entry_controls.status != "proved_binary_functions" for b in branches))
            check("output_inverter_literal_only", pins["XN0"]["d"] == pins["XP0"]["d"] == "o"
                  and pins["XN0"]["g"] == pins["XP0"]["g"] == "net4")
            check("separate_channel_and_body", caps["XN0"].net("source") == "vss"
                  and caps["XN0"].net("body") == quote(expected["missing_body_role"], safe=""))
            check("unresolved_tap_retained", any(b["device"] == expected["unresolved_tap"] for b in source["boundaries"]))
        elif case["circuit"] == "sg13g2_LevelDown":
            check("no_reciprocal_pair", not transfer.cores)
            check("source_follower_literal_output", caps["XN0"].net("source") == expected["source_follower_output"])
            check("opaque_protection_retained", any(b["device"] == expected["opaque_protection"] for b in source["boundaries"]))
            check("body_not_merged_with_source", caps["XN0"].net("body") == quote(expected["missing_body_role"], safe="")
                  and caps["XN0"].net("source") != caps["XN0"].net("body"))
        elif case["circuit"] == "half_bridge":
            pairs = [t for t in analysis.tags if t.kind == "dual_control_output_pair"
                     and t.members == set(expected["distinct_output_gate_devices"])]
            check("exact_half_bridge_output_pair", len(pairs) == 1 and pairs[0].net_for("output") == expected["output"])
            check("distinct_output_controls", len(pairs) == 1 and {pairs[0].net_for("n_control"), pairs[0].net_for("p_control")} == set(expected["gates"]))
            check("control_cycle_retained", any(issue.code == "combinational_cycle" for issue in controls.result.unresolved))
            check("deadtime_unproved", all(dict(t.properties).get("operation") == "unresolved" for t in pairs))
        else:
            check("source_output_and_body_following_visible", all(caps[name].net("source") == net
                  and caps[name].net("body") == net for name, net in expected["source_output_devices"].items()))
            devices = {d.name: d for d in circuit.devices}
            check("bootstrap_capacitors_retained", all(devices[n].type == "capacitor" for n in expected["bootstrap_capacitors"]))
            check("source_output_not_common_drain_output_pair", not any(t.kind == "dual_control_output_pair"
                  and t.net_for("output") in {"vop", "von"} for t in analysis.tags))
        records.append({"id": case["id"], "lineage": case["lineage"], "checks": checks,
                        "passed": all(c["passed"] for c in checks), "source": source,
                        "analysis": analysis.to_dict(), "transfer": transfer.to_dict(), "effects": effects.to_dict(),
                        "kind_counts": dict(kinds), "devices": len(circuit.devices),
                        "logic_gates": len(controls.result.gates), "hdl_complete": hdl.complete if hdl else False})
    sources = [Path(__file__), frozen, *(UNIT / c["path"] for c in cases),
               *sorted((UNIT / "src/netlist_decomposition").glob("*.py"))]
    result = {"scope": "Four first-use source scopes in two correlated collections; selected witnesses, not accuracy",
              "summary": {"passed": sum(c["passed"] for row in records for c in row["checks"]),
                          "total": sum(len(row["checks"]) for row in records),
                          "cases_passed": sum(row["passed"] for row in records), "cases_total": len(records)},
              "cases": records, "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, default=str) + "\n")
    print(result["summary"])
    for row in records:
        print(row["id"], "devices", row["devices"], "logic", row["logic_gates"],
              "cores", len(row["transfer"]["cores"]), "checks", sum(c["passed"] for c in row["checks"]), len(row["checks"]))
        for check in row["checks"]:
            if not check["passed"]: print("FAIL", check["name"])
    return int(result["summary"]["passed"] != result["summary"]["total"])


if __name__ == "__main__":
    raise SystemExit(main())
