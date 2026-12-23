"""Check selected source annotations and summarize two saved corpus runs.

Does not execute the recognizer or simulate. These checks are development
evidence, not independent electrical/functional qualification.
"""
import argparse
from collections import Counter
from dataclasses import replace
import hashlib
import json
from pathlib import Path

from recognition_corpus import reference_comparison, signature
from netlist_decomposition import BlockTag
from spice_canonical.canonical_netlist import Circuit, Connection, Device

UNIT = Path(__file__).resolve().parents[1]


def tag_objects(row):
    return tuple(BlockTag(**{**t, "members": frozenset(t["members"]),
                            "roles": tuple((k, tuple(v)) for k, v in t["roles"]),
                            "nets": tuple(map(tuple, t["nets"])),
                            "properties": tuple(map(tuple, t["properties"]))}) for t in row["tags"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--controls-before", type=Path)
    parser.add_argument("--controls-after", type=Path)
    parser.add_argument("--current-path-controls", type=Path)
    parser.add_argument("--annotations", type=Path, default=UNIT / "evaluation/reviewed-cases.json")
    parser.add_argument("--extra-controls", type=Path, action="append", default=[])
    parser.add_argument("--example", action="append", help="Case ID to retain with interpretation/measurement records")
    args = parser.parse_args()
    if bool(args.controls_before) != bool(args.controls_after):
        parser.error("supply both control runs or neither")
    before, after = (json.loads(p.read_text()) for p in (args.before, args.after))
    annotations_path = args.annotations
    annotations = json.loads(annotations_path.read_text())
    rows = {r["id"]: r for r in after["cases"]}
    checks = []
    for note in annotations["cases"]:
        row = rows[note["id"]]
        tags = {(t["kind"], frozenset(t["members"])) for t in row.get("tags", [])}
        findings = []
        for key in ("present", "absent"):
            for kind, members in note.get(key, []):
                exists = (kind, frozenset(members)) in tags
                findings.append({"check": [key, kind, members], "passed": exists == (key == "present")})
        for kind, count in note.get("counts", {}).items():
            findings.append({"check": ["count", kind, count], "passed": row["tag_counts"].get(kind, 0) == count})
        for expected in note.get("interpretations", []):
            matches = [t for t in row["tags"] if t["kind"] == expected["kind"]
                       and set(t["members"]) == set(expected["members"])]
            findings.append({"check": ["interpretation", expected], "passed": any(
                all(dict(t["roles"]).get(k) == v for k, v in expected.get("roles", {}).items())
                and all(dict(t["nets"]).get(k) == v for k, v in expected.get("nets", {}).items())
                and all(dict(t["properties"]).get(k) == v for k, v in expected.get("properties", {}).items())
                for t in matches)})
        devices = {d["name"]: d for d in row.get("connectivity", [])}
        for name, pins in note.get("pins", {}).items():
            findings.append({"check": ["pins", name, pins], "passed": all(
                devices.get(name, {}).get("pins", {}).get(pin) == net for pin, net in pins.items())})
        for name in note.get("opaque", []):
            findings.append({"check": ["opaque", name], "passed": any(
                b["device"] == name and b["status"] == "opaque" for b in row["boundaries"])})
        if note.get("reference_mapping"):
            ref = row["reference_comparison"]
            findings.append({"check": "ACST member/polarity mapping and paired input/output terminals",
                             "passed": not ref["mapping_unresolved"] and not ref["polarity_disagreements"]
                             and all(c["matched"] for c in ref["differential_pair_roles"])})
        checks.append({"id": note["id"], "basis": note["basis"], "checks": findings})
    old = {r["id"]: r for r in before["cases"]}
    if not old.keys() <= rows.keys():
        raise ValueError("the after run omits baseline cases")
    deltas, changed = Counter(), []
    for name, row in rows.items():
        if name not in old:
            continue
        counts = {k: row["tag_counts"].get(k, 0) - old[name]["tag_counts"].get(k, 0)
                  for k in set(row["tag_counts"]) | set(old[name]["tag_counts"])}
        counts = {k: v for k, v in counts.items() if v}
        deltas.update(counts)
        if counts:
            changed.append({"id": name, "tag_count_delta": counts})
    observed = [check for case in checks for check in case["checks"]]
    combined_mirrors = Counter()
    combined_by_case = {}
    for row in rows.values():
        if "reference_comparison" not in row:
            continue
        circuit = Circuit(row["id"], (), tuple(Device(d["name"], d["type"], tuple(
            Connection(pin, net) for pin, net in d["pins"].items())) for d in row["connectivity"]))
        tags = tag_objects(row)
        projection = tuple(replace(t, kind="current_mirror_block") if t.kind == "current_mirror_block_candidate" else t for t in tags)
        compared = reference_comparison(Path(row["reference"]), circuit, projection)
        if compared["sha256"] != row["reference_comparison"]["sha256"]:
            raise ValueError("reference XML changed since the corpus run")
        counts = compared["classes"]["current_mirror_block"]
        combined_mirrors.update({k: counts[k] for k in ("reference", "observed", "matched")})
        combined_by_case[row["id"]] = counts
    old_kinds = {t["kind"] for row in old.values() for t in row["tags"]}
    preserved = {name: signature(tag_objects(row)) == {
        key for key in signature(tag_objects(rows[name])) if key[0] in old_kinds
    } for name, row in old.items()}
    def measurement_interfaces(row):
        fields = ("measurement", "basis", "evidence", "members", "bindings")
        return [{key: option[key] for key in fields}
                for option in row.get("measurement_candidates", [])]
    result = {
        "scope": annotations["scope"],
        "input_sha256": {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in (args.before, args.after, annotations_path, Path(__file__))},
        "before_summary": before["summary"], "after_summary": after["summary"],
        "before_rename_signature": before.get("rename_signature", "selected structural properties only"),
        "after_rename_signature": after["rename_signature"],
        "before_source_sha256": before["source_sha256"], "after_source_sha256": after["source_sha256"],
        "checked_cases": len({case["id"] for case in checks}), "annotation_groups": len(checks),
        "checks_passed": sum(c["passed"] for c in observed),
        "checks_total": len(observed), "tag_count_delta": dict(deltas), "changed_cases": changed,
        "compared_baseline_cases": len(old),
        "baseline_kind_projection_unchanged": all(preserved.values()),
        "baseline_kind_projection_changed_cases": [name for name, same in preserved.items() if not same],
        "baseline_kind_projection_basis": "All previously emitted kinds, compared structurally including referenced tags; added kinds omitted. Not raw ID or occurrence-order equality.",
        "measurement_interfaces_unchanged": all(measurement_interfaces(row) == measurement_interfaces(rows[name])
                                                 for name, row in old.items()),
        "measurement_interface_basis": "Names, originating kinds/evidence, owned members and net bindings; additional conditions/context excluded.",
        "added_cases": sorted(rows.keys() - old.keys()),
        "mirror_connectivity_agreement": {"basis": "Maximal union of stronger mirrors and connectivity-only candidates; not accuracy",
                                          "totals": dict(combined_mirrors), "cases": combined_by_case},
        "reference_comparison_unchanged": all(
            rows[name].get("reference_comparison") == row.get("reference_comparison") for name, row in old.items()),
        "circuit_inputs_unchanged": all(
            rows[name]["input_sha256"] == row["input_sha256"] for name, row in old.items()),
        "canonical_sources_unchanged": before["canonical_sha256"] == after["canonical_sha256"],
        "all_expansions_complete": all(not row["truncated"] for row in rows.values()),
        "stage_count_by_packaging": {
            group: dict(sorted(Counter(r["tag_counts"].get("amplification_stage", 0)
                         for r in rows.values() if r.get("packaging_group") == group).items()))
            for group in ("one_stage", "two_stage", "three_stage", "symmetrical")},
        "annotation_checks": checks,
        "case_inventory": [{k: r[k] for k in ("id", "family", "path", "status", "devices", "tag_counts", "rename_invariant", "boundaries", "input_sha256", "reference_comparison") if k in r}
                           for r in after["cases"]],
        "composition_examples": [{"id": r["id"], "tags": r["tags"],
                                  "measurement_candidates": r.get("measurement_candidates", [])}
                                 for r in after["cases"] if r["id"] in
                                 set(args.example or ["ldo/sky130_ldo_rl", "additional/infineon-vcomp-amplifier", "align/high_speed_comparator"])],
    }
    if args.controls_before:
        result["controls"] = {key: json.loads(path.read_text()) for key, path in
                              (("before", args.controls_before), ("after", args.controls_after))}
        result["input_sha256"].update({str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                                       for p in (args.controls_before, args.controls_after)})
    if args.current_path_controls:
        path = args.current_path_controls
        result["current_path_controls"] = json.loads(path.read_text())
        result["input_sha256"][str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    result["extra_controls"] = {}
    for path in args.extra_controls:
        result["extra_controls"][path.stem] = json.loads(path.read_text())
        result["input_sha256"][str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(f"{result['checks_passed']}/{len(observed)} annotation checks in {result['checked_cases']} selected cases")
    print(f"Reference comparisons unchanged: {result['reference_comparison_unchanged']}")
    return int(not all(c["passed"] for c in observed))


if __name__ == "__main__":
    raise SystemExit(main())
