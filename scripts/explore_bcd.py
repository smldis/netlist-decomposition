"""Inspect pinned high-voltage level-shifter witnesses without simulating them."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

from recognition_corpus import UNIT, prepare, renamed_match
from netlist_decomposition import decompose
from netlist_decomposition.logic import recognize_logic, export_combinational_verilog, LogicExportError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    manifest = UNIT / "evaluation/fixtures/bcd/sources.json"
    sources = json.loads(manifest.read_text())
    results = []
    for item in sources["cases"]:
        path = UNIT / item["path"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError("Pinned exploratory source changed: " + str(path))
        case = {"circuit": item["cell"], "spice_format": "eldo"}
        circuit, evidence = prepare(path, case)
        rails = {k: item[k] for k in ("vdd_nets", "vss_nets")}
        tags = decompose(circuit, **rails)
        logic = recognize_logic(circuit, **rails)
        try:
            hdl, export_error = export_combinational_verilog(logic).to_dict(), None
        except LogicExportError as error:
            hdl, export_error = None, str(error)
        results.append({"cell": item["cell"], "source": item, "canonical": asdict(circuit),
                        "preparation": evidence, "tag_counts": dict(Counter(t.kind for t in tags)),
                        "tags": [{**asdict(t), "members": sorted(t.members)} for t in tags],
                        "rename_invariant": renamed_match(circuit, tags, rails),
                        "logic": logic.to_dict(), "hdl": hdl, "export_error": export_error,
                        "expected_abstention": hdl is None or not hdl["complete"]})
    result = {"date": "2026-10-05",
              "scope": "Completed structural exploration of pinned HV CMOS level shifters; not BCD/DMOS qualification or electrical simulation",
              "prospective_manifest_scope": sources["scope"], "cases": results,
              "source_sha256": {str(p.relative_to(UNIT)): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in [Path(__file__), manifest, *sorted((UNIT / "src/netlist_decomposition").glob("*.py"))]},
              "summary": {"cases": len(results), "expected_abstentions": sum(r["expected_abstention"] for r in results),
                          "rename_invariant": sum(r["rename_invariant"] for r in results)}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, default=str) + "\n")
    print(result["summary"])
    for row in results:
        print(row["cell"], len(row["canonical"]["devices"]), "devices;", len(row["logic"]["gates"]),
              "local gates;", len(row["logic"]["remainder"]), "unresolved devices")
    return int(any(not r["expected_abstention"] or not r["rename_invariant"] for r in results))


if __name__ == "__main__":
    raise SystemExit(main())
