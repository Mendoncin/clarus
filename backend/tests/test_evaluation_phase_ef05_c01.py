"""C01 cleanup faults: real temporary contexts and controller boundary controls.

Synthetic API controls do not assert an actual isolated-scorer reproduction.
The decisive regression uses E-F04's real reader to reject both input files.
"""

import copy
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from apps.documents.evaluation import evaluator_uniformity as controller
from apps.documents.evaluation import reevaluation as r
from apps.documents.evaluation.digests import canonical_bytes, sha256

from .ef02_support import ROOT
from .test_evaluation_phase_ef05 import COMMIT, evidence
from .test_evaluation_phase_ef05_mutations import kill, mutant


def cleanup_fault(monkeypatch, fail, exception=OSError):
    original = controller.tempfile.TemporaryDirectory
    cleaned = []

    class SnapshotDirectory(original):
        def cleanup(self):
            # Exercise the actual context cleanup, then inject its failure
            # signal. No synthetic snapshots are left behind by the test.
            super().cleanup()
            cleaned.append(Path(self.name))
            if fail:
                raise exception("C01 SECRET cleanup path")

    monkeypatch.setattr(controller.tempfile, "TemporaryDirectory", SnapshotDirectory)
    return cleaned


def assert_cleanup(cleaned):
    assert len(cleaned) == 1, "temporary context cleanup was not exercised"
    assert not cleaned[0].exists(), "test snapshot directory was left behind"


def real_reader_probe(module, tmp_path, monkeypatch, *, fail, exception=OSError):
    paths = [tmp_path / "baseline.json", tmp_path / "candidate.json"]
    for path in paths:
        path.write_bytes(b"{}")
    with monkeypatch.context() as patch:
        cleaned = cleanup_fault(patch, fail, exception)
        api = Mock(side_effect=AssertionError("ineligible input must not reach API"))
        patch.setattr(r, "reevaluate", api)
        result = module.verify_uniformity(
            paths[:1], paths[1:], artifacts={}, git_root=ROOT
        )
        api.assert_not_called()
        assert_cleanup(cleaned)
    assert [p.read_bytes() for p in paths] == [b"{}", b"{}"]
    return result


@pytest.mark.parametrize("exception", [OSError, ValueError, TypeError])
def test_all_ineligible_cleanup_failure_is_operational(
    tmp_path, monkeypatch, exception
):
    result = real_reader_probe(
        controller, tmp_path, monkeypatch, fail=True, exception=exception
    )
    assert result["status"] == "not_established", (
        "cleanup operational failure misclassified"
    )
    assert "snapshot_failed" in result["reasons"], "cleanup reason lost"
    assert result["methodological_comparability"] == "not_assessed"
    assert all(s["verification"] == "failed" for s in result["sources"])
    assert "SECRET" not in json.dumps(result)


def test_all_ineligible_successful_cleanup_remains_not_applicable(
    tmp_path, monkeypatch
):
    result = real_reader_probe(controller, tmp_path, monkeypatch, fail=False)
    assert result["status"] == "not_applicable"
    assert result["reasons"] == ["invalid_structure", "run_ineligible"]
    assert result["methodological_comparability"] == "not_assessed"


@pytest.mark.parametrize(
    "modes,expected,reason",
    [
        (("api_ineligible", "api_ineligible"), "not_applicable", "unknown_producer"),
        (("api_ineligible", "eligible"), "not_applicable", "unknown_producer"),
        (("api_ineligible", "operational"), "not_established", "scorer_failed"),
        (("operational", "operational"), "not_established", "scorer_failed"),
        (("eligible", "eligible"), "uniform_reproduction_established", None),
    ],
)
@pytest.mark.parametrize("fail_cleanup", [False, True])
def test_cleanup_precedence_combinations(
    tmp_path, monkeypatch, modes, expected, reason, fail_cleanup
):
    baseline, candidate, _, _ = evidence()
    reports = baseline + candidate
    paths, by_id = [], {}
    for i, (report, mode) in enumerate(zip(reports, modes, strict=True)):
        # Explicit fake E-F04 boundary. The controller still reads/writes real
        # bytes, hashes them, invokes the API and uses the unchanged predicate.
        run = {
            "run_id": report["source"]["run_id"],
            "code": {"commit": COMMIT, "dirty": False},
            "status": "complete",
            "completeness": "complete",
            "cases": [
                {"case_id": c["case_id"], "case_digest": c["case_digest"]}
                for c in report["cases"]
            ],
        }
        path = tmp_path / f"{i}.json"
        path.write_bytes(canonical_bytes(run))
        report["source"]["sha256"] = sha256(path.read_bytes())
        by_id[run["run_id"]] = report, mode
        paths.append(path)

    def read(path):
        data = Path(path).read_bytes()
        return json.loads(data), sha256(data)

    def evaluate(path, **kwargs):
        run, _ = read(path)
        report, mode = by_id[run["run_id"]]
        if mode != "eligible":
            raise r.ReevaluationError(
                "unknown_producer" if mode == "api_ineligible" else "scorer_failed"
            )
        return copy.deepcopy(report), None

    cleaned = cleanup_fault(monkeypatch, fail_cleanup)
    monkeypatch.setattr(r, "read_run", read)
    api = Mock(side_effect=evaluate)
    monkeypatch.setattr(r, "reevaluate", api)
    result = controller.verify_uniformity(
        paths[:1], paths[1:], artifacts={}, git_root=ROOT
    )
    assert api.call_count == 2
    assert_cleanup(cleaned)
    assert result["status"] == ("not_established" if fail_cleanup else expected)
    assert result["methodological_comparability"] == "not_assessed"
    if fail_cleanup:
        assert "snapshot_failed" in result["reasons"]
    elif reason:
        assert reason in result["reasons"]
        if "api_ineligible" in modes:
            assert "unknown_producer" in result["reasons"]
            assert "run_ineligible" in result["reasons"]
        assert "snapshot_failed" not in result["reasons"]
    else:
        assert result["reasons"] == []


def test_restoring_original_cleanup_defect_is_detected(tmp_path, monkeypatch):
    changed = mutant(
        controller,
        'replace(b, error="snapshot_failed", ineligible=False)',
        'replace(b, error="snapshot_failed")',
    )

    def probe(module):
        result = real_reader_probe(module, tmp_path, monkeypatch, fail=True)
        assert result["status"] == "not_established", (
            "cleanup operational failure misclassified"
        )
        assert "snapshot_failed" in result["reasons"], "cleanup reason lost"

    kill(probe, controller, changed, "cleanup operational failure misclassified")
