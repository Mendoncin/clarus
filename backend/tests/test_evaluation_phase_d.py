"""Offline adversarial D-01–D-40 and isolated in-memory mutation checks."""

import copy
import importlib
import inspect
import io
import json
import subprocess
import sys
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

import pytest
from apps.documents.evaluation import comparison as cm
from apps.documents.evaluation.comparison_io import (
    envelope,
    load_run,
    load_sides,
    validate_comparison,
    write_comparison,
)
from django.core.management import call_command
from django.core.management.base import CommandError

# These fixtures produce the actual, unchanged Phase-C runner contract with
# synthetic corpus and fake provider/DB adapters. They perform no paid calls.
from .test_evaluation_phase_c import corpus as corpus  # noqa: F401
from .test_evaluation_phase_c import fake_index as fake_index  # noqa: F401
from .test_evaluation_phase_c import fake_run as fake_run  # noqa: F401
from .test_evaluation_phase_c import options as options  # noqa: F401


def metric(value, **kwargs):
    return {"value": value, "status": "computed", "reason": None, **kwargs}


def run(rid="baseline", *, value=1, status="complete", split="dev"):
    numerator, denominator = Fraction(str(value)).as_integer_ratio()
    pipeline = {f: None for fields in cm.GROUP_FIELDS.values() for f in fields}
    pipeline.update(
        top_k=5,
        min_score=0.3,
        max_context_chars=8000,
        diagnostic_limit=20,
        generation_model_configured="synthetic-model",
        assistant_prompt_digests={"assistant": "a" * 64},
        grounding_instructions_digest="b" * 64,
        grounding_reminder_digest="c" * 64,
        max_output_tokens=1024,
        concurrency=1,
        embedding_batch_size=96,
        generation_timeout=60,
    )
    document = {
        "document_key": "synthetic",
        "sha256": "a" * 64,
        "processed_text_sha256": "b" * 64,
    }
    return {
        "report_schema": cm.RUN_SCHEMA,
        "run_id": rid,
        "status": status,
        "operation": "run",
        "code": {"commit": "c" * 40, "dirty": False},
        "dataset": {
            "dataset_id": "synthetic",
            "dataset_version": "2.0.0",
            "dataset_digest": "d" * 64,
        },
        "corpus": {"corpus_digest": "e" * 64, "documents": [document]},
        "index": {
            "chunker_digest": "f" * 64,
            "embedding_model": "embedding",
            "embedding_dimensions": 1536,
            "chunk_texts_digest": "a" * 64,
            "files": {
                "synthetic": {
                    k: document[k] for k in ("sha256", "processed_text_sha256")
                }
            },
        },
        "pipeline": pipeline,
        "selection": {"split": split, "selected": 1, "selected_case_ids": ["RAG-0001"]},
        "validation": {"valid": True, "anchors_verified": 12},
        "cases": [
            {
                "case_id": "RAG-0001",
                "case_digest": "b" * 64,
                "outcome": "evaluated",
                "attempts": [],
                "latency_seconds": 1.0,
                "evaluation": {
                    "retrieval": {
                        "metrics": {
                            "hit_at_5": metric(
                                bool(value), numerator=int(bool(value)), denominator=1
                            ),
                            "required_coverage_at_ctx": metric(
                                value, numerator=numerator, denominator=denominator
                            ),
                            "full_coverage_at_ctx": metric(
                                value == 1, numerator=numerator, denominator=denominator
                            ),
                            "mrr_at_20": metric(value),
                            "selection_loss": metric(
                                int(value), numerator=int(value), denominator=1
                            ),
                        }
                    },
                    "sources": {
                        "doc_precision": metric(
                            value, numerator=numerator, denominator=denominator
                        ),
                        "traceability": metric(True),
                    },
                    "groundedness": {
                        "semantic_groundedness": {
                            "value": None,
                            "status": "human_review_pending",
                        },
                        "required_facts": [
                            {
                                "fact_id": "F1",
                                "literal_check": metric(
                                    True, matches=["DO-NOT-EXPORT"]
                                ),
                            }
                        ],
                    },
                    "answerability": {
                        "system_abstention_status": metric(False),
                        "semantic_behavior": {
                            "value": None,
                            "status": "human_review_pending",
                        },
                    },
                },
            }
        ],
    }


def analysis(b=None, c=None, **kwargs):
    return cm.compare_runs(
        b or [run()],
        c or [run("candidate")],
        change_type=kwargs.pop("change_type", "retrieval"),
        **kwargs,
    )["analysis"]


def selected_metric(a, name="hit_at_5"):
    return next(m for m in a["metrics"] if m["metric"] == name)


def mutate_document(r, field, value):
    r["corpus"]["documents"][0][field] = value
    r["index"]["files"]["synthetic"][field] = value


def repetitions(prefix, count=3, **kwargs):
    return [run(f"{prefix}-{i}", **kwargs) for i in range(count)]


def remove_case(r):
    r["cases"] = []
    r["selection"].update(selected=0, selected_case_ids=[])


def test_D01_identical_zero_no_confirmed_regression():
    a = analysis()
    assert a["comparability"]["status"] == "UNVERIFIED"
    assert selected_metric(a)["delta"] == 0
    assert a["conclusion"]["confirmed_regressions"] == []
    assert not a["regression_candidates"]


def test_D02_source_hashes_invalid():
    c = run("candidate")
    mutate_document(c, "sha256", "f" * 64)
    a = analysis(c=[c])
    assert a["comparability"]["status"] == "INVALID"
    assert a["comparability"]["source_identity"]["divergent_documents"] == ["synthetic"]


def test_D03_global_digest_is_not_source_identity():
    c = run("candidate")
    c["corpus"]["corpus_digest"] = "f" * 64
    c["index"]["variant_digest"] = "d" * 64
    a = analysis(c=[c])
    assert a["comparability"]["status"] == "UNVERIFIED"


def test_D04_run1_cannot_certify_limited_from_invented_attestation():
    c = run("candidate")
    mutate_document(c, "processed_text_sha256", "f" * 64)
    c["anchor_revalidation"] = {"verified": True, "anchors": [{"valid": True}]}
    a = analysis(c=[c], change_type="ingestion")
    assert a["comparability"]["status"] == "UNVERIFIED"
    assert not a["comparability"]["anchor_revalidation"]["limited_available"]


@pytest.mark.parametrize(
    "extra",
    [{}, {"anchors_verified": 12}, {"spans": [{"start": 1, "end": 8}]}],
    ids=["D05-no-proof", "D06-count", "D07-length"],
)
def test_D05_D07_processed_evidence_insufficient(extra):
    c = run("candidate")
    mutate_document(c, "processed_text_sha256", "f" * 64)
    c["validation"].update(extra)
    a = analysis(c=[c], change_type="ingestion")
    assert a["comparability"]["status"] == "UNVERIFIED"
    assert a["conclusion"]["status"] == "inconclusive"


@pytest.mark.parametrize(
    "field", ["chunker_digest", "embedding_model"], ids=["D08", "D09"]
)
def test_D08_D09_index_changes_are_legitimate(field):
    c = run("candidate")
    c["index"][field] = "b" * 64 if field == "chunker_digest" else "changed"
    a = analysis(c=[c], change_type="index")
    assert a["comparability"]["status"] == "VALID_CONTROLLED"
    assert a["comparability"]["changed_groups"] == ["index"]


def test_D10_digest_mismatch_excludes_pair():
    c = run("candidate")
    c["cases"][0]["case_digest"] = "f" * 64
    a = analysis(c=[c])
    assert a["populations"]["digest_divergent"] == ["RAG-0001"]
    assert selected_metric(a)["case_count"] == 0


def test_D11_D12_divergent_population_common_descriptive():
    c = run("candidate", value=0)
    row = copy.deepcopy(c["cases"][0])
    row["case_id"] = "RAG-0002"
    c["cases"].append(row)
    c["selection"].update(selected=2, selected_case_ids=["RAG-0001", "RAG-0002"])
    a = analysis(c=[c])
    assert a["conclusion"]["status"] == "inconclusive"
    assert "divergent_case_populations" in a["conclusion"]["blocking_conditions"]
    assert selected_metric(a)["delta"] == -1
    assert selected_metric(a)["population"] == ["RAG-0001"]


@pytest.mark.parametrize("status", ["incomplete", "aborted"], ids=["D13", "D14"])
def test_D13_D14_excluded_runs_visible(status):
    a = analysis(b=[run(), run("excluded", status=status)])
    assert a["runs"]["baseline"]["effective_repetitions"] == 1
    assert a["runs"]["baseline"]["excluded"] == [
        {"run_id": "excluded", "reason": "status_" + status}
    ]
    assert len(a["runs"]["baseline"]["received"]) == 2


def test_D15_duplicate_run_id_cannot_inflate_sample():
    a = analysis(b=[run(), run()])
    assert a["repetitions"]["baseline"] == 1
    assert a["runs"]["baseline"]["excluded"][0]["reason"] == "duplicate_run_id"
    conflicting = run()
    conflicting["cases"][0]["latency_seconds"] = 2
    with pytest.raises(cm.ComparisonError):
        analysis(b=[run(), conflicting])


def test_D16_retries_not_repetitions():
    b = run()
    b["cases"][0]["attempts"] = [
        {"number": i, "outcome": "evaluated"} for i in range(3)
    ]
    a = analysis(b=[b], change_type="generation")
    assert a["repetitions"]["baseline"] == 1
    assert (
        "insufficient_independent_repetitions" in a["conclusion"]["blocking_conditions"]
    )


def test_D17_generation_3_plus_3_eligible():
    a = analysis(b=repetitions("b"), c=repetitions("c"), change_type="generation")
    assert a["repetitions"] == {
        "required_per_side": 3,
        "baseline": 3,
        "candidate": 3,
        "retries_counted": False,
    }
    assert (
        "insufficient_independent_repetitions"
        not in a["conclusion"]["blocking_conditions"]
    )


def test_D18_generation_2_plus_3_insufficient():
    a = analysis(b=repetitions("b", 2), c=repetitions("c"), change_type="generation")
    assert (
        "insufficient_independent_repetitions" in a["conclusion"]["blocking_conditions"]
    )


def test_D19_contradiction_remains_with_six_runs():
    c = repetitions("c")
    for r in c:
        r["pipeline"]["generation_model_configured"] = "different"
    a = analysis(b=repetitions("b"), c=c)
    assert a["comparability"]["contradictions"]
    assert a["repetitions"]["required_per_side"] == 3
    assert a["conclusion"]["status"] == "inconclusive"


def test_D20_retrieval_only_noncausal_generation():
    c = run("candidate")
    c["cases"][0]["evaluation"]["answerability"]["undue_refusal"] = metric(True)
    b = run()
    b["cases"][0]["evaluation"]["answerability"]["undue_refusal"] = metric(False)
    a = analysis(b=[b], c=[c])
    assert (
        selected_metric(a, "undue_refusal")["interpretation"]
        == "noncausal_observation_only"
    )
    assert not any(
        r["dimension"] == "answerability" for r in a["regression_candidates"]
    )


def test_D21_no_compensation_between_dimensions():
    b, c = run(value=0), run("candidate", value=1)
    c["pipeline"]["top_k"] = 6
    b["cases"][0]["evaluation"]["retrieval"]["metrics"]["full_coverage_at_ctx"] = (
        metric(True)
    )
    c["cases"][0]["evaluation"]["retrieval"]["metrics"]["full_coverage_at_ctx"] = (
        metric(False)
    )
    a = analysis(b=[b], c=[c])
    assert selected_metric(a)["direction"] == "favorable"
    assert selected_metric(a, "full_coverage_at_ctx")["direction"] == "unfavorable"
    assert a["regression_candidates"] and a["improvements"]
    assert "score" not in a


@pytest.mark.parametrize(
    "values",
    [(0.2, 0.4, 0.6), (0.01, 0.02, 0.03)],
    ids=["D22-overlap", "D23-no-overlap"],
)
def test_D22_D23_ranges_not_statistics(values):
    b = [run(f"b-{i}", value=v) for i, v in enumerate((0.3, 0.5, 0.7))]
    c = [run(f"c-{i}", value=v) for i, v in enumerate(values)]
    a = analysis(b=b, c=c, change_type="generation")
    m = selected_metric(a, "mrr_at_20")
    assert m["candidate"]["values"] == list(values)
    assert m["candidate"]["min"] == min(values)
    assert m["candidate"]["max"] == max(values)
    assert a["conclusion"]["confidence"] == "descriptive_only_no_statistical_claim"
    assert a["conclusion"]["confirmed_regressions"] == []


def test_D24_doc_precision_denominators():
    c = run("candidate")
    c["cases"][0]["evaluation"]["sources"]["doc_precision"] = metric(
        0.5, numerator=1, denominator=2
    )
    m = selected_metric(analysis(c=[c]), "doc_precision")
    assert m["delta"] is None and m["excluded_cases"]


def test_D25_na_not_zero():
    c = run("candidate", value=0)
    c["cases"][0]["evaluation"]["retrieval"]["metrics"]["hit_at_5"] = {
        "value": None,
        "status": "not_applicable",
    }
    a = analysis(c=[c])
    assert selected_metric(a)["delta"] is None
    assert selected_metric(a, "mrr_at_20")["delta"] == -1
    assert (
        selected_metric(a)["excluded_cases"][0]["reasons"][0]["reason"]
        == "not_applicable"
    )


def test_D26_infrastructure_not_model_regression():
    c = run("candidate")
    c["cases"][0].update(outcome="infra_timeout", evaluation={})
    a = analysis(c=[c])
    assert selected_metric(a)["delta"] is None
    assert all(r["dimension"] == "operation" for r in a["regression_candidates"])
    assert a["conclusion"]["status"] == "inconclusive"


def test_D27_new_isolation_in_aborted_attempt_visible():
    c = run("candidate", status="aborted")
    c["cases"][0]["attempts"] = [
        {
            "outcome": "isolation_violated",
            "incidents": [
                {"type": "cross_tenant", "reference": "SECRET", "evidence": "SECRET"}
            ],
        }
    ]
    a = analysis(c=[c])
    assert a["isolation_incidents"][0]["code"] == "cross_tenant"
    assert a["isolation_incidents"][0]["new_on_candidate"]
    assert a["isolation_incidents"][0]["requires_human_review"]
    assert not a["isolation_incidents"][0]["in_selected_population"]
    assert not a["regression_candidates"]
    assert "SECRET" not in json.dumps(a)


def test_D28_no_automatic_severity():
    c = run("candidate", value=0)
    c["pipeline"]["top_k"] = 6
    a = analysis(c=[c])
    assert a["regression_candidates"]
    assert all(
        r["severity"] is None
        and r["reviewer"] is None
        and not r["confirmed_regression"]
        for r in a["regression_candidates"]
    )


def test_D29_dirty_inconclusive():
    c = run("candidate")
    c["code"]["dirty"] = True
    a = analysis(c=[c])
    assert a["conclusion"]["status"] == "inconclusive"
    assert selected_metric(a)["delta"] == 0


def test_D30_different_commits_unverified_not_invalid():
    c = run("candidate")
    c["code"]["commit"] = "f" * 40
    a = analysis(c=[c])
    assert a["comparability"]["status"] == "UNVERIFIED"
    assert (
        "evaluator_compatibility_unverified" in a["conclusion"]["blocking_conditions"]
    )
    assert selected_metric(a)["delta"] == 0


def test_D31_absent_evaluator_contract_cannot_be_fabricated():
    c = run("candidate")
    c["code"]["commit"] = "f" * 40
    c["evaluator"] = {"compatible": True, "version": "1", "digest": "c" * 64}
    a = analysis(c=[c])
    assert a["comparability"]["status"] != "INVALID"
    assert a["comparability"]["evaluator_compatibility"]["status"] == "unverified"
    # Positive evidence currently available: equal, clean recorded commit.
    assert (
        analysis()["comparability"]["evaluator_compatibility"]["status"]
        == "verified_same_clean_commit"
    )


def test_D32_default_dev_excludes_holdout():
    a = analysis(b=[run(), run("holdout", split="holdout")])
    assert a["split"] == "dev" and a["repetitions"]["baseline"] == 1


def test_D33_holdout_explicit_purpose_and_warning():
    with pytest.raises(cm.ComparisonError):
        analysis(split="holdout")
    a = analysis(
        b=[run(split="holdout")],
        c=[run("candidate", split="holdout")],
        split="holdout",
        purpose="audit",
    )
    assert a["purpose"] == "audit"
    assert any("Five holdout" in s for s in a["limitations"])


def test_D34_no_raw_content_export():
    c = run("candidate", value=0)
    secret = "DO-NOT-EXPORT"
    c.update(question=secret, prompt=secret, headers={"authorization": secret})
    c["corpus"]["documents"][0].update(path=secret, canary={"text": secret})
    c["cases"][0].update(
        question=secret,
        response={"answer": secret},
        effective_context=[{"text": secret}],
    )
    a = analysis(c=[c])
    assert secret not in json.dumps(a)
    assert "question" not in json.dumps(a)


@pytest.mark.parametrize(
    "data",
    [
        "{",
        '{"a": 1, "a": 2}',
        '{"x": NaN}',
        '{"x": 1e999}',
        "[]",
        '{"report_schema":"wrong"}',
    ],
)
def test_D35_malformed_and_incompatible_json(tmp_path, data):
    p = tmp_path / "bad.json"
    p.write_text(data)
    with pytest.raises(cm.ComparisonError):
        load_run(p)


def test_D36_same_run_both_sides_documented():
    a = analysis(b=[run()], c=[run()])
    assert a["runs"]["shared_run_ids"] == ["baseline"]
    assert a["conclusion"]["status"] == "inconclusive"


def test_D37_order_deterministic_and_inputs_immutable():
    b, c = repetitions("b"), repetitions("c")
    before = copy.deepcopy((b, c))
    first = cm.compare_runs(b, c, change_type="generation")
    second = cm.compare_runs(
        list(reversed(b)), list(reversed(c)), change_type="generation"
    )
    reordered = json.loads(json.dumps(c, sort_keys=True))
    assert first == second == cm.compare_runs(b, reordered, change_type="generation")
    assert (b, c) == before


def test_D38_pure_import_without_django_runner_database():
    script = """
import sys
class Block:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith(("django", "openai", "psycopg")) or fullname.endswith((".runner", ".rag")):
            raise AssertionError(fullname)
sys.meta_path.insert(0, Block())
from apps.documents.evaluation.comparison import compare_runs
from apps.documents.evaluation.comparison_io import load_run
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_D39_output_input_and_existing_paths_forbidden(tmp_path):
    p = tmp_path / "input.json"
    p.write_text("preserve")
    report = envelope(
        cm.compare_runs([run()], [run("candidate")], change_type="retrieval")
    )
    with pytest.raises(cm.ComparisonError):
        write_comparison(report, p, inputs=[p])
    with pytest.raises(cm.ComparisonError):
        write_comparison(report, p)
    assert p.read_text() == "preserve"


def test_D40_no_phase_e_side_effects():
    a = analysis(c=[run("candidate", value=0)])
    assert a["conclusion"]["quality_approval"] is None
    source = inspect.getsource(cm)
    for forbidden in ("subprocess", "OpenAI(", "django.db", "ledger", "git commit"):
        assert forbidden not in source


def test_real_phase_c_contract(fake_run, options):
    from apps.documents.evaluation.runner import execute

    report, path = execute(options)
    report = load_run(path)
    assert report["status"] == "complete"
    cm.validate_run(report)
    candidate = copy.deepcopy(report)
    candidate["run_id"] = "separate-synthetic-copy"
    a = analysis(b=[report], c=[candidate])
    assert a["comparability"]["source_identity"]["verified_identical"]
    assert selected_metric(a, "required_coverage_at_ctx")["case_count"] > 0
    assert a["comparability"]["anchor_revalidation"]["status"] == "unverified"
    assert a["conclusion"]["status"] == "inconclusive"  # actual dirty tree
    encoded = json.dumps(a)
    for row in report["cases"]:
        assert row["response"]["answer"] not in encoded
    validate_comparison(
        envelope(cm.compare_runs([report], [candidate], change_type="retrieval"))
    )


def test_initial_checkpoint_accepted_but_not_eligible():
    partial = {
        "report_schema": cm.RUN_SCHEMA,
        "run_id": "early",
        "status": "incomplete",
        "termination": "initializing",
    }
    a = analysis(b=[partial])
    assert a["runs"]["baseline"]["effective_repetitions"] == 0


def test_all_split_unverifiable_without_dataset_lookup():
    a = analysis(b=[run(split="all")])
    assert (
        a["runs"]["baseline"]["excluded"][0]["reason"] == "split_membership_unverified"
    )


def test_metric_population_fixed_across_repetitions():
    b, c = repetitions("b"), repetitions("c")
    c[1]["cases"][0]["evaluation"]["retrieval"]["metrics"]["hit_at_5"] = {
        "value": None,
        "status": "inconclusive",
    }
    a = analysis(b=b, c=c, change_type="generation")
    m = selected_metric(a)
    assert m["case_count"] == 0 and m["baseline"]["mean"] is None
    assert selected_metric(a, "mrr_at_20")["case_count"] == 1


def test_missing_source_hashes_never_equivalent():
    c = run("candidate")
    del c["corpus"]["documents"][0]["sha256"]
    a = analysis(c=[c])
    assert a["comparability"]["status"] == "UNVERIFIED"
    assert not a["comparability"]["source_identity"]["verified_identical"]


def test_inconsistent_index_hashes_rejected():
    c = run("candidate")
    c["index"]["files"]["synthetic"]["sha256"] = "f" * 64
    with pytest.raises(cm.ComparisonError):
        analysis(c=[c])


@pytest.mark.parametrize("mutation", ["schema", "identity", "severity", "approval"])
def test_comparison_contract_rejects_tampering(mutation):
    c = run("candidate", value=0)
    c["pipeline"]["top_k"] = 6
    report = envelope(cm.compare_runs([run()], [c], change_type="retrieval"))
    if mutation == "schema":
        report["report_schema"] = "wrong"
    elif mutation == "identity":
        report["analysis_digest"] = "f" * 64
    elif mutation == "severity":
        report["analysis"]["regression_candidates"][0]["severity"] = "blocking"
    else:
        report["analysis"]["conclusion"]["quality_approval"] = True
    if mutation in {"severity", "approval"}:
        report["analysis_digest"] = report["comparison_id"] = cm.digest(
            report["analysis"]
        )
    with pytest.raises(cm.ComparisonError):
        validate_comparison(report)


def test_cli_comparison_offline(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path / "media"
    b, c, out = (tmp_path / name for name in ("b.json", "c.json", "comparison.json"))
    b.write_text(json.dumps(run()))
    c.write_text(json.dumps(run("candidate")))
    stdout = io.StringIO()
    with patch(
        "apps.documents.evaluation.runner.execute",
        side_effect=AssertionError("runner forbidden"),
    ):
        call_command(
            "evaluate_rag",
            "compare",
            "--baseline",
            str(b),
            "--candidate",
            str(c),
            "--change-type",
            "retrieval",
            "--output",
            str(out),
            stdout=stdout,
        )
    report = json.loads(out.read_text())
    assert report["analysis"]["split"] == "dev"
    validate_comparison(report)
    assert "UNVERIFIED" in stdout.getvalue()


@pytest.mark.parametrize(
    "extra",
    [[], ["--split", "holdout"], ["--split", "all"], ["--change-type", "retrieval"]],
)
def test_cli_missing_inputs_or_holdout_refused(extra):
    with pytest.raises(CommandError):
        call_command("evaluate_rag", "compare", *extra, stdout=io.StringIO())


def test_repeated_paths_and_size_limit(tmp_path, monkeypatch):
    p = tmp_path / "run.json"
    p.write_text(json.dumps(run()))
    with pytest.raises(cm.ComparisonError):
        load_sides([p], [p])
    module = importlib.import_module("apps.documents.evaluation.comparison_io")
    monkeypatch.setattr(module, "MAX_RUN_BYTES", 32)
    with pytest.raises(cm.ComparisonError):
        load_run(p)


def test_atomic_output_no_partial_on_failure(tmp_path, monkeypatch):
    module = importlib.import_module("apps.documents.evaluation.comparison_io")
    report = envelope(
        cm.compare_runs([run()], [run("candidate")], change_type="retrieval")
    )
    target = tmp_path / "new.json"
    monkeypatch.setattr(module.os, "link", lambda *a: (_ for _ in ()).throw(OSError()))
    with pytest.raises(cm.ComparisonError):
        write_comparison(report, target)
    assert not target.exists()
    assert not list(tmp_path.glob(".rag-comparison-*"))


@pytest.mark.parametrize("part", ["media", "public", "staticfiles", "wwwroot"])
def test_public_output_refused(tmp_path, part):
    report = envelope(
        cm.compare_runs([run()], [run("candidate")], change_type="retrieval")
    )
    with pytest.raises(cm.ComparisonError):
        write_comparison(report, tmp_path / part / "comparison.json")


def test_operation_tokens_do_not_turn_attempts_into_repetitions():
    b, c = run(), run("candidate")
    b["cases"][0]["attempts"] = [
        {"provider_calls": [{"estimated": 10, "observed": {"total_tokens": 8}}]},
        {"provider_calls": [{"estimated": 12, "observed": None}]},
    ]
    c["cases"][0]["attempts"] = [
        {"provider_calls": [{"estimated": 30, "observed": {"total_tokens": 20}}]}
    ]
    a = analysis(b=[b], c=[c])
    assert selected_metric(a, "observed_total_tokens")["delta"] is None
    assert selected_metric(a, "estimated_tokens")["delta"] == 8
    assert a["repetitions"]["baseline"] == 1


MUTATIONS = {
    "M1": (
        "different_sources = bool(sources) and all(s is not None for s in sources) and any(s != sources[0] for s in sources)",
        'different_sources = len({r.get("corpus", {}).get("corpus_digest") for r in runs}) > 1',
    ),
    "M2": ('(c["case_id"], c["case_digest"])', '(c["case_id"], "0" * 64)'),
    "M3": (
        "eligible.append(run)",
        'eligible.extend([run] * max(1, max(len(c.get("attempts", [])) for c in run.get("cases", []))))',
    ),
    "M4": (
        'if run["status"] != "complete":',
        'if run["status"] not in {"complete", "incomplete"}:',
    ),
    "M5": ('if not population["fixed_population"]:', "if False:"),
    "M6": (
        'blockers.append("anchor_revalidation_unverifiable_in_run_1")',
        "pass  # mutant accepts counts",
    ),
    "M7": ('r.get("code", {}).get("dirty")', "False"),
    "M8": ('"severity": None,', '"severity": "blocking",'),
    "M9": (
        '"confidence": "descriptive_only_no_statistical_claim"',
        '"confidence": "statistically_significant"',
    ),
    "M10": (
        '"limitations": limitations}',
        '"limitations": limitations, "raw": candidate}',
    ),
}


@pytest.mark.parametrize("mutation", list(MUTATIONS))
def test_mutations_killed_in_memory(mutation):
    # No mutation is written to disk. Each module namespace is discarded.
    import ast

    source = ast.unparse(ast.parse(inspect.getsource(cm)))
    old, new = MUTATIONS[mutation]
    if mutation in {"M1", "M2", "M3", "M6", "M7"}:
        old = ast.unparse(ast.parse(old))
    elif mutation in {"M4", "M5"}:
        old = ast.unparse(ast.parse(old + "\n    pass")).split("\n")[0]
    # AST unparse normalizes whitespace and quotes for formatting independence.
    if mutation in {"M8", "M9"}:
        old, new = old.replace('"', "'"), new.replace('"', "'")
    if mutation == "M10":
        old, new = (
            "'limitations': limitations}",
            "'limitations': limitations, 'raw': candidate}",
        )
    assert old in source
    namespace = dict(cm.__dict__)
    exec(
        compile(source.replace(old, new), "<isolated-phase-d-mutant>", "exec"),
        namespace,
    )
    b, c = [run()], [run("candidate")]
    kind = "retrieval"
    if mutation == "M1":
        c[0]["corpus"]["corpus_digest"] = "f" * 64
    elif mutation == "M2":
        c[0]["cases"][0]["case_digest"] = "f" * 64
    elif mutation == "M3":
        b[0]["cases"][0]["attempts"] = [{"outcome": "evaluated"}] * 3
    elif mutation == "M4":
        b[0]["status"] = "incomplete"
    elif mutation == "M5":
        row = copy.deepcopy(c[0]["cases"][0])
        row["case_id"] = "RAG-0002"
        c[0]["cases"].append(row)
        c[0]["selection"].update(selected=2, selected_case_ids=["RAG-0001", "RAG-0002"])
        c[0]["pipeline"]["top_k"] = 6
    elif mutation == "M6":
        mutate_document(c[0], "processed_text_sha256", "f" * 64)
        kind = "ingestion"
    elif mutation == "M7":
        c[0]["code"]["dirty"] = True
        c[0]["pipeline"]["top_k"] = 6
    elif mutation in {"M8", "M9"}:
        c[0]["pipeline"]["top_k"] = 6
        c[0]["cases"][0]["evaluation"]["retrieval"]["metrics"]["hit_at_5"] = metric(
            False
        )
    elif mutation == "M10":
        c[0]["cases"][0]["response"] = {"answer": "DO-NOT-EXPORT"}
    a = namespace["compare_runs"](b, c, change_type=kind)["analysis"]

    def invariant():
        if mutation == "M1":
            assert a["comparability"]["status"] != "INVALID"
        elif mutation == "M2":
            assert selected_metric(a)["case_count"] == 0
        elif mutation == "M3":
            assert a["repetitions"]["baseline"] == 1
        elif mutation == "M4":
            assert a["repetitions"]["baseline"] == 0
        elif mutation == "M5":
            assert (
                "divergent_case_populations" in a["conclusion"]["blocking_conditions"]
            )
        elif mutation == "M6":
            assert a["comparability"]["status"] == "UNVERIFIED"
        elif mutation == "M7":
            assert a["conclusion"]["status"] == "inconclusive"
        elif mutation == "M8":
            assert all(r["severity"] is None for r in a["regression_candidates"])
        elif mutation == "M9":
            assert (
                a["conclusion"]["confidence"] == "descriptive_only_no_statistical_claim"
            )
        else:
            assert "DO-NOT-EXPORT" not in json.dumps(a)

    with pytest.raises(AssertionError):
        invariant()


@pytest.mark.parametrize(
    "field,value",
    [
        ("top_k", {}),
        ("max_output_tokens", True),
        ("min_score", "SECRET"),
        ("assistant_prompt_digests", []),
        ("grounding_instructions_digest", "oops"),
    ],
)
def test_invalid_configuration_types_rejected(field, value):
    c = run("candidate")
    c["pipeline"][field] = value
    with pytest.raises(cm.ComparisonError):
        analysis(c=[c])


def test_closed_schema_checks_nested_statistics_and_raw_fields():
    for change in ("stats", "raw", "timestamp"):
        report = envelope(
            cm.compare_runs([run()], [run("candidate")], change_type="retrieval")
        )
        if change == "stats":
            report["analysis"]["metrics"][0]["baseline"]["values"] = ["SECRET"]
        elif change == "raw":
            report["analysis"]["question"] = "SECRET"
        else:
            report["created_at"] = "yesterday"
        report["analysis_digest"] = report["comparison_id"] = cm.digest(
            report["analysis"]
        )
        with pytest.raises(cm.ComparisonError):
            validate_comparison(report)


def test_controlled_requires_exactly_one_demonstrated_group_change():
    c = run("candidate")
    c["pipeline"]["top_k"] = 6
    a = analysis(c=[c])
    assert a["comparability"]["status"] == "VALID_CONTROLLED"
    assert a["conclusion"]["status"] == "descriptive_only"
    assert analysis()["comparability"]["status"] == "UNVERIFIED"


def test_end_to_end_is_noncausal_and_requires_generation_repetitions():
    c = repetitions("c")
    for r in c:
        r["pipeline"].update(top_k=6, max_output_tokens=2048)
    a = analysis(b=repetitions("b"), c=c, change_type="end_to_end")
    assert a["comparability"]["status"] == "VALID_END_TO_END"
    assert not a["comparability"]["contradictions"]
    assert a["repetitions"]["required_per_side"] == 3


def test_fixed_population_inconsistent_within_side_blocks_conclusion():
    c = repetitions("c")
    c[0]["pipeline"]["top_k"] = 6
    a = analysis(b=repetitions("b"), c=c)
    assert (
        "inconsistent_configuration_within_side"
        in a["conclusion"]["blocking_conditions"]
    )


def test_shared_run_only_counts_once_across_sides():
    a = analysis(b=[run()], c=[run()])
    assert a["repetitions"]["baseline"] + a["repetitions"]["candidate"] == 1
    assert (
        a["runs"]["candidate"]["excluded"][0]["reason"]
        == "shared_with_baseline_not_independent"
    )


def test_atomic_existing_destination_race_preserves_other_file(tmp_path, monkeypatch):
    module = importlib.import_module("apps.documents.evaluation.comparison_io")
    target = tmp_path / "race.json"
    original = module.os.link

    def racing_link(source, destination):
        target.write_text("other-writer")
        return original(source, destination)

    monkeypatch.setattr(module.os, "link", racing_link)
    with pytest.raises(cm.ComparisonError):
        write_comparison(
            envelope(
                cm.compare_runs([run()], [run("candidate")], change_type="retrieval")
            ),
            target,
        )
    assert target.read_text() == "other-writer"
    assert not list(tmp_path.glob(".rag-comparison-*"))


def test_report_validation_rejects_extreme_numbers_and_inconsistent_ids(tmp_path):
    r = run()
    r["cases"][0]["latency_seconds"] = 10**400
    p = tmp_path / "huge-number.json"
    p.write_text(json.dumps(r))
    with pytest.raises(cm.ComparisonError):
        load_run(p)
    r = run()
    r["selection"]["selected_case_ids"] = ["RAG-0002"]
    with pytest.raises(cm.ComparisonError):
        cm.validate_run(r)


def test_preflight_isolation_incident_without_case():
    c = {
        "report_schema": cm.RUN_SCHEMA,
        "run_id": "preflight",
        "status": "aborted",
        "operation_error": {
            "outcome": "isolation_violated",
            "incident": {"type": "foreign_assistant_metadata", "reference": "SECRET"},
        },
    }
    a = analysis(c=[c])
    assert a["isolation_incidents"][0]["case_id"] is None
    assert a["isolation_incidents"][0]["code"] == "foreign_assistant_metadata"
    validate_comparison(
        envelope(cm.compare_runs([run()], [c], change_type="retrieval"))
    )


def test_index_incident_is_not_mislabeled_as_isolation():
    c = run("candidate", status="aborted")
    c["cases"][0].update(
        outcome="index_integrity", incidents=[{"type": "chunk_changed"}]
    )
    assert not analysis(c=[c])["isolation_incidents"]


def test_dirty_excluded_run_still_blocks_quality_conclusion():
    c = run("candidate")
    c["pipeline"]["top_k"] = 6
    extra = run("excluded", status="incomplete")
    extra["code"]["dirty"] = True
    a = analysis(b=[run(), extra], c=[c])
    assert a["repetitions"]["baseline"] == 1
    assert a["conclusion"]["status"] == "inconclusive"
    assert "received_run_has_dirty_code" in a["conclusion"]["blocking_conditions"]
