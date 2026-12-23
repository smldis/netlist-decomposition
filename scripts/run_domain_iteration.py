"""Reproduce the bounded domain iteration evidence with standalone scripts.

Uses this interpreter (run with ASS .venv/bin/python), no pytest, reserved OTA
verifier or analog simulation. First-use records are never overwritten.
"""
from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import time

UNIT = Path(__file__).resolve().parents[1]
GROUPS = (
    "analysis", "control_context", "control_driver", "current_path", "current_transfer",
    "explanation", "feedback_switching", "logic", "measurement_candidate",
    "mirror_connectivity", "passive_relation", "power_domain", "recognition",
    "regulator_relation", "resistive_relation", "signal_path", "stage_composition",
    "canonical_power", "supply_evidence", "level_transfer", "output_composition",
    "domain_soundness", "domain_usability",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--iverilog", type=Path, required=True)
    parser.add_argument("--vvp", type=Path, required=True)
    parser.add_argument("--review-only", action="store_true", help="Reuse completed experiment records and rerun their review only")
    args = parser.parse_args()
    run = args.output.absolute()
    run.mkdir(parents=True, exist_ok=True)
    baseline = UNIT / "evaluation/runs/2026-10-05-iterations/after.json"
    compiler = ["--iverilog", str(args.iverilog.absolute()), "--vvp", str(args.vvp.absolute())]
    records = []
    def execute(name, arguments, copy=None):
        start = time.monotonic()
        result = subprocess.run([sys.executable, *map(str, arguments)], cwd=UNIT, capture_output=True, text=True)
        if result.returncode == 0 and copy:
            shutil.copyfile(*copy)
        row = {"task": name, "arguments": list(map(str, arguments)), "returncode": result.returncode,
               "seconds": round(time.monotonic() - start, 2), "stdout": result.stdout, "stderr": result.stderr}
        print(name, "PASS" if result.returncode == 0 else "FAIL", row["seconds"], flush=True)
        if result.returncode: print(result.stdout[-2000:], result.stderr[-2000:], flush=True)
        return row
    jobs = []
    for group in GROUPS:
        label = {"domain_soundness": "soundness", "domain_usability": "usability"}.get(group, group.replace("_", "-"))
        target = run / (label + "-controls.json")
        folder = run / group.replace("_", "-")
        directory_output = group in {"control_driver", "level_transfer"}
        arguments = ["scripts/" + group + "_controls.py", "--output", folder if directory_output else target]
        if group == "logic": arguments += compiler
        jobs.append((group, arguments, (folder / "evidence.json", target) if directory_output else None))
    jobs.extend([
        ("corpus", ["scripts/recognition_corpus.py", "--include-reserve", "--output", run / "after.json"], None),
        ("library", ["scripts/verify_logic_library.py", "--output", run / "logic-library", *compiler], None),
        ("previous_tasks", ["scripts/verify_iteration_tasks.py", "--output", run / "tasks.json"], None),
        ("heldout", ["scripts/verify_domain_heldout.py", "--output", run / "heldout.json"], None),
        ("bcd", ["scripts/explore_bcd.py", "--output", run / "bcd-exploration.json"], None),
    ])
    if not args.review_only:
        with ThreadPoolExecutor(max_workers=3) as executor:
            futures = [executor.submit(execute, *job) for job in jobs]
            for future in as_completed(futures): records.append(future.result())
    else:
        for _, arguments, copy in jobs:
            target = Path(arguments[arguments.index("--output") + 1])
            if copy: target = copy[1]
            elif target.name == "logic-library": target /= "evidence.json"
            if not target.is_file(): parser.error("Missing experiment record: " + str(target))
    if all(row["returncode"] == 0 for row in records):
        records.append(execute("annotations", ["scripts/review_recognition_evidence.py", "--before", baseline,
                               "--after", run / "after.json", "--output", run / "review.json",
                               "--annotations", "evaluation/parallel-reviewed-cases.json"]))
    if all(row["returncode"] == 0 for row in records):
        records.append(execute("combined", ["scripts/review_parallel_evidence.py", "--before", baseline,
            "--run", run, "--output", run / "combined.json", "--date", "2026-10-05",
            "--canonical-change-evidence", run / "canonical-power-controls.json"]))
    (run / ("execution-review.json" if args.review_only else "execution.json")).write_text(json.dumps(records, indent=2) + "\n")
    if all(row["returncode"] == 0 for row in records):
        prospective = UNIT / "evaluation/runs/2026-10-05-domain-iteration/prospective.json"
        tasks = json.loads(prospective.read_text())["tasks"]
        references = {
            "D01": ("supply-evidence-controls.json", "level-transfer-controls.json"),
            "D02": ("supply-evidence-controls.json", "tasks.json"),
            "D03": ("level-transfer-controls.json",), "D04": ("level-transfer-controls.json", "soundness-controls.json"),
            "D05": ("output-composition-controls.json", "usability-controls.json"),
            "D06": ("output-composition-controls.json", "usability-controls.json"),
            "D07": ("combined.json", "tasks.json"), "D08": ("heldout.json",),
        }
        rows = []
        for task in tasks:
            bound = {}
            for name in references[task["id"]]:
                path = run / name
                data = json.loads(path.read_text())
                summary = data.get("summary", data)
                if name == "combined.json": summary = data
                if summary["passed"] != summary["total"]:
                    raise ValueError("Incomplete task evidence: " + name)
                bound[name] = hashlib.sha256(path.read_bytes()).hexdigest()
            rows.append({**task, "outcome": "supported_with_recorded_limits", "evidence_sha256": bound})
        acceptance = {"scope": "Reviewed iteration-task acceptance; inherits exact scope and limits of linked checks, not universal accuracy",
                      "prospective_sha256": hashlib.sha256(prospective.read_bytes()).hexdigest(), "tasks": rows}
        (run / "acceptance.json").write_text(json.dumps(acceptance, indent=2) + "\n")
    return int(any(row["returncode"] for row in records))


if __name__ == "__main__":
    raise SystemExit(main())
