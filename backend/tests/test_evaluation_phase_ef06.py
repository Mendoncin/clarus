"""S3: legacy comparator policy, frozen comparison/1 and actual consumers."""

import copy
import io
import json
import subprocess
import sys

import pytest
from apps.documents.evaluation import comparison as cm
from apps.documents.evaluation import comparison_schema as cs
from apps.documents.evaluation.comparison_io import (
    envelope,
    load_run,
    load_sides,
    validate_comparison,
    write_comparison,
)
from django.core.management import call_command

from . import ef06_support as h
from .test_evaluation_phase_d import mutate_document, selected_metric
from .test_evaluation_phase_d2 import (
    assert_generation_suppressed,
    experiment,
    generation_metrics,
)

SCHEMA = "clarus.ai-evaluation.comparison/1"
H4 = {
    "status": "uniform_reproduction_established",
    "methodological_comparability": "not_assessed",
    "scorer_fingerprint": "a" * 64,
    "reasons": [],
}
# Representative rejected E+E.1 shape, inspected read-only in the protected
# original. Deliberately data only: do not import its identity implementation.
LEGACY = {
    "contract": "clarus.ai-evaluation.evaluator-identity/1",
    "file_set_id": "evaluator-v1",
    "files": [
        {"path": "backend/apps/documents/evaluation/metrics.py", "sha256": "a" * 64}
    ],
    "constants": {"rag.INSUFFICIENT_CONTEXT_ANSWER": "b" * 64},
    "dependencies": {"python": "synthetic"},
    "provenance": {
        "commit": h.PRODUCERS[0],
        "dirty": False,
        "runtime": "repository_files",
    },
    "fingerprint": "c" * 64,
}


def sides(*, different=False, counts=(3, 3), evidence=None):
    baseline, candidate = experiment(counts=counts)
    for side, commit in (
        (baseline, h.PRODUCERS[0]),
        (candidate, h.PRODUCERS[1] if different else h.PRODUCERS[0]),
    ):
        for run in side:
            run["code"] = {"commit": commit, "dirty": False}
            if evidence == "h4":
                run["evaluator_uniformity"] = copy.deepcopy(H4)
                run["scorer_fingerprint"] = H4["scorer_fingerprint"]
            elif evidence == "fingerprint":
                run["scorer_fingerprint"] = H4["scorer_fingerprint"]
                run["scorer_identity"] = {
                    "status": "VERIFIED",
                    "fingerprint": H4["scorer_fingerprint"],
                }
            elif evidence == "legacy":
                run["evaluator"] = copy.deepcopy(LEGACY)
                run["system_under_test"] = {
                    "contract": "clarus.ai-evaluation.sut-identity/1",
                    "groups": {
                        name: {
                            **copy.deepcopy(LEGACY),
                            "contract": "clarus.ai-evaluation.sut-group/1",
                        }
                        for name in ("ingestion", "index", "rag_runtime")
                    },
                }
    for run in baseline + candidate:
        assert cm.validate_run(run) is run
    return baseline, candidate


def compare(module=cm, **kwargs):
    return module.compare_runs(*sides(**kwargs), change_type="generation")["analysis"]


def assert_positive(analysis):
    technical = analysis["comparability"]
    assert technical["status"] == "VALID_CONTROLLED"
    assert (
        technical["evaluator_compatibility"]["status"] == "verified_same_clean_commit"
    )
    assert technical["blocking_conditions"] == technical["contradictions"] == []
    assert analysis["conclusion"]["blocking_conditions"] == []
    assert analysis["regression_candidates"]
    assert generation_metrics(analysis)
    assert all(
        m["interpretation_eligibility"]["allowed"] for m in generation_metrics(analysis)
    )


def assert_g10(analysis):
    technical = analysis["comparability"]
    # Isolated G10 oracle: a test blocked by any other condition fails here.
    assert analysis["repetitions"] == {
        "required_per_side": 3,
        "baseline": 3,
        "candidate": 3,
        "retries_counted": False,
    }
    assert technical["changed_groups"] == ["generation"]
    assert technical["source_identity"]["verified_identical"]
    assert technical["processed_text"]["status"] == "identical"
    assert technical["contradictions"] == []
    assert analysis["populations"]["fixed_population"]
    assert analysis["populations"]["datasets_identical"]
    assert technical["evaluator_compatibility"] == {
        "status": "unverified",
        "different_commits": True,
        "reason": "run_1_has_no_evaluator_identity_to_bridge_commits",
    }, "G10 must not promote different commits"
    assert technical["status"] == "UNVERIFIED"
    assert technical["blocking_conditions"] == ["evaluator_compatibility_unverified"]
    assert analysis["conclusion"]["blocking_conditions"] == [
        "evaluator_compatibility_unverified"
    ]
    assert not analysis["regression_candidates"]
    assert not analysis["improvements"]
    for m in analysis["metrics"]:
        assert not m["interpretation_eligibility"]["allowed"]
        assert (
            "evaluator_compatibility_unverified"
            in m["interpretation_eligibility"]["reasons"]
        )
    assert_generation_suppressed(analysis, "evaluator_compatibility_unverified")


def test_same_clean_commit_positive_legacy():
    assert_positive(compare())


@pytest.mark.parametrize("evidence", [None, "h4", "fingerprint", "legacy"])
def test_g10_different_registered_commits_even_with_evidence(evidence):
    assert_g10(compare(different=True, evidence=evidence))


@pytest.mark.parametrize("different", [False, True])
@pytest.mark.parametrize("evidence", ["h4", "fingerprint", "legacy"])
def test_unknown_evidence_has_exactly_no_effect(different, evidence, tmp_path):
    plain = compare(different=different)
    baseline, candidate = sides(different=different, evidence=evidence)
    # Reach the real reader and comparator, not just a closed output schema.
    paths = []
    for run in baseline + candidate:
        path = tmp_path / (run["run_id"] + ".json")
        path.write_text(json.dumps(run))
        assert load_run(path) == run
        paths.append(str(path))
    loaded = load_sides(paths[:3], paths[3:])
    actual = cm.compare_runs(*loaded, change_type="generation")["analysis"]
    assert actual == plain
    validate_comparison(
        envelope(
            {
                "report_schema": SCHEMA,
                "analysis": actual,
                "analysis_digest": cm.digest(actual),
            }
        )
    )


@pytest.mark.parametrize(
    "condition",
    [
        "corpus",
        "repetitions",
        "contradiction",
        "limited",
        "population",
        "dataset",
        "dirty",
    ],
)
def test_h4_cannot_erase_other_legacy_gates(condition):
    b, c = sides(evidence="h4", counts=(2, 3) if condition == "repetitions" else (3, 3))
    if condition == "corpus":
        for run in c:
            mutate_document(run, "sha256", "f" * 64)
    elif condition == "limited":
        for run in c:
            mutate_document(run, "processed_text_sha256", "f" * 64)
            run["anchor_revalidation"] = {"verified": True, "anchors_verified": 99}
    elif condition == "contradiction":
        for run in c:
            run["pipeline"]["top_k"] = 7
    elif condition == "population":
        for run in c:
            extra = copy.deepcopy(run["cases"][0])
            extra["case_id"] = "RAG-0002"
            run["cases"].append(extra)
            run["selection"].update(
                selected=2, selected_case_ids=["RAG-0001", "RAG-0002"]
            )
    elif condition == "dataset":
        for run in c:
            run["dataset"]["dataset_digest"] = "f" * 64
    elif condition == "dirty":
        c[0]["code"]["dirty"] = True
    result = cm.compare_runs(b, c, change_type="generation")
    a = result["analysis"]
    reason = {
        "corpus": "source_documents_changed",
        "repetitions": "insufficient_independent_repetitions",
        "contradiction": "experimental_declaration_contradiction",
        "limited": "anchor_revalidation_unverifiable_in_run_1",
        "population": "divergent_case_populations",
        "dataset": "dataset_identity_not_equivalent",
        "dirty": "dirty_or_unverified_code",
    }[condition]
    assert reason in a["conclusion"]["blocking_conditions"]
    assert_generation_suppressed(a, reason)
    if condition == "corpus":
        assert a["comparability"]["status"] == "INVALID"
        assert not a["regression_candidates"]
        assert all(not m["interpretation_eligibility"]["allowed"] for m in a["metrics"])
    elif condition == "limited":
        assert a["comparability"]["status"] == "UNVERIFIED"
        assert not a["comparability"]["anchor_revalidation"]["limited_available"]
    elif condition == "repetitions":
        # D.2 deliberately preserves retrieval/context eligibility at 1+1.
        assert selected_metric(a)["interpretation_eligibility"]["allowed"]
    validate_comparison(envelope(result))


def test_d19_candidates_remain_human_review_only():
    a = compare(evidence="h4")
    assert_positive(a)
    for candidate in a["regression_candidates"]:
        assert candidate["severity"] is None
        assert candidate["reviewer"] is None
        assert candidate["review_status"] == "pending"
        assert candidate["requires_human_review"] is True
        assert candidate["confirmed_regression"] is False
    assert a["conclusion"]["quality_approval"] is None
    assert a["conclusion"]["confirmed_regressions"] == []


def report():
    return envelope(cm.compare_runs(*sides(), change_type="generation"))


def test_contract_pinned_shape_and_enums():
    assert cm.COMPARISON_SCHEMA == SCHEMA
    assert cs.SCHEMA["title"] == SCHEMA
    assert cs.SCHEMA["properties"]["report_schema"] == {"const": SCHEMA}
    assert cs.TECHNICAL["properties"]["status"]["enum"] == [
        "VALID_CONTROLLED",
        "VALID_END_TO_END",
        "LIMITED",
        "INVALID",
        "UNVERIFIED",
    ]
    assert cs.TECHNICAL["properties"]["evaluator_compatibility"]["properties"][
        "status"
    ]["enum"] == ["verified_same_clean_commit", "unverified"]
    assert cs.ANALYSIS["properties"]["declared_change_type"]["enum"] == [
        "ingestion",
        "index",
        "retrieval",
        "prompt",
        "generation",
        "end_to_end",
    ]
    # Independent frozen full schema digest protects required/optional fields,
    # enums, closed objects and nested contracts, not just the example paths.
    assert (
        cm.digest(cs.SCHEMA)
        == "fe82e48e6db4c013a4833d8a4f97fea7d8236d4d6f916ecb5afed01318ad9b0f"
    )
    assert set(report()) == {
        "report_schema",
        "analysis_digest",
        "analysis",
        "comparison_id",
        "created_at",
    }
    validate_comparison(report())


def invalid_report(case):
    r = report()
    if case == "version":
        r["report_schema"] = "clarus.ai-evaluation.comparison/2"
    elif case == "required":
        del r["created_at"]
    elif case == "enum":
        r["analysis"]["declared_change_type"] = "unknown"
    elif case == "compatibility":
        r["analysis"]["comparability"]["evaluator_compatibility"]["status"] = (
            "verified_fingerprint"
        )
    elif case == "state":
        r["analysis"]["comparability"]["status"] = "UNIFORM"
    elif case == "direction":
        r["analysis"]["metrics"][0]["direction"] = "unknown"
    elif case == "field":
        r["analysis"]["comparability"]["evaluator_uniformity"] = copy.deepcopy(H4)
    elif case == "legacy":
        r["analysis"]["comparability"]["system_under_test"] = copy.deepcopy(LEGACY)
    elif case == "envelope":
        r["evaluator"] = copy.deepcopy(LEGACY)
    r["analysis_digest"] = r["comparison_id"] = cm.digest(r["analysis"])
    return r


@pytest.mark.parametrize(
    "case",
    [
        "version",
        "required",
        "enum",
        "compatibility",
        "state",
        "direction",
        "field",
        "legacy",
        "envelope",
    ],
)
def test_comparison_1_rejects_extensions(case):
    r = invalid_report(case)
    with pytest.raises(cm.ComparisonError):
        cs.validate(r)
    with pytest.raises(cm.ComparisonError):
        validate_comparison(r)


def test_writer_persisted_reader_and_cli(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path / "media"
    r = report()
    path = write_comparison(r, tmp_path / "writer.json")
    persisted = json.loads(path.read_bytes())
    assert persisted == r
    assert validate_comparison(persisted) == r
    # There is no standalone persisted comparison reader. Existing consumers use
    # json.loads + validate_comparison; do not create a new production reader.
    args = ["compare", "--change-type", "generation"]
    for label, runs in zip(("baseline", "candidate"), sides(), strict=True):
        for run in runs:
            p = tmp_path / (run["run_id"] + ".json")
            p.write_text(json.dumps(run))
            args.extend(["--" + label, str(p)])
    out, stdout = tmp_path / "cli.json", io.StringIO()
    call_command("evaluate_rag", *args, "--output", str(out), stdout=stdout)
    actual = json.loads(out.read_bytes())
    validate_comparison(actual)
    assert actual["analysis"] == r["analysis"]
    assert actual["analysis_digest"] == r["analysis_digest"]
    assert json.loads(stdout.getvalue()) == {
        "comparison_id": r["comparison_id"],
        "comparability": "VALID_CONTROLLED",
        "conclusion": "descriptive_only",
        "report": str(out.resolve()),
    }


def test_historical_writer_comparison_1_is_still_readable(tmp_path):
    # Produced by the actual historical writer/validator from Git blobs with
    # synthetic inputs, not an authentic historical experiment.
    script = """
import json, sys
from apps.documents.evaluation.comparison import compare_runs
from apps.documents.evaluation.comparison_io import envelope, validate_comparison
b, c = json.loads(sys.stdin.read())
r = envelope(compare_runs(b, c, change_type='generation'))
validate_comparison(r)
print(json.dumps(r))
"""
    package = tmp_path / "backend/apps/documents/evaluation"
    package.mkdir(parents=True)
    for parent in (package, *list(package.parents)[:3]):
        (parent / "__init__.py").touch()
    paths = [
        "backend/apps/documents/evaluation/" + p
        for p in (
            "comparison.py",
            "comparison_io.py",
            "comparison_schema.py",
            "digests.py",
        )
    ]
    sources = h.git_sources(h.PRODUCERS[1])
    for p in paths:
        (tmp_path / p).write_bytes(sources[p])
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-c",
            "import sys; sys.path.insert(0, sys.argv[1]);" + script,
            str(tmp_path / "backend"),
        ],
        input=json.dumps(sides()).encode(),
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    historical = json.loads(result.stdout)
    assert historical["report_schema"] == SCHEMA
    path = tmp_path / "historical.json"
    path.write_bytes(result.stdout)
    before = path.read_bytes()
    assert validate_comparison(json.loads(before)) == historical
    assert path.read_bytes() == before
    assert historical["analysis"]["comparability"]["status"] == "VALID_CONTROLLED"
