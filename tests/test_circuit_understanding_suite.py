"""Owner-run regression coverage for incomplete consumer benchmarks."""
import argparse
import importlib.util
import json
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "circuit_understanding_suite", Path(__file__).resolve().parents[1] / "scripts/circuit_understanding_suite.py")
suite_cli = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(suite_cli)


def fixture(root):
    ids = [f"dut__canonical_core__r{n}" for n in range(1, 4)]
    suite_cli.dump(root / "matrix-freeze.json", {"files": {}})
    suite_cli.dump(root / "subjects.json", {"evals": [{"id": identity, "prompt": "synthetic circuit"} for identity in ids]})
    suite_cli.dump(root / "source-freeze.json", {"acceptance": {"minimum_fraction_per_dimension": 1}})
    suite_cli.dump(root / "gold/dut.json", {"mechanisms": [
        {"id": "operation", "dimension": "operation", "mandatory": True},
        {"id": "use", "dimension": "use", "mandatory": True}]})
    return ids


def judgment(identity):
    return {"trial_id": identity, "mechanism_scores": [
        {"id": "operation", "score": 2}, {"id": "use", "score": 2}],
        "major_false_claims": [], "expectation_issues": []}


def test_partial_judge_preparation_keeps_missing_subject_in_coverage(tmp_path, monkeypatch):
    ids = fixture(tmp_path)
    suite_cli.dump(tmp_path / "answers" / (ids[0] + ".json"), {"explanation": "synthetic"})
    monkeypatch.setattr(suite_cli, "answer_audit", lambda *args: {})
    suite_cli.make_judges(argparse.Namespace(suite=tmp_path, answers=tmp_path / "answers", allow_incomplete=True))
    coverage = suite_cli.read(tmp_path / "judge-coverage.json")
    assert coverage["planned_subjects"] == 3 and coverage["available_answers"] == 1
    assert coverage["missing_answers"] == ids[1:]
    assert list(suite_cli.read(tmp_path / "answer-freeze.json")) == [ids[0]]
    assert len(suite_cli.read(tmp_path / "judges.json")["evals"]) == 1


def test_partial_scoring_separates_invalid_judge_and_absent_subject_without_inventing_scores(tmp_path):
    ids = fixture(tmp_path)
    suite_cli.dump(tmp_path / "judge-mapping.json", {"T0001": ids[0], "T0002": ids[1]})
    suite_cli.dump(tmp_path / "judgments/judge__T0001.json", judgment("T0001"))
    invalid = judgment("T0002")
    invalid["mechanism_scores"] = []
    suite_cli.dump(tmp_path / "judgments/judge__T0002.json", invalid)
    suite_cli.score(argparse.Namespace(suite=tmp_path, judgments=tmp_path / "judgments", allow_incomplete=True))
    result = suite_cli.read(tmp_path / "results.json")
    assert list(result["trials"]) == [ids[0]] and result["strict_passes"] == 1
    assert result["groups"][0]["planned_trials"] == 3 and result["groups"][0]["trials"] == 1
    assert result["coverage"]["missing_answers"] == [ids[2]]
    assert result["coverage"]["missing_judgments"] == [ids[1]]
    assert ids[1] in result["coverage"]["invalid_judgments"]


def test_default_still_refuses_incomplete_judgments(tmp_path):
    ids = fixture(tmp_path)
    suite_cli.dump(tmp_path / "judge-mapping.json", {"T0001": ids[0], "T0002": ids[1]})
    suite_cli.dump(tmp_path / "judgments/judge__T0001.json", judgment("T0001"))
    with pytest.raises(ValueError, match="incomplete judgment"):
        suite_cli.score(argparse.Namespace(suite=tmp_path, judgments=tmp_path / "judgments", allow_incomplete=False))
