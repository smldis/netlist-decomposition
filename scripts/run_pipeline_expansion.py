"""Reproduce the ten-concept expansion against the immediate body/well baseline.

Standalone checks only: no pytest, OTA verifier or analog simulation. Native
reviewer controls run with the same frozen source set as the development corpus.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

from run_domain_iteration import GROUPS, UNIT

ADDITIONS = ("body_interface", "body_logic", "body_soundness", "technology", "bipolar",
    "bias_network", "compound_bias", "cascoded_output", "stage_graph", "domain_qualification",
    "digital_front", "mode", "sequential", "pipeline_soundness", "pipeline_usability", "gf180_interface", "domain_transfer")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--iverilog", type=Path, required=True)
    parser.add_argument("--vvp", type=Path, required=True)
    parser.add_argument("--review-only", action="store_true")
    args = parser.parse_args()
    run = args.output.absolute()
    run.mkdir(parents=True, exist_ok=True)
    baseline = UNIT / "evaluation/runs/2026-10-05-body-wells/after.json"
    compiler = ["--iverilog", str(args.iverilog.absolute()), "--vvp", str(args.vvp.absolute())]
    jobs, records = [], []
    for group in (*GROUPS, *ADDITIONS):
        target = run / (group.replace("_", "-") + "-controls.json")
        folder = run / ("usability" if group == "pipeline_usability" else group.replace("_", "-"))
        reports = {"control_driver": "evidence.json", "level_transfer": "evidence.json",
            "body_logic": "body-logic-controls.json",
            "bias_network": "bias-network-controls.json", "compound_bias": "compound-bias-controls.json",
            "cascoded_output": "cascoded-output-controls.json", "digital_front": "evidence.json",
            "mode": "evidence.json", "sequential": "evidence.json", "pipeline_usability": "controls.json",
            "domain_transfer": "evidence.json"}
        directory_output = group in reports
        command = ["scripts/" + group + "_controls.py", "--output", folder if directory_output else target]
        if group in {"logic", "sequential", "domain_transfer"}:
            command += compiler
        if group == "pipeline_usability":
            folder.mkdir(parents=True, exist_ok=True)
            questions = UNIT / "evaluation/runs/2026-10-05-pipeline-expansion/usability/questions.json"
            if not (folder / "questions.json").exists():
                shutil.copyfile(questions, folder / "questions.json")
        jobs.append((group, command, (folder / reports[group], target) if directory_output else None))
    jobs.extend((
        ("corpus", ["scripts/recognition_corpus.py", "--include-reserve", "--output", run / "after.json"], None),
        ("library", ["scripts/verify_logic_library.py", "--output", run / "logic-library", *compiler], None),
        ("previous_tasks", ["scripts/verify_iteration_tasks.py", "--output", run / "tasks.json"], None),
        ("source_regression", ["scripts/verify_domain_heldout.py", "--output", run / "heldout.json"], None),
        ("bcd_sources", ["scripts/explore_bcd.py", "--output", run / "bcd-exploration.json"], None),
    ))

    def execute(name, command, copy=None):
        start = time.monotonic()
        result = subprocess.run([sys.executable, *map(str, command)], cwd=UNIT, capture_output=True, text=True)
        if result.returncode == 0 and copy:
            shutil.copyfile(*copy)
        row = {"task": name, "arguments": list(map(str, command)), "returncode": result.returncode,
            "seconds": round(time.monotonic() - start, 2), "stdout": result.stdout, "stderr": result.stderr}
        print(name, "PASS" if result.returncode == 0 else "FAIL", row["seconds"], flush=True)
        if result.returncode:
            print(result.stdout[-2000:], result.stderr[-2000:], flush=True)
        return row

    if not args.review_only:
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = [pool.submit(execute, *job) for job in jobs]
            for future in as_completed(futures):
                records.append(future.result())
    if all(row["returncode"] == 0 for row in records):
        records.append(execute("annotations", ["scripts/review_recognition_evidence.py", "--before", baseline,
            "--after", run / "after.json", "--output", run / "review.json",
            "--annotations", "evaluation/parallel-reviewed-cases.json"]))
    if all(row["returncode"] == 0 for row in records):
        records.append(execute("preservation", ["scripts/review_parallel_evidence.py", "--before", baseline,
            "--run", run, "--output", run / "preservation.json", "--date", "2026-10-05"]))
    execution = run / ("execution-review.json" if args.review_only else "execution.json")
    execution.write_text(json.dumps(records, indent=2) + "\n")
    if all(row["returncode"] == 0 for row in records):
        review = json.loads((run / "preservation.json").read_text())
        required = {group.replace("_", "-") + "-controls" for group in (*GROUPS, *ADDITIONS)}
        if set(review["controls"]) != required:
            raise ValueError("Combined controls differ from the exact registered groups")
        old, new = json.loads(baseline.read_text()), json.loads((run / "after.json").read_text())
        source_tasks = json.loads((run / "heldout.json").read_text())["summary"]
        tasks = json.loads((run / "tasks.json").read_text())["summary"]
        if (source_tasks["passed"] != source_tasks["total"] or tasks["passed"] != tasks["total"]
                or tasks["checks_passed"] != tasks["checks_total"]):
            raise ValueError("Incomplete prior source/task regression")
        paths = (baseline, run / "prospective.json", run / "preservation.json", run / "tasks.json",
                 run / "heldout.json", run / "execution.json", execution, Path(__file__))
        summary = {"date": "2026-10-05", "status": "verified_bounded_development_evidence",
            "scope": "All ten authorized concepts have bounded runnable slices; no universal accuracy, electrical or timing equivalence claim",
            "cases": review["summary"], "controls_groups": len(required),
            "controls_passed": review["controls_passed"], "controls_total": review["controls_total"],
            "consistency_passed": review["passed"], "consistency_total": review["total"],
            "tags_before": sum(len(c["tags"]) for c in old["cases"]),
            "tags_after": sum(len(c["tags"]) for c in new["cases"]),
            "measurements": review["measurement_totals"],
            "annotations": {key: review["annotations"][key] for key in ("checks_passed", "checks_total")},
            "combinational_library": {key: review["real_library"][key] for key in ("passed", "total")},
            "prior_tasks": tasks, "spent_source_regression": source_tasks,
            "canonical_changed": review["canonical_change"] is not None,
            "source_sha256": review["source_sha256"],
            "input_sha256": {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}}
        (run / "qualification.json").write_text(json.dumps(summary, indent=2) + "\n")
    return int(any(row["returncode"] for row in records))


if __name__ == "__main__":
    raise SystemExit(main())
