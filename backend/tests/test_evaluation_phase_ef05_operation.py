"""Controlled-host E-F05 integration and adversarial source-binding probes."""

# ruff: noqa: F811

import copy
import json
import os
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest
from apps.documents.evaluation import evaluator_uniformity as controller
from apps.documents.evaluation import reevaluation as r
from apps.documents.evaluation.digests import canonical_bytes, sha256

from .ef02_support import ROOT
from .test_evaluation_phase_ef04 import change, ef04_history  # noqa: F401
from .test_evaluation_phase_ef05 import evidence, refused


@pytest.fixture
def sources(ef04_history, tmp_path):  # noqa: F811
    paths = []
    for i, mode in enumerate(("divergent", "insufficient", "adversarial", "retry")):
        path = tmp_path / f"private-{i}.json"
        run = json.loads(ef04_history["paths"][mode].read_bytes())
        run["run_id"] = str(uuid4())
        path.write_bytes(canonical_bytes(run))
        paths.append(path)
    return paths


def execute(paths, history, module=controller, many=False):
    baseline, candidate = (paths[:2], paths[2:]) if many else (paths[:1], paths[1:2])
    return module.verify_uniformity(
        baseline, candidate, artifacts=history["artifacts"], git_root=ROOT
    )


def positive(result):
    assert result["status"] == "uniform_reproduction_established", result["reasons"]
    assert result["methodological_comparability"] == "not_assessed"
    assert result["reasons"] == []
    assert len(result["scorer_fingerprint"]) == 64
    for source in result["sources"]:
        assert (
            source["original_sha256"]
            == source["delivered_sha256"]
            == source["returned_sha256"]
        )
        assert source["run_id"] == source["returned_run_id"]


def template_report(path):
    """Explicit fake only for controller boundary probes, never real positives."""
    run, digest = r.read_run(path)
    report = evidence()[0][0]
    report["source"].update(
        run_id=run["run_id"],
        sha256=digest,
        commit=run["code"]["commit"],
        dirty=run["code"]["dirty"],
        status=run["status"],
        completeness=run["completeness"],
    )
    report["literal"]["commit"] = run["code"]["commit"]
    report["population"]["selected_case_ids"] = run["selection"]["selected_case_ids"]
    for case, row in zip(report["cases"], run["cases"], strict=True):
        case.update(case_id=row["case_id"], case_digest=row["case_digest"])
    return report


def fake_api(monkeypatch, transform=None):
    def call(path, **kwargs):
        report = template_report(path)
        if transform:
            transform(Path(path), report)
        return report, Path("unused-persisted-report.json")

    spy = Mock(side_effect=call)
    monkeypatch.setattr(r, "reevaluate", spy)
    return spy


@pytest.fixture(scope="module")
def real_positive(ef04_history, tmp_path_factory):  # noqa: F811
    """Four distinct runs; actual historical evaluations and actual E-F03 scorer."""
    directory = tmp_path_factory.mktemp("ef05-real")
    paths = []
    for i, mode in enumerate(("divergent", "insufficient", "adversarial", "retry")):
        run = json.loads(ef04_history["paths"][mode].read_bytes())
        run["run_id"] = str(uuid4())
        # Allowed capture configuration, no SUT code change or new producer.
        run["pipeline"]["max_context_chars"] += i
        # Same proven producer implementation under another registered commit.
        if i == 3:
            run["code"]["commit"] = "b77ce5d86525e84bf30841b7a3eb6ace68bdd048"
        path = directory / f"{i}.json"
        path.write_bytes(canonical_bytes(run))
        paths.append(path)
    originals = [p.read_bytes() for p in paths]
    patch = pytest.MonkeyPatch()
    seen, snapshots = [], []
    real = r.reevaluate

    def observe(path, **kwargs):
        snapshots.append(Path(path))
        report, private = real(path, **kwargs)
        seen.append(copy.deepcopy(report))
        assert private.exists()  # inherited side effect, never read for decision
        return report, private

    try:
        patch.setattr(r, "reevaluate", observe)
        result = execute(paths, ef04_history, many=True)
    finally:
        patch.undo()
    assert [p.read_bytes() for p in paths] == originals
    assert len(seen) == 4 and all(not p.exists() for p in snapshots)
    return result, seen


def test_P1_P2_P3_real_isolated_scorer(real_positive):
    result, seen = real_positive
    positive(result)
    assert len(result["sources"]) == 4
    assert sum(len(report["cases"]) for report in seen) == 8
    fingerprints = set()
    for report in seen:
        assert report["operation_status"] == "completed"
        for case in report["cases"]:
            assert case["identity_status"] == "VERIFIED"
            assert case["identity"]["integrity"] == {"status": "VERIFIED", "issues": []}
            assert case["equivalence"] == "equal"
            fingerprints.add(case["identity"]["fingerprint"])
    assert fingerprints == {result["scorer_fingerprint"]}


def test_P4_registered_producer_commit_does_not_define_scorer(real_positive):
    result, seen = real_positive
    positive(result)
    assert len({report["source"]["commit"] for report in seen}) == 2
    assert (
        len(
            {
                case["identity"]["fingerprint"]
                for report in seen
                for case in report["cases"]
            }
        )
        == 1
    )
    # Actual irrelevant scorer-checkout commit is also covered by the unchanged
    # E-F03 test_pid_checkout_and_irrelevant_commit in the regression execution.


def test_A1_persisted_report_ignored(sources, ef04_history, tmp_path, monkeypatch):  # noqa: F811
    legacy = tmp_path / "reevaluation.json"
    legacy.write_bytes(canonical_bytes(template_report(sources[0])))
    # A superficially positive persisted report contradicts current evaluation.
    change(
        sources[1],
        lambda run: run["cases"][0]["evaluation"]["retrieval"]["metrics"][
            "mrr_at_20"
        ].update(value=0.123),
    )
    real = r.reevaluate
    calls = Mock(wraps=real)
    monkeypatch.setattr(r, "reevaluate", calls)
    result = execute(sources, ef04_history)
    refused(result, "equivalence_divergent")
    assert calls.call_count == 2
    assert legacy.read_bytes() != b""  # present throughout; never consumed


@pytest.mark.parametrize(
    "field,value,code",
    [
        ("commit", "6b86603fc7e6ab1786535ca6a882cfc5503fec2a", "unknown_producer"),
        ("dirty", True, "dirty_or_unknown_provenance"),
    ],
)
def test_N8_N9_real_producer_refusal(sources, ef04_history, field, value, code):  # noqa: F811
    change(sources[1], lambda run: run["code"].update({field: value}))
    refused(execute(sources, ef04_history), code, "not_applicable")


def test_N11_holdout_never_reaches_ef04_scorer(sources, ef04_history, monkeypatch):  # noqa: F811
    change(sources[1], lambda run: run["selection"].update(split="holdout"))
    spy = fake_api(monkeypatch)
    refused(execute(sources, ef04_history), "holdout_not_authorized", "not_applicable")
    assert spy.call_count == 1  # dev only; no holdout scoring


def test_N12_real_artifact_mismatch(sources, ef04_history, monkeypatch):  # noqa: F811
    spec = copy.deepcopy(ef04_history["artifacts"])
    spec["dataset_ref"]["dataset_digest"] = "9" * 64
    monkeypatch.setattr(
        r.scoring_client,
        "run_scoring",
        Mock(side_effect=AssertionError("must not score")),
    )
    result = controller.verify_uniformity(
        sources[:1], sources[1:2], artifacts=spec, git_root=ROOT
    )
    refused(result, "artifact_identity_mismatch", "not_applicable")
    r.scoring_client.run_scoring.assert_not_called()


@pytest.mark.parametrize("mode", ["missing", "corrupt"])
def test_missing_or_corrupt_source(sources, ef04_history, monkeypatch, mode):  # noqa: F811
    spy = fake_api(monkeypatch)
    if mode == "missing":
        sources[1].unlink()
    else:
        sources[1].write_bytes(b"not json")
    refused(
        execute(sources, ef04_history),
        "input_unavailable" if mode == "missing" else "invalid_json",
    )
    assert spy.call_count == 1


@pytest.mark.parametrize(
    "when", ["during_first", "during_last", "replaced", "disappears"]
)
def test_A3_source_change_after_snapshot(sources, ef04_history, monkeypatch, when):  # noqa: F811
    snapshots = []

    def transform(path, report):
        snapshots.append(path)
        trigger = len(snapshots) == (2 if when == "during_last" else 1)
        if trigger:
            assert path.read_bytes() == sources[len(snapshots) - 1].read_bytes()
            if when == "replaced":
                replacement = sources[0].with_suffix(".replacement")
                replacement.write_bytes(sources[0].read_bytes() + b" ")
                os.replace(replacement, sources[0])
            elif when == "disappears":
                sources[0].unlink()
            else:
                sources[0].write_bytes(sources[0].read_bytes() + b" ")

    spy = fake_api(monkeypatch, transform)
    refused(execute(sources, ef04_history), "source_run_changed")
    assert spy.call_count == 2 and all(not p.exists() for p in snapshots)


def test_modified_before_read_is_the_selected_source(
    sources, ef04_history, monkeypatch
):  # noqa: F811
    # No prior seal exists. A modification preceding selection cannot be detected
    # as historical tampering; actual selected bytes must nevertheless be bound.
    sources[0].write_bytes(sources[0].read_bytes() + b" \n")
    fake_api(monkeypatch)
    result = execute(sources, ef04_history)
    positive(result)
    assert result["sources"][0]["original_sha256"] == sha256(sources[0].read_bytes())


@pytest.mark.parametrize("kind", ["sha", "id", "other_report", "snapshot"])
def test_A4_wrong_binding(sources, ef04_history, monkeypatch, kind):  # noqa: F811
    other = template_report(sources[3])

    def transform(path, report):
        if kind == "sha":
            report["source"]["sha256"] = other["source"]["sha256"]
        elif kind == "id":
            report["source"]["run_id"] = other["source"]["run_id"]
        elif kind == "other_report":
            report.clear()
            report.update(copy.deepcopy(other))
        else:
            path.write_bytes(path.read_bytes() + b" ")

    spy = fake_api(monkeypatch, transform)
    refused(
        execute(sources, ef04_history),
        "source_run_changed"
        if kind == "snapshot"
        else "run_id_mismatch"
        if kind == "id"
        else "source_sha256_mismatch",
    )
    assert spy.call_count == 2


def test_duplicate_run_id_different_source_bytes(sources, ef04_history, monkeypatch):  # noqa: F811
    run_id = r.read_run(sources[0])[0]["run_id"]
    change(sources[1], lambda run: run.update(run_id=run_id))
    assert sources[0].read_bytes() != sources[1].read_bytes()
    fake_api(monkeypatch)
    refused(execute(sources, ef04_history), "duplicate_run_id")


@pytest.mark.parametrize(
    "code", ["scorer_failed", "identity_failed", "isolation_failed"]
)
def test_A10_partial_failure(sources, ef04_history, monkeypatch, code):  # noqa: F811
    calls = []

    def call(path, **kwargs):
        calls.append(Path(path))
        if len(calls) == 2:
            raise r.ReevaluationError(code)
        return template_report(path), None

    monkeypatch.setattr(r, "reevaluate", call)
    refused(execute(sources, ef04_history, many=True), code)
    assert len(calls) == 4 and all(not p.exists() for p in calls)


def test_A2_legacy_identity_metadata(sources, ef04_history, monkeypatch):  # noqa: F811
    change(
        sources[1],
        lambda run: run.update(
            evaluator_fingerprint="legacy", evaluator_identity={"status": "VERIFIED"}
        ),
    )
    spy = fake_api(monkeypatch)
    refused(execute(sources, ef04_history), "invalid_structure", "not_applicable")
    assert spy.call_count == 1


def test_A7_real_mixed_population_not_omitted(sources, ef04_history, monkeypatch):  # noqa: F811
    sources[1].write_bytes(ef04_history["paths"]["failed"].read_bytes())
    real = r.reevaluate
    observed = []

    def call(path, **kwargs):
        report, location = real(path, **kwargs)
        observed.append(report)
        return report, location

    monkeypatch.setattr(r, "reevaluate", call)
    refused(execute(sources, ef04_history), "case_not_reevaluated")
    assert len(observed) == 2
    assert any(c["status"] == "not_reevaluated" for c in observed[1]["cases"])
    assert observed[1]["population"]["selected"] == 2


def test_private_permissions_and_sanitization(sources, ef04_history, monkeypatch):  # noqa: F811
    observed = []

    def transform(path, report):
        assert path.parent.name.startswith("clarus-ef05-inputs-")
        assert not path.resolve().is_relative_to(ROOT.resolve())
        if os.name != "nt":
            assert path.stat().st_mode & 0o777 == 0o600
            assert path.parent.stat().st_mode & 0o777 == 0o700
        observed.append(path)
        report["private_answer"] = "SECRET ANSWER /private/secret"

    fake_api(monkeypatch, transform)
    result = execute(sources, ef04_history)
    positive(result)
    encoded = canonical_bytes(result).decode()
    assert (
        "SECRET" not in encoded
        and "private" not in encoded
        and str(ROOT) not in encoded
    )
    assert all(not p.exists() for p in observed)


def test_exception_text_redacted(sources, ef04_history, monkeypatch):  # noqa: F811
    monkeypatch.setattr(
        r, "reevaluate", Mock(side_effect=r.ReevaluationError("SECRET /private/path"))
    )
    result = execute(sources, ef04_history)
    refused(result, "reevaluation_failed")
    assert "SECRET" not in canonical_bytes(result).decode()


def test_temporary_creation_failure_and_empty(sources, ef04_history, monkeypatch):  # noqa: F811
    monkeypatch.setattr(
        controller.tempfile, "TemporaryDirectory", Mock(side_effect=OSError("SECRET"))
    )
    refused(execute(sources, ef04_history), "snapshot_failed")
    refused(
        controller.verify_uniformity([], sources, artifacts={}, git_root=ROOT),
        "empty_sets",
        "not_applicable",
    )


def test_snapshot_substituted_between_validation_and_call(
    sources, ef04_history, monkeypatch
):
    original = r.read_run
    validated = []

    def substitute(path):
        result = original(path)
        validated.append(Path(path))
        Path(path).write_bytes(Path(path).read_bytes() + b" ")
        return result

    monkeypatch.setattr(r, "read_run", substitute)
    spy = Mock(side_effect=AssertionError("substituted snapshot must not reach API"))
    monkeypatch.setattr(r, "reevaluate", spy)
    refused(execute(sources, ef04_history), "source_run_changed")
    assert len(validated) == 2
    spy.assert_not_called()


def test_P1_two_runs_real(sources, ef04_history):
    positive(execute(sources, ef04_history))


def test_P4_irrelevant_scorer_change_real(sources, ef04_history, tmp_path, monkeypatch):
    from .ef03_support import clean_source

    scorer = clean_source(tmp_path / "isolated-scorer")
    command = r.scoring_client._command

    def local_command(executable, cache):
        args = command(executable, cache)
        args[-1] = str(scorer / "backend/apps/documents/evaluation/scoring_process.py")
        return args

    monkeypatch.setattr(r.scoring_client, "_command", local_command)
    real = r.reevaluate
    seen = []

    def call(path, **kwargs):
        report, output = real(path, **kwargs)
        seen.append(report)
        if len(seen) == 1:
            (scorer / "README.md").write_text(
                "Irrelevant documentation change between sides.\n"
            )
            (scorer / "backend/apps/documents/admin.py").write_text("UNUSED = 'EF05'\n")
        return report, output

    monkeypatch.setattr(r, "reevaluate", call)
    positive(execute(sources, ef04_history))
    assert len(seen) == 2
    assert all(
        c["identity_status"] == "VERIFIED" for report in seen for c in report["cases"]
    )


@pytest.mark.parametrize("bad", [None, [], {}, {"dirty": False}])
def test_malformed_source_provenance_sanitized(sources, ef04_history, bad):
    change(sources[1], lambda run: run.update(code=bad))
    refused(execute(sources, ef04_history), "invalid_structure", "not_applicable")


def test_returned_private_fields_not_echoed(sources, ef04_history, monkeypatch):
    def transform(path, report):
        report["source"].update(sha256="SECRET /private/path", run_id="SECRET RESPONSE")

    fake_api(monkeypatch, transform)
    result = execute(sources, ef04_history)
    refused(result, "source_sha256_mismatch")
    assert "SECRET" not in canonical_bytes(result).decode()


def test_snapshot_restriction_failure_stops_before_read(
    sources, ef04_history, monkeypatch
):
    monkeypatch.setattr(
        controller, "_restrict_directory", Mock(side_effect=OSError("SECRET"))
    )
    read = Mock(side_effect=AssertionError("no private run bytes before restriction"))
    monkeypatch.setattr(controller, "_read", read)
    refused(execute(sources, ef04_history), "snapshot_failed")
    read.assert_not_called()


@pytest.mark.skipif(os.name != "nt", reason="Windows DACL control")
def test_windows_snapshot_dacl(sources, ef04_history, monkeypatch):
    import subprocess

    command = r"""
$acl = Get-Acl -LiteralPath $env:EF05_ACL_PATH
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$allowed = @($user, 'S-1-5-18', 'S-1-5-32-544', 'S-1-3-4')
$unexpected = @($acl.Access | Where-Object { $_.AccessControlType -eq 'Allow' -and $_.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value -notin $allowed })
[pscustomobject]@{ restricted = ($unexpected.Count -eq 0); count = @($acl.Access).Count; protected = $acl.AreAccessRulesProtected } | ConvertTo-Json -Compress
"""
    powershell = (
        Path(os.environ["SystemRoot"])
        / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    checked = []

    def transform(path, report):
        for target in (path.parent, path):
            output = subprocess.check_output(
                [str(powershell), "-NoProfile", "-NonInteractive", "-Command", command],
                env={**os.environ, "EF05_ACL_PATH": str(target)},
                timeout=30,
            )
            acl = json.loads(output)
            assert acl["restricted"] and acl["count"] > 0, (
                "snapshot inherited broad permissions"
            )
            if target == path.parent:
                assert acl["protected"], "snapshot directory DACL not protected"
            checked.append(target)

    fake_api(monkeypatch, transform)
    positive(execute(sources, ef04_history))
    assert len(checked) == 4
