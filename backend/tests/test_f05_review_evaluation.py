"""Review R3/R4 decision tests; artificial arithmetic, never certification data."""

import copy
import json
import unicodedata
from datetime import datetime

import pytest
from apps.conversations.knowledge_gap_configuration import policy_digest
from apps.conversations.knowledge_gap_domains import CATEGORIES, DomainPolicy
from apps.conversations.knowledge_gap_evaluation import (
    corpus_digest,
    evaluate,
    validate_corpus,
)
from django.core.management import call_command
from django.core.management.base import CommandError

from .f05_fixtures import numerical_gate_corpus
from .f05_pilot import build_pilot


def structural_decision_fixture():
    """Models input STRUCTURE only; all refs explicitly fake unit-test URNs.

    Never run as a real certification or attach to a registry. Actual tests
    intentionally leave one required gate failing; no real attestation exists.
    """
    corpus = numerical_gate_corpus()
    corpus["kind"] = "independent_certification"
    corpus["provenance"].update(
        authorship="independent_human",
        source="UNIT-TEST STRUCTURAL SIMULATION ONLY; no human review occurred",
    )
    corpus["domain"].update(
        nature="reviewed_institutional", institution_id=999001, assistant_id=999002
    )
    d = corpus["domain"]
    policy = DomainPolicy(
        d["institution_id"],
        d["assistant_id"],
        tuple(d["subjects"]),
        tuple(CATEGORIES),
        datetime.fromisoformat(d["effective_from"]),
        policy_revision=d["policy_revision"],
    )
    corpus["policy_digest"] = policy_digest(policy)
    corpus["human_review"] = {
        k: f"urn:test:NOT-A-REAL-ATTESTATION:{k}" for k in corpus["human_review"]
    }
    return corpus


def seal(corpus):
    corpus["corpus_digest"] = corpus_digest(corpus)
    corpus["approval"].update(
        approver_reference="urn:test:NOT-AN-APPROVER",
        evidence_reference="urn:test:NOT-INDEPENDENT-EVIDENCE",
        approved_corpus_digest=corpus["corpus_digest"],
        approved_classifier_digest=corpus["classifier_digest"],
        approved_policy_digest=corpus["policy_digest"],
    )


def assert_numerical_criteria_except_kappa(report):
    assert all(row["precision_gate"] == "PASS" for row in report["categories"].values())
    assert all(
        report["strata"][s]["gate"] == "PASS" for s in ("sensitive", "ambiguous")
    )
    assert report["insufficient_categories"] == report["failing_categories"] == []
    assert report["approval_metadata_status"].startswith("STRUCTURE_CONSISTENT")


def test_r4_kappa_is_the_only_failing_requirement(monkeypatch):
    isolate_arithmetic_diversity(monkeypatch)
    corpus = structural_decision_fixture()
    codes = list(CATEGORIES)
    # Every positive pre-adjudication label pair disagrees; κ is defined, low.
    for sample in corpus["samples"]:
        if sample["stratum"] == "in_domain":
            sample["label_b"] = codes[(codes.index(sample["label_a"]) + 1) % 5]
            sample["adjudication_reference"] = "urn:test:synthetic-adjudication-only"
    seal(corpus)
    report = evaluate(corpus)
    assert_numerical_criteria_except_kappa(report)
    assert report["human_review"]["structure_consistent"] is True
    assert report["cohen_kappa"]["value"] is not None
    assert report["cohen_kappa"]["value"] < 0.8
    assert report["cohen_kappa"]["gate"] == "FAIL"
    assert report["metrics_gates_pass"] is False
    assert report["final_certification_eligibility"] is False
    assert report["certification_status"] == "NOT_CERTIFIED"


def test_r4_missing_human_evidence_is_the_only_failing_requirement(monkeypatch):
    isolate_arithmetic_diversity(monkeypatch)
    corpus = structural_decision_fixture()
    corpus["human_review"]["independence_attestation"] = None
    seal(corpus)
    report = evaluate(corpus)
    assert_numerical_criteria_except_kappa(report)
    assert report["metrics_gates_pass"] is True
    assert report["cohen_kappa"]["exact"] == "1"
    assert report["human_review"]["structure_consistent"] is False
    assert (
        report["human_review"]["status"]
        == "NOT PERFORMED — INDEPENDENT HUMAN EVIDENCE REQUIRED"
    )
    assert report["final_certification_eligibility"] is False
    assert report["certification_status"] == "NOT_CERTIFIED"


@pytest.mark.parametrize(
    "variant",
    [
        "identical",
        "unicode",
        "whitespace",
        "case",
        "punctuation",
        "stratum",
        "conflicting_label",
    ],
)
def test_r3_duplicates_rejected_before_statistics(variant, monkeypatch):
    from unittest.mock import Mock

    corpus = build_pilot()
    source = corpus["samples"][0]
    duplicate = copy.deepcopy(source)
    duplicate["id"] = "different_id"
    if variant == "unicode":
        duplicate["question"] = unicodedata.normalize("NFD", source["question"])
    elif variant == "whitespace":
        duplicate["question"] = "   " + source["question"].replace(" ", "   ") + " "
    elif variant == "case":
        duplicate["question"] = source["question"].upper()
    elif variant == "punctuation":
        duplicate["question"] = source["question"][:-1] + "?!?."
    elif variant == "stratum":
        duplicate.update(stratum="sensitive", reference_label="unknown")
    elif variant == "conflicting_label":
        duplicate["reference_label"] = "deadlines"
    corpus["samples"].append(duplicate)
    corpus["corpus_digest"] = corpus_digest(corpus)
    predictor = Mock(side_effect=AssertionError("invalid evidence reached predictions"))
    monkeypatch.setattr(
        "apps.conversations.knowledge_gap_evaluation.classify_in_policy", predictor
    )
    with pytest.raises(
        ValueError,
        match=f"Duplicate question: sample IDs {source['id']} and different_id",
    ) as exc:
        evaluate(corpus)
    assert source["question"] not in str(exc.value)
    predictor.assert_not_called()


def test_r3_cross_file_duplicates_and_cli_rejection(tmp_path):
    corpus = build_pilot()
    first, second = tmp_path / "batch_a.json", tmp_path / "batch_b.json"
    first.write_text(json.dumps(corpus["samples"][:1]), encoding="utf-8")
    duplicate = copy.deepcopy(corpus["samples"][0])
    duplicate["id"] = "batch_b_other_id"
    second.write_text(json.dumps([duplicate]), encoding="utf-8")
    # One evaluation has one complete corpus; shard assembly must validate the
    # union. Independent labels for ONE row remain fields, not two sample rows.
    corpus["samples"] = json.loads(first.read_text()) + json.loads(second.read_text())
    corpus["corpus_digest"] = corpus_digest(corpus)
    with pytest.raises(ValueError, match="Duplicate question"):
        validate_corpus(corpus)
    path, out = tmp_path / "corpus.json", tmp_path / "report.json"
    path.write_text(json.dumps(corpus), encoding="utf-8")
    with pytest.raises(CommandError):
        call_command("evaluate_knowledge_gaps", corpus=str(path), output=str(out))
    assert not out.exists()


def test_r3_distinct_questions_and_two_labels_are_single_samples():
    corpus = build_pilot()
    for sample in corpus["samples"]:
        sample.update(
            label_a=sample["reference_label"],
            label_b=sample["reference_label"],
            uncertainty_a=False,
            uncertainty_b=False,
        )
    corpus["corpus_digest"] = corpus_digest(corpus)
    report = evaluate(corpus)
    assert report["sample_count"] == len(corpus["samples"]) == 30
    assert report["cohen_kappa"]["paired_samples"] == 30
    assert report["final_certification_eligibility"] is False


def isolate_arithmetic_diversity(monkeypatch):
    """Arithmetic fixture is repetitive and MUST fail real evidence preflight.

    Isolate only that new boundary when testing existing D-03 arithmetic and
    provenance decisions. RR-1b tests exercise the unmocked mandatory boundary.
    No production API offers this bypass.
    """
    monkeypatch.setattr(
        "apps.conversations.knowledge_gap_evaluation.diversity_preflight",
        lambda *args, **kwargs: None,
    )
