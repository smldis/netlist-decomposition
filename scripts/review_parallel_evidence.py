"""Summarize the saved parallel milestone with semantic preservation checks.

Consumes saved experiments; it neither recognizes circuits nor runs simulation.
Tag references are resolved structurally so additive stage numbering cannot
disguise a missing or changed measurement witness.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from recognition_corpus import UNIT, signature
from review_recognition_evidence import tag_objects


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def measurement_keys(row):
    tags = {tag["id"]: tag for tag in row["tags"]}

    def tag_key(tag):
        return {key: ([[name, tag_key(tags[value]) if name.endswith("_tag") else value]
                       for name, value in values] if key == "properties" else values)
                for key, values in tag.items() if key != "id"}

    def option_key(option):
        return {key: ([tag_key(tags[value]) for value in values] if key == "evidence"
                      else [tag_key(tag) for tag in values] if key == "context" else values)
                for key, values in option.items()}

    return Counter(json.dumps(option_key(option), sort_keys=True)
                   for option in row.get("measurement_candidates", ()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--date", default="2026-10-04", help="Date of the evaluated milestone")
    parser.add_argument("--canonical-change-evidence", type=Path,
                        help="Explicit reviewed extraction correction with bound baseline and preservation checks")
    args = parser.parse_args()
    paths = {"before": args.before, "after": args.run / "after.json",
             "annotations": args.run / "review.json", "library": args.run / "logic-library/evidence.json"}
    records = {key: json.loads(path.read_text()) for key, path in paths.items()}
    before, after = records["before"], records["after"]
    new_rows = {row["id"]: row for row in after["cases"]}
    checks, preservation = [], []

    def check(name, passed):
        checks.append({"name": name, "passed": bool(passed)})

    check("all_cases_analyzed", after["summary"]["analyzed"] == after["summary"]["total"])
    check("all_cases_rename_invariant", after["summary"]["rename_invariant"] == after["summary"]["total"])
    check("all_expansions_complete", all(not row["truncated"] for row in after["cases"]))
    check("all_baseline_cases_retained", {row["id"] for row in before["cases"]} <= new_rows.keys())
    canonical_change = None
    if args.canonical_change_evidence is None:
        check("canonical_sources_unchanged", before["canonical_sha256"] == after["canonical_sha256"])
    else:
        path = args.canonical_change_evidence
        evidence = json.loads(path.read_text())
        paths["canonical_change"] = path
        changed = {name for name in set(before["canonical_sha256"]) | set(after["canonical_sha256"])
                   if before["canonical_sha256"].get(name) != after["canonical_sha256"].get(name)}
        source_map = evidence["source_sha256"]
        bound = all(source_map.get("../spice-canonical/src/spice_canonical/" + name) == after["canonical_sha256"].get(name)
                    and digest(UNIT.parent / "spice-canonical/src/spice_canonical" / name) == after["canonical_sha256"].get(name)
                    for name in changed)
        proved = {row["name"] for row in evidence["checks"] if row["passed"]}
        check("canonical_correction_bound_and_baseline_preserved",
              evidence["passed"] == evidence["total"] == len(evidence["checks"])
              and evidence["passed"] == sum(bool(row["passed"]) for row in evidence["checks"])
              and evidence["baseline_sha256"] == digest(args.before) and bound
              and all(row["id"] + ":preserved" in proved for row in before["cases"]))
        canonical_change = {"changed_files": sorted(changed), "scope": evidence["scope"],
                            "evidence": str(path), "evidence_sha256": digest(path)}
    for old in before["cases"]:
        new = new_rows[old["id"]]
        old_tags, new_tags = signature(tag_objects(old)), signature(tag_objects(new))
        old_options, new_options = measurement_keys(old), measurement_keys(new)
        row = {"id": old["id"], "removed_tags": len(old_tags - new_tags),
               "added_tags": dict(Counter(tag[0] for tag in new_tags - old_tags)),
               "removed_measurements": sum((old_options - new_options).values()),
               "added_measurements": sum((new_options - old_options).values())}
        preservation.append(row)
        check(old["id"] + ":preserved", not row["removed_tags"] and not row["removed_measurements"])
        check(old["id"] + ":same_input", old["input_sha256"] == new["input_sha256"])
        check(old["id"] + ":same_reference", old.get("reference_comparison") == new.get("reference_comparison"))
    controls = {}
    for path in sorted(args.run.glob("*-controls.json")):
        paths[path.stem] = path
        data = json.loads(path.read_text())
        summary = data.get("summary", data)
        passed, total = summary["passed"], summary.get("total", summary.get("checks"))
        controls[path.stem] = {"passed": passed, "total": total}
        check(path.stem, passed == total)
    annotations, library = records["annotations"], records["library"]
    check("structural_annotations", annotations["checks_passed"] == annotations["checks_total"])
    check("real_library_hdl", library["passed"] == library["total"])
    # Every reported source digest is checked against the current checkout.
    # This rejects mixed runtime records after an integration correction.
    source_records = {"corpus": after["source_sha256"], "library": library["runtime_source_sha256"]}
    source_records.update({name: json.loads(paths[name].read_text())["source_sha256"] for name in controls})
    for name, sources in source_records.items():
        root = UNIT.parent if name == "library" else UNIT
        mismatches = [source for source, expected in sources.items()
                      if digest(root / source) != expected]
        check(name + ":current_sources", not mismatches)
        if mismatches:
            print(name, "stale sources:", ", ".join(mismatches))
    result = {
        "date": args.date, "scope": "Partial development evidence, not universal accuracy or analog/timing equivalence",
        "summary": after["summary"], "source_sha256": after["source_sha256"],
        "input_sha256": {str(path): digest(path) for path in (*paths.values(), Path(__file__))},
        "preservation_basis": "All prior tag semantics and complete measurement records including recursively resolved evidence/context; generated IDs excluded",
        "baseline_preservation": preservation, "controls": controls,
        "canonical_change": canonical_change,
        "controls_passed": sum(row["passed"] for row in controls.values()),
        "controls_total": sum(row["total"] for row in controls.values()),
        "annotations": {key: annotations[key] for key in ("checks_passed", "checks_total", "checked_cases", "annotation_groups", "annotation_checks")},
        "annotated_cases_with_checks": len({row["id"] for row in annotations["annotation_checks"] if row["checks"]}),
        "real_library": library,
        "measurement_totals": {"before": sum(len(row.get("measurement_candidates", ())) for row in before["cases"]),
                               "after": sum(len(row.get("measurement_candidates", ())) for row in after["cases"])},
        "new_cases": [row for row in annotations["case_inventory"] if row["id"] in annotations["added_cases"]],
        "checks": checks, "passed": sum(row["passed"] for row in checks), "total": len(checks),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(f"{result['passed']}/{result['total']} evidence consistency checks; "
          f"{result['controls_passed']}/{result['controls_total']} standalone controls")
    return int(result["passed"] != result["total"])


if __name__ == "__main__":
    raise SystemExit(main())
