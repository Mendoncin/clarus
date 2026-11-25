"""Persisted independent goldens and adversarial E-F04 boundaries (offline)."""

import copy
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import zipfile
from pathlib import Path
from unittest.mock import Mock

import pytest
from apps.documents.evaluation import reevaluation as r
from apps.documents.evaluation.digests import canonical_bytes, sha256
from apps.documents.evaluation.scoring_client import ScoringProcessError

from .ef02_support import ROOT, archive_reference, artifact_spec, git_directory


@pytest.fixture(scope="session")
def ef04_history(tmp_path_factory):
    base = tmp_path_factory.mktemp("ef04-history")
    snapshot = archive_reference(base / "reference")
    driver = Path(__file__).with_name("ef04_oracle.py")
    process = subprocess.run(
        [sys.executable, "-I", "-B", str(driver), str(snapshot)],
        input=json.dumps({"target": str(base / "private")}).encode(),
        capture_output=True,
        timeout=180,
        cwd=snapshot,
        env={
            k: v
            for k, v in os.environ.items()
            if k.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP"}
        },
    )
    assert process.returncode == 0, process.stderr.decode(errors="replace")
    paths = {k: Path(v) for k, v in json.loads(process.stdout).items()}
    return {
        "snapshot": snapshot,
        "paths": paths,
        "artifacts": artifact_spec(snapshot / "backend/evaluation"),
    }


@pytest.fixture
def frozen(ef04_history, tmp_path):
    source = ef04_history["paths"]["divergent"]
    path = tmp_path / "run.json"
    shutil.copyfile(source, path)
    return path


def change(path, mutate):
    value = json.loads(path.read_bytes())
    mutate(value)
    path.write_bytes(canonical_bytes(value))
    return value


def execute(path, history):
    return r.reevaluate(path, artifacts=history["artifacts"], git_root=ROOT)


@pytest.fixture(scope="session")
def ef04_results(ef04_history):
    results = {}
    for mode in (
        "dev36",
        "divergent",
        "insufficient",
        "adversarial",
        "retry",
        "failed",
        "aborted",
        "dry_run",
        "duplicates",
    ):
        path = ef04_history["paths"][mode]
        before = path.read_bytes()
        report, output = execute(path, ef04_history)
        assert path.read_bytes() == before
        assert json.loads(output.read_bytes()) == report
        results[mode] = report
    return results


@pytest.mark.parametrize(
    "mode", ["dev36", "divergent", "insufficient", "adversarial", "retry"]
)
def test_A1_D1_historical_persisted_golden(ef04_results, ef04_history, mode):
    report = ef04_results[mode]
    historical = json.loads(ef04_history["paths"][mode].read_bytes())
    assert report["equivalence"] == "equal"
    assert report["population"]["selected"] == (36 if mode == "dev36" else 2)
    assert report["population"]["reevaluated"] == report["population"]["selected"]
    for old, new in zip(historical["cases"], report["cases"], strict=True):
        assert new["evaluation_sha256"] == sha256(canonical_bytes(old["evaluation"]))
        assert new["equivalence"] == "equal"
    if mode == "retry":
        assert len(historical["cases"][0]["attempts"]) == 2
        assert historical["cases"][0]["attempts"][0]["failed"] is True
    if mode == "divergent":
        assert any(
            x["observation_consistency"]["comparable_prefix_observed"] is False
            for x in historical["cases"]
        )
        assert any(
            x["diagnostic_ranking"] != x["effective_context"]
            for x in historical["cases"]
        )
    if mode == "adversarial":
        assert any(
            any(
                s["numerator"] > 0
                for s in x["evaluation"]["groundedness"]["adversarial_context_spans"]
            )
            for x in historical["cases"]
        )


def test_dev_population_AND_OR(ef04_history, ef04_results):
    dataset = json.loads(
        (
            ef04_history["snapshot"] / "backend/evaluation/datasets/v1/cases.json"
        ).read_bytes()
    )
    dev = [c for c in dataset["cases"] if c["split"] == "dev"]
    assert len(dev) == len(ef04_results["dev36"]["cases"]) == 36
    assert any(len(c["evidence_requirements"]) > 1 for c in dev)
    assert any(len(g["any_of"]) > 1 for c in dev for g in c["evidence_requirements"])


@pytest.mark.parametrize("mode", ["failed", "aborted", "dry_run", "duplicates"])
def test_A5_F1_F2_DN07(ef04_history, mode):
    old = json.loads(ef04_history["paths"][mode].read_bytes())
    new, _ = execute(ef04_history["paths"][mode], ef04_history)
    assert new["source"]["status"] == old["status"]
    assert new["source"]["completeness"] == old["completeness"]
    assert new["population"]["selected"] == 2
    assert new["population"]["not_reevaluated"] > 0
    for before, after in zip(old["cases"], new["cases"], strict=True):
        if before["outcome"] != "evaluated":
            assert after["status"] == "not_reevaluated"
            assert after["original_outcome"] == before["outcome"]
            assert "evaluation_sha256" not in after and "identity" not in after


@pytest.mark.parametrize("field", sorted(r.OBSERVATIONS))
@pytest.mark.parametrize("value", ["missing", None])
def test_A2_A6_C2_required_observations(frozen, field, value):
    def mutate(run):
        if value == "missing":
            del run["cases"][0][field]
        else:
            run["cases"][0][field] = value

    change(frozen, mutate)
    with pytest.raises(r.ReevaluationError):
        r.read_run(frozen)


def test_A3_usage_null_and_exact_response(frozen, ef04_history):
    run = change(
        frozen,
        lambda v: v["cases"][0]["response"].update(
            usage=None, answer="  SECRET ANSWER  "
        ),
    )
    row = run["cases"][0]
    # Keep independently persisted final-attempt observation coherent.
    row["attempts"][-1]["response"] = copy.deepcopy(row["response"])
    frozen.write_bytes(canonical_bytes(run))
    parsed, _ = r.read_run(frozen)
    payload = r.adapt_case(parsed["cases"][0], ef04_history["artifacts"], "historical")
    assert payload["response"]["text"] == "  SECRET ANSWER  "
    assert parsed["cases"][0]["response"]["usage"] is None


@pytest.mark.parametrize(
    "mutation",
    [
        "rank",
        "truncate",
        "comparable",
        "population",
        "unknown_case_key",
        "unknown_top_key",
        "missing_outcome",
        "technical_error",
        "invalid_status",
    ],
)
def test_A4_C5_strict_contract(frozen, mutation):
    def mutate(run):
        row = run["cases"][0]
        if mutation == "rank":
            row["diagnostic_ranking"][0]["rank"] = 99
        if mutation == "truncate":
            row["diagnostic_ranking"] = row["diagnostic_ranking"][:1]
        if mutation == "comparable":
            row["observation_consistency"]["comparable_prefix_observed"] = True
        if mutation == "population":
            run["selection"]["selected"] = 1
        if mutation == "unknown_case_key":
            row["selection_trace"] = []
        if mutation == "unknown_top_key":
            run["system_under_test"] = {}
        if mutation == "missing_outcome":
            del row["outcome"]
        if mutation in {"technical_error", "invalid_status"}:
            row["response"]["status"] = mutation

    change(frozen, mutate)
    with pytest.raises(r.ReevaluationError):
        r.read_run(frozen)


@pytest.mark.parametrize(
    "data",
    [
        b'{"x":1,"x":2}',
        b'{"x":NaN}',
        b'{"x":Infinity}',
        b'{"x":1e999}',
        b"{",
        b"[]",
        b'"\\ud800"',
    ],
)
def test_H2_strict_json(tmp_path, data):
    path = tmp_path / "bad.json"
    path.write_bytes(data)
    with pytest.raises(r.ReevaluationError):
        r.read_run(path)


def test_H2_size(frozen, monkeypatch):
    monkeypatch.setattr(r, "RUN_LIMIT", 50)
    with pytest.raises(r.ReevaluationError, match="payload_too_large"):
        r.read_run(frozen)


@pytest.mark.parametrize(
    "mutation",
    [
        "dirty",
        "unknown",
        "missing_commit",
        "c69298b",
        "unknown_schema",
        "E+E.1",
        "holdout",
    ],
)
def test_B5_E3_G1_G2(frozen, ef04_history, mutation):
    def mutate(run):
        if mutation == "dirty":
            run["code"]["dirty"] = True
        if mutation == "unknown":
            run["code"]["commit"] = "0" * 40
        if mutation == "missing_commit":
            run["code"]["commit"] = None
        if mutation == "c69298b":
            run["code"]["commit"] = "c69298b5df8d380ab27bb9677848541a02670757"
        if mutation == "unknown_schema":
            run["report_schema"] = "clarus.ai-evaluation.run/2"
        if mutation == "E+E.1":
            run.update(evaluator={"fingerprint": "legacy"}, system_under_test={})
        if mutation == "holdout":
            run["selection"]["split"] = "holdout"

    change(frozen, mutate)
    with pytest.raises(r.ReevaluationError):
        execute(frozen, ef04_history)


@pytest.mark.parametrize("commit", list(r.PRODUCERS))
def test_proven_producer_blobs(commit):
    value, proof, corpus, dataset = r.verify_producer(
        {"commit": commit, "dirty": False}, ROOT
    )
    assert sha256(value.encode()) == proof["value_sha256"]
    assert (
        proof["commit"] == commit and proof["method"] == "static_ast_literal_assignment"
    )
    assert corpus[1] == "1.0.0" and dataset[1] == "2.0.0"


@pytest.mark.parametrize(
    "source",
    [
        b"X = build()",
        b'X = "a"\nX = "b"',
        b'if True:\n X = "a"',
        b"import evil\nX = evil.value",
    ],
)
def test_literal_never_executes(source):
    with pytest.raises(r.ReevaluationError):
        r._literal(source, "X")


def test_literal_unavailable_git(ef04_history, frozen, tmp_path):
    with pytest.raises(r.ReevaluationError):
        r.reevaluate(frozen, artifacts=ef04_history["artifacts"], git_root=tmp_path)


@pytest.mark.parametrize(
    "mutation",
    [
        "dataset_resealed",
        "version",
        "corpus_byte",
        "case_digest",
        "identities",
        "manifest_digest",
        "run_documents",
    ],
)
def test_B1_B2_B3_B4_B6_artifacts(frozen, ef04_history, tmp_path, mutation):
    root = tmp_path / "external"
    shutil.copytree(ef04_history["snapshot"] / "backend/evaluation", root)
    spec = artifact_spec(root)
    if mutation in {"dataset_resealed", "version"}:
        from apps.documents.evaluation.digests import case_digest, dataset_digest

        path = root / spec["dataset"]
        dataset = json.loads(path.read_bytes())
        if mutation == "dataset_resealed":
            dataset["cases"][0]["question"] += " changed"
            dataset["cases"][0]["case_digest"] = case_digest(dataset["cases"][0])
        else:
            dataset["dataset_version"] = "1.0.0"
        dataset["dataset_digest"] = dataset_digest(dataset)
        path.write_bytes(canonical_bytes(dataset))
    if mutation == "corpus_byte":
        manifest = json.loads((root / spec["manifest"]).read_bytes())
        path = (root / spec["manifest"]).parent / manifest["documents"][0]["path"]
        path.write_bytes(path.read_bytes() + b"X")
    if mutation == "identities":
        path = root / spec["identities"]
        value = json.loads(path.read_bytes())
        value["cases"][0]["case_digest"] = "0" * 64
        path.write_bytes(canonical_bytes(value))
    if mutation == "case_digest":
        change(frozen, lambda v: v["cases"][0].update(case_digest="0" * 64))
    if mutation == "manifest_digest":
        change(frozen, lambda v: v["corpus"].update(manifest_digest="0" * 64))
    if mutation == "run_documents":
        change(frozen, lambda v: v["corpus"]["documents"][0].update(sha256="0" * 64))
    with pytest.raises(r.ReevaluationError):
        r.reevaluate(frozen, artifacts=spec, git_root=ROOT)


@pytest.mark.parametrize(
    "path",
    [
        "../manifest.json",
        "/private/manifest.json",
        "C:/private/manifest.json",
        "a/../manifest.json",
        "a\\manifest.json",
    ],
)
def test_H1_traversal(frozen, ef04_history, path):
    spec = copy.deepcopy(ef04_history["artifacts"])
    spec["manifest"] = path
    with pytest.raises(r.ReevaluationError):
        r.reevaluate(frozen, artifacts=spec, git_root=ROOT)


def test_B4_case_digest_before_scorer(frozen, ef04_history, monkeypatch):
    change(frozen, lambda v: v["cases"][0].update(case_digest="0" * 64))
    call = Mock(side_effect=AssertionError("must not score"))
    monkeypatch.setattr(r.scoring_client, "run_scoring", call)
    with pytest.raises(r.ReevaluationError):
        execute(frozen, ef04_history)
    call.assert_not_called()


def test_D2_exact_divergence(frozen, ef04_history):
    def mutate(run):
        metric = run["cases"][0]["evaluation"]["retrieval"]["metrics"]["mrr_at_20"]
        metric["value"] = 0.12345678901234567

    change(frozen, mutate)
    report, _ = execute(frozen, ef04_history)
    assert report["operation_status"] == "completed"
    assert report["cases"][0]["equivalence"] == report["equivalence"] == "divergent"
    assert report["cases"][1]["equivalence"] == "equal"


@pytest.mark.parametrize(
    "code",
    ["timeout", "start_failed", "invalid_output", "identity_failed", "scoring_failed"],
)
def test_D3_I4_no_partial_or_fallback(frozen, ef04_history, monkeypatch, code):
    call = Mock(side_effect=ScoringProcessError(code))
    writer = Mock()
    monkeypatch.setattr(r, "_write_private", writer)
    monkeypatch.setattr(r.scoring_client, "run_scoring", call)
    with pytest.raises(r.ReevaluationError, match="scorer_failed"):
        execute(frozen, ef04_history)
    assert call.call_count == 1
    writer.assert_not_called()


def test_partial_late_failure(frozen, ef04_history, ef04_results, monkeypatch):
    # Reuse a real validated child result only to avoid a second expensive startup.
    original = r.scoring_client.run_scoring
    calls = []

    def failing(payload, **kw):
        calls.append(payload["case_id"])
        if len(calls) == 2:
            raise ScoringProcessError("identity_failed")
        return original(payload, **kw)

    writer = Mock()
    monkeypatch.setattr(r, "_write_private", writer)
    monkeypatch.setattr(r.scoring_client, "run_scoring", failing)
    with pytest.raises(r.ReevaluationError):
        execute(frozen, ef04_history)
    assert len(calls) == 2
    writer.assert_not_called()


def test_C7_H4_invalid_chunks_sources(frozen, ef04_history):
    run = json.loads(frozen.read_bytes())
    row = run["cases"][0]
    row["sources"][0]["institution_key"] = "another-institution"
    row["attempts"][-1]["sources"] = copy.deepcopy(row["sources"])
    frozen.write_bytes(canonical_bytes(run))
    with pytest.raises(r.ReevaluationError):
        execute(frozen, ef04_history)


def test_C7_contradictory_chunk_id(frozen, ef04_history):
    run = json.loads(frozen.read_bytes())
    row = run["cases"][0]
    assert len(row["effective_context"]) > 1
    row["effective_context"][1]["chunk_id"] = row["effective_context"][0]["chunk_id"]
    row["attempts"][-1]["effective_context"] = copy.deepcopy(row["effective_context"])
    frozen.write_bytes(canonical_bytes(run))
    with pytest.raises(r.ReevaluationError):
        execute(frozen, ef04_history)


def test_C1_C6_adapter_preserves_observations(frozen, ef04_history):
    run, _ = r.read_run(frozen)
    row = run["cases"][0]
    payload = r.adapt_case(row, ef04_history["artifacts"], "historical")
    assert (
        set(payload)
        == r.adapt_case(row, ef04_history["artifacts"], "historical").keys()
    )
    assert payload["ranking_rows"] == row["diagnostic_ranking"]
    assert payload["context_rows"] == row["effective_context"]
    assert payload["source_rows"] == row["sources"]
    assert (
        "selection_trace" not in payload
        and "internal_selection_diagnostics" not in payload
    )
    assert payload["response"]["generation_performed"] is True
    assert payload["comparable"] is False


def test_E1_E2_E4_identity_isolation(ef04_results):
    for report in ef04_results.values():
        for row in report["cases"]:
            if row["status"] != "reevaluated":
                continue
            identity = row["identity"]
            assert row["identity_status"] == identity["integrity"]["status"]
            assert identity["integrity"]["status"] in {"VERIFIED", "UNVERIFIED"}
            assert not any(
                x["name"].startswith(
                    ("django", "apps.documents.evaluation.reevaluation")
                )
                for x in identity["runtime_inventory"]
            )


def test_G3_comparator_rejects_derived(ef04_results):
    from apps.documents.evaluation.comparison import ComparisonError, validate_run

    with pytest.raises(ComparisonError, match="Unsupported run schema"):
        validate_run(ef04_results["dev36"])


def test_H3_private_sanitized(ef04_results, ef04_history):
    for name, report in ef04_results.items():
        encoded = canonical_bytes(report).decode()
        old = json.loads(ef04_history["paths"][name].read_bytes())
        for word in (
            "manifest_path",
            "institution_id_transient",
            "effective_context",
            "diagnostic_ranking",
            "generation_input",
            "SECRET",
            "fake-test-key",
        ):
            assert word not in encoded
        assert old["corpus"]["manifest_path"] not in encoded
        assert "Resposta sintética" not in encoded
        assert report["states"]["methodological_comparability"] == "not_assessed"


def test_I1_I2_I3_offline_immutable_repeat(
    frozen, ef04_history, ef04_results, monkeypatch
):
    import openai
    from django.db.backends.base.base import BaseDatabaseWrapper

    def forbidden(*a, **kw):
        raise AssertionError("offline operation violated")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(BaseDatabaseWrapper, "ensure_connection", forbidden)
    monkeypatch.setattr(openai.OpenAI, "__init__", forbidden)
    before = frozen.read_bytes()
    again, path = execute(frozen, ef04_history)
    assert frozen.read_bytes() == before
    assert [x["evaluation_sha256"] for x in again["cases"]] == [
        x["evaluation_sha256"] for x in ef04_results["divergent"]["cases"]
    ]
    assert path != frozen and path.parent != frozen.parent
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600
        assert path.parent.stat().st_mode & 0o777 == 0o700


def test_dirty_real_historical_run_refused(ef04_history):
    with pytest.raises(r.ReevaluationError, match="dirty_or_unknown_provenance"):
        execute(ef04_history["paths"]["dirty"], ef04_history)


def test_c69298b_real_source_contract_refused():
    from apps.documents.evaluation.scorer_identity_source import blobs

    old = blobs(
        ROOT, "c69298b5df8d380ab27bb9677848541a02670757", [r.PACKAGE + "runner.py"]
    )
    new = blobs(ROOT, r.REFERENCE, [r.PACKAGE + "runner.py"])
    assert old != new
    assert b'row.pop("generation_input", None)' not in old[r.PACKAGE + "runner.py"]
    assert b'row.pop("generation_input", None)' in new[r.PACKAGE + "runner.py"]
    with pytest.raises(r.ReevaluationError, match="unknown_producer"):
        r.verify_producer(
            {"commit": "c69298b5df8d380ab27bb9677848541a02670757", "dirty": False}, ROOT
        )


@pytest.mark.parametrize("operation", ["timeout", "malformed_output"])
def test_I4_actual_client_failure(frozen, ef04_history, monkeypatch, operation):
    writer = Mock()
    monkeypatch.setattr(r, "_write_private", writer)
    if operation == "malformed_output":
        monkeypatch.setattr(
            r.scoring_client, "_exchange", lambda *a, **kw: (b'{"ok":true}', 99999)
        )
    with pytest.raises(r.ReevaluationError, match="scorer_failed"):
        r.reevaluate(
            frozen,
            artifacts=ef04_history["artifacts"],
            git_root=ROOT,
            timeout=0.001 if operation == "timeout" else 30,
        )
    writer.assert_not_called()


def test_missing_source_chunk_ids_observed_not_invented(frozen, ef04_history):
    run = json.loads(frozen.read_bytes())
    row = run["cases"][0]
    for source in row["sources"]:
        source["chunk_ids"] = None
    row["attempts"][-1]["sources"] = copy.deepcopy(row["sources"])
    frozen.write_bytes(canonical_bytes(run))
    report, _ = execute(frozen, ef04_history)
    # The historical evaluation still includes IDs: changed observation is a
    # divergence, not an excuse to manufacture citations or claim equivalence.
    assert report["cases"][0]["status"] == "reevaluated"
    assert report["cases"][0]["equivalence"] == "divergent"


def test_real_UNVERIFIED_preserved(frozen, ef04_history, tmp_path, monkeypatch):
    from .ef03_support import clean_source

    copied = clean_source(tmp_path / "scorer-copy")
    metric = copied / "backend/apps/documents/evaluation/metrics.py"
    metric.write_bytes(metric.read_bytes() + b"\n# disposable dirty source\n")
    command = r.scoring_client._command

    def copied_command(executable, cache):
        result = command(executable, cache)
        result[-1] = str(
            copied / "backend/apps/documents/evaluation/scoring_process.py"
        )
        return result

    monkeypatch.setattr(r.scoring_client, "_command", copied_command)
    report, _ = execute(frozen, ef04_history)
    for case in report["cases"]:
        assert (
            case["identity_status"]
            == case["identity"]["integrity"]["status"]
            == "UNVERIFIED"
        )
        assert "code_dirty" in case["identity"]["integrity"]["issues"]


def test_H1_symlink_escape(frozen, ef04_history, tmp_path):
    root = tmp_path / "links"
    root.mkdir()
    link = root / "linked"
    try:
        link.symlink_to(
            Path(ef04_history["artifacts"]["root"]), target_is_directory=True
        )
    except OSError:
        pytest.skip("Host does not permit creating symlinks")
    spec = copy.deepcopy(ef04_history["artifacts"])
    spec.update(root=str(root), manifest="linked/corpus/v1/manifest.json")
    with pytest.raises(r.ReevaluationError):
        r.reevaluate(frozen, artifacts=spec, git_root=ROOT)


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        ("SECRET /private/password=synthetic", "historical_reason_redacted"),
        ("preflight_failed", "preflight_failed"),
    ],
)
def test_report_redacts_untrusted_reason(ef04_history, tmp_path, reason, expected):
    path = tmp_path / "failed.json"
    shutil.copyfile(ef04_history["paths"]["failed"], path)
    change(
        path,
        lambda v: v["cases"][0].update(reason=reason),
    )
    report, _ = execute(path, ef04_history)
    assert report["cases"][0]["reason"] == expected
    assert "SECRET" not in canonical_bytes(report).decode()


def test_parent_import_is_Django_free():
    script = (
        'import sys; sys.path.insert(0, "backend"); '
        "from apps.documents.evaluation import reevaluation; "
        'assert not any(x.startswith(("django", "openai", "psycopg")) for x in sys.modules); '
        'assert "apps.documents.evaluation.scoring" not in sys.modules'
    )
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", script],
        cwd=ROOT,
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")


def test_c69298b_persisted_legacy_producer_refused(ef04_history, tmp_path):
    archive = tmp_path / "legacy.zip"
    snapshot = tmp_path / "legacy"
    subprocess.run(
        [
            "git",
            "--git-dir",
            str(git_directory()),
            "archive",
            "--format=zip",
            "--output",
            str(archive),
            "c69298b5df8d380ab27bb9677848541a02670757",
        ],
        check=True,
    )
    with zipfile.ZipFile(archive) as stream:
        stream.extractall(snapshot)
    process = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            str(Path(__file__).with_name("ef04_oracle.py")),
            str(snapshot),
        ],
        input=json.dumps(
            {
                "target": str(tmp_path / "private-legacy"),
                "fixture_path": str(
                    ef04_history["snapshot"]
                    / "backend/tests/test_evaluation_phase_c.py"
                ),
            }
        ).encode(),
        capture_output=True,
        timeout=90,
        cwd=snapshot,
        env={
            k: v
            for k, v in os.environ.items()
            if k.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP"}
        },
    )
    assert process.returncode == 0, process.stderr.decode(errors="replace")
    path = Path(json.loads(process.stdout)["legacy"])
    persisted = json.loads(path.read_bytes())
    assert persisted["code"]["commit"].startswith("c69298b")
    assert persisted["cases"][0]["outcome"] == "evaluated"
    assert "diagnostic_ranking" not in persisted["cases"][0]["attempts"][-1]
    with pytest.raises(r.ReevaluationError):
        execute(path, ef04_history)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("min_score", "0.5"),
        ("generation_timeout", False),
        ("concurrency", True),
        ("max_context_chars", None),
        ("grounding_instructions_digest", "invalid"),
        ("temperature", 0.2),
    ],
)
def test_pipeline_rejects_impossible_historical_types(frozen, field, value):
    change(frozen, lambda run: run["pipeline"].update({field: value}))
    with pytest.raises(r.ReevaluationError):
        r.read_run(frozen)


def test_duplicate_candidate_cannot_be_evaluated(frozen):
    def mutate(run):
        row = run["cases"][0]
        row["diagnostic_ranking"][1] = {**row["diagnostic_ranking"][0], "rank": 2}

    change(frozen, mutate)
    with pytest.raises(r.ReevaluationError, match="duplicate_candidate"):
        r.read_run(frozen)


def test_all_historical_golden_files_pass_final_reader(ef04_history):
    for mode, path in ef04_history["paths"].items():
        run, digest = r.read_run(path)
        assert digest == sha256(path.read_bytes())
        assert run["selection"]["selected"] == (36 if mode == "dev36" else 2)


def test_forged_manifest_is_rejected_before_extraction(
    frozen, ef04_history, tmp_path, monkeypatch
):
    root = tmp_path / "forged-external"
    shutil.copytree(ef04_history["snapshot"] / "backend/evaluation", root)
    spec = artifact_spec(root)
    path = root / spec["manifest"]
    manifest = json.loads(path.read_bytes())
    manifest["documents"][0]["name"] += " forged"
    path.write_bytes(canonical_bytes(manifest))

    def mutate(run):
        run["corpus"]["manifest_digest"] = sha256(canonical_bytes(manifest))
        run["corpus"]["documents"] = copy.deepcopy(manifest["documents"])

    change(frozen, mutate)
    extract = Mock(side_effect=AssertionError("must verify digest before extraction"))
    monkeypatch.setattr(r, "extract_text", extract)
    with pytest.raises(r.ReevaluationError, match="artifact_content_digest_mismatch"):
        r.reevaluate(frozen, artifacts=spec, git_root=ROOT)
    extract.assert_not_called()


# C01: historical identities and one-field controls; expected evaluations always
# come from persisted ff07f4b run/1, never from the new scorer.
C01_UNREGISTERED = "7c2e2c4e8d7eeb4495a95dc1cf09b09a2030465d"


def assert_c01_unknown_producer(module, path, history):
    try:
        module.reevaluate(path, artifacts=history["artifacts"], git_root=ROOT)
    except module.ReevaluationError as error:
        assert str(error) == "unknown_producer", (
            f"unregistered descendant: expected unknown_producer, got {error}"
        )
    else:
        raise AssertionError("unregistered descendant accepted")


def test_C01_unregistered_descendant(frozen, ef04_history, monkeypatch):
    from apps.documents.evaluation.scorer_identity_source import blobs

    assert (
        subprocess.check_output(
            [
                "git",
                "--git-dir",
                str(git_directory()),
                "rev-parse",
                C01_UNREGISTERED + "^{commit}",
            ],
            text=True,
        ).strip()
        == C01_UNREGISTERED
    )
    ancestry = subprocess.run(
        [
            "git",
            "--git-dir",
            str(git_directory()),
            "merge-base",
            "--is-ancestor",
            "44881d0cd1deae8f382f0dd19012086bdc2fc113",
            C01_UNREGISTERED,
        ],
        check=False,
    )
    assert ancestry.returncode == 0
    assert C01_UNREGISTERED not in r.PRODUCERS
    assert blobs(ROOT, C01_UNREGISTERED, r.PRODUCER_FILES) == blobs(
        ROOT, r.REFERENCE, r.PRODUCER_FILES
    )
    before, _ = r.read_run(frozen)
    baseline, _ = execute(frozen, ef04_history)
    assert baseline["equivalence"] == "equal"
    after = change(frozen, lambda run: run["code"].update(commit=C01_UNREGISTERED))
    expected = copy.deepcopy(before)
    expected["code"]["commit"] = C01_UNREGISTERED
    assert after == expected
    assert after["code"]["dirty"] is False
    r.read_run(frozen)
    producer = Mock(wraps=r.verify_producer)
    scorer = Mock(side_effect=AssertionError("must refuse before scoring"))
    writer = Mock()
    monkeypatch.setattr(r, "verify_producer", producer)
    monkeypatch.setattr(r.scoring_client, "run_scoring", scorer)
    monkeypatch.setattr(r, "_write_private", writer)
    assert_c01_unknown_producer(r, frozen, ef04_history)
    producer.assert_called_once_with(after["code"], ROOT)
    scorer.assert_not_called()
    writer.assert_not_called()


@pytest.fixture(scope="session")
def c01_golden(ef04_history):
    # Capture genuine isolated replies once; replay requires the same validated
    # artifacts and observations. Only the disposable snapshot root can differ.
    path = ef04_history["paths"]["dev36"]
    before = path.read_bytes()
    replies = {}
    original = r.scoring_client.run_scoring

    def capture(payload, **kwargs):
        reply = original(payload, **kwargs)
        replies[payload["case_id"]] = (copy.deepcopy(payload), copy.deepcopy(reply))
        return reply

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(r.scoring_client, "run_scoring", capture)
        report, _ = execute(path, ef04_history)
    assert path.read_bytes() == before
    historical = json.loads(before)
    assert report["equivalence"] == "equal"
    assert len(replies) == len(historical["cases"]) == 36
    for row in historical["cases"]:
        assert canonical_bytes(replies[row["case_id"]][1]["evaluation"]) == (
            canonical_bytes(row["evaluation"])
        )
    return historical, replies


def assert_c01_exact_divergence(module, path, history, golden, field, monkeypatch):
    historical, replies = golden
    run = copy.deepcopy(historical)
    index = 0 if field == "answerability" else 3
    evaluation = run["cases"][index]["evaluation"]
    if field == "answerability":
        metric = evaluation["answerability"]["canonical_insufficiency_literal"]
        assert metric == {"value": False, "status": "computed", "reason": None}
        original = metric["value"]
        metric["value"] = True
    else:
        assert run["cases"][index]["case_id"] == "RAG-0005"
        metric = evaluation["retrieval"]["metrics"]["mrr_at_20"]
        original = metric["value"]
        assert original == 0.5 and metric["status"] == "computed"
        metric["value"] = math.nextafter(original, math.inf)
        assert 0 < original < metric["value"] < 1
        assert metric["value"] - original == math.ulp(original) < 1e-9
        assert math.nextafter(metric["value"], -math.inf) == original
    altered = metric["value"]
    assert canonical_bytes(evaluation) != canonical_bytes(
        historical["cases"][index]["evaluation"]
    )
    module.validate_evaluation(evaluation)
    # Restoring exactly one leaf reconstructs the complete original run.
    metric["value"] = original
    assert canonical_bytes(run) == canonical_bytes(historical)
    metric["value"] = altered
    path.write_bytes(canonical_bytes(run))
    module.read_run(path)

    def replay(payload, **kwargs):
        request, reply = replies[payload["case_id"]]
        request = copy.deepcopy(request)
        request["artifacts"]["root"] = payload["artifacts"]["root"]
        assert canonical_bytes(payload) == canonical_bytes(request)
        return copy.deepcopy(reply)

    with monkeypatch.context() as patch:
        patch.setattr(module.scoring_client, "run_scoring", replay)
        report, _ = module.reevaluate(
            path, artifacts=history["artifacts"], git_root=ROOT
        )
    assert report["operation_status"] == "completed"
    target = report["cases"][index]
    # Full hashes prove both the precise tamper and the unchanged actual result.
    assert target["evaluation_sha256"] == sha256(
        canonical_bytes(historical["cases"][index]["evaluation"])
    )
    assert target["historical_evaluation_sha256"] == sha256(canonical_bytes(evaluation))
    assert target["equivalence"] == "divergent", (
        f"{field}-only difference missed: {target['equivalence']}"
    )
    assert report["equivalence"] == "divergent"
    assert all(
        row["equivalence"] == "equal"
        for i, row in enumerate(report["cases"])
        if i != index
    )


def test_C01_answerability_only(frozen, ef04_history, c01_golden, monkeypatch):
    assert_c01_exact_divergence(
        r, frozen, ef04_history, c01_golden, "answerability", monkeypatch
    )


def test_C01_one_ulp(frozen, ef04_history, c01_golden, monkeypatch):
    assert_c01_exact_divergence(r, frozen, ef04_history, c01_golden, "ulp", monkeypatch)


def test_C01_legitimate_population(ef04_history, monkeypatch):
    # The historical producer supplies a real mixed run: first case failed,
    # second evaluated. The wholly aborted run proves zero scoring as well.
    for mode, expected_count in (("aborted", 0), ("failed", 1)):
        source = ef04_history["paths"][mode]
        before = source.read_bytes()
        old = json.loads(before)
        failed = [row for row in old["cases"] if row["outcome"] != "evaluated"]
        assert failed and all("evaluation" not in row for row in failed)
        scorer = Mock(wraps=r.scoring_client.run_scoring)
        with monkeypatch.context() as patch:
            patch.setattr(r.scoring_client, "run_scoring", scorer)
            report, _ = execute(source, ef04_history)
        assert source.read_bytes() == before
        assert scorer.call_count == expected_count
        assert [call.args[0]["case_id"] for call in scorer.call_args_list] == [
            row["case_id"] for row in old["cases"] if row["outcome"] == "evaluated"
        ]
        assert report["population"] == {
            "split": "dev",
            "selected_case_ids": old["selection"]["selected_case_ids"],
            "selected": 2,
            "originally_evaluated": expected_count,
            "originally_not_evaluated": 2 - expected_count,
            "reevaluated": expected_count,
            "not_reevaluated": 2 - expected_count,
        }
        for original, row in zip(old["cases"], report["cases"], strict=True):
            assert row["case_id"] == original["case_id"]
            assert row["original_outcome"] == original["outcome"]
            if original["outcome"] != "evaluated":
                assert row["status"] == "not_reevaluated"
                assert row["identity_status"] == "not_executed"
                assert row["equivalence"] == "not_checked"
                assert not {"evaluation", "evaluation_sha256", "identity"} & row.keys()


@pytest.mark.parametrize("mode", ["aborted", "failed"])
@pytest.mark.parametrize("value_kind", ["null", "empty_object", "evaluation", "string"])
def test_C01_unexpected_evaluation(ef04_history, frozen, monkeypatch, mode, value_kind):
    source = json.loads(ef04_history["paths"][mode].read_bytes())
    assert source["cases"][0]["outcome"] != "evaluated"
    assert "evaluation" not in source["cases"][0]
    if mode == "failed":
        assert source["cases"][1]["outcome"] == "evaluated"
    frozen.write_bytes(canonical_bytes(source))
    r.read_run(frozen)
    values = {
        "null": None,
        "empty_object": {},
        "string": "unexpected",
        "evaluation": json.loads(ef04_history["paths"]["divergent"].read_bytes())[
            "cases"
        ][0]["evaluation"],
    }
    target = next(row for row in source["cases"] if row["outcome"] != "evaluated")
    target["evaluation"] = values[value_kind]
    if value_kind == "evaluation":
        r.validate_evaluation(target["evaluation"])
    frozen.write_bytes(canonical_bytes(source))
    scorer, writer = Mock(), Mock()
    monkeypatch.setattr(r.scoring_client, "run_scoring", scorer)
    monkeypatch.setattr(r, "_write_private", writer)
    with pytest.raises(r.ReevaluationError, match="^unexpected_historical_evaluation$"):
        execute(frozen, ef04_history)
    scorer.assert_not_called()
    writer.assert_not_called()
