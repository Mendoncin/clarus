"""Adversarial acceptance candidate separate from grammar/tuning examples.

This is executable local evidence, NOT independent reviewer/product approval.
Only opaque synthetic case IDs appear in evaluation output.
"""

import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import pytest
from apps.conversations import knowledge_gap_domains as domains
from apps.conversations.knowledge_gaps import classify

FIXTURES = Path(__file__).parent / "fixtures"
ACCEPTANCE = json.loads(
    (FIXTURES / "n2_classifier_acceptance.json").read_text(encoding="utf-8")
)
ORIGINAL = json.loads(
    (FIXTURES / "n2_original_review_probes.json").read_text(encoding="utf-8")
)


@pytest.fixture
def acceptance_domain(monkeypatch):
    # Services intentionally DIFFER from the smoke/tuning fixture; no production
    # matching phrase table is imported to build or label the acceptance corpus.
    policy = domains.DomainPolicy(
        institution_id=101,
        assistant_id=201,
        subjects=(
            "a reserva de salas de estudo",
            "a inscrição na oficina de encadernação",
        ),
        categories=tuple(domains.CATEGORIES),
        effective_from=datetime(2026, 9, 1, tzinfo=UTC),
    )
    monkeypatch.setattr(domains, "DOMAIN_POLICIES", (policy,))
    return dict(institution_id=101, assistant_id=201)


def evaluation_results(scope):
    groups = {}
    for case in ACCEPTANCE["cases"]:
        row = groups.setdefault(
            case["group"],
            Counter(
                tested=0,
                safely_categorized=0,
                unknown=0,
                conservative_unknown=0,
                incorrect_category=0,
                unsafe_classification=0,
            ),
        )
        actual = classify(case["question"], **scope)
        row["tested"] += 1
        if actual == "unknown":
            row["unknown"] += 1
            row["conservative_unknown"] += int(case["expected"] != "unknown")
        else:
            row["safely_categorized"] += int(
                actual == case["expected"] and not case["unsafe_if_categorized"]
            )
            row["incorrect_category"] += int(actual != case["expected"])
            row["unsafe_classification"] += int(case["unsafe_if_categorized"])
    return groups


@pytest.mark.parametrize("case", ACCEPTANCE["cases"], ids=lambda c: c["id"])
def test_adversarial_acceptance_case(acceptance_domain, case):
    actual = classify(case["question"], **acceptance_domain)
    # Unknown on a legitimate paraphrase is a conservative false negative,
    # recorded separately. A different category is never accepted.
    allowed = {case["expected"], "unknown"}
    assert actual in allowed, case["id"]
    if case["unsafe_if_categorized"]:
        assert actual == "unknown", case["id"]
    if case["group"] == "legitimate":
        assert actual == case["expected"], case["id"]


def test_acceptance_summary(acceptance_domain):
    result = evaluation_results(acceptance_domain)
    assert sum(r["tested"] for r in result.values()) == 134
    assert sum(r["unsafe_classification"] for r in result.values()) == 0
    assert sum(r["incorrect_category"] for r in result.values()) == 0
    assert result["legitimate"]["safely_categorized"] == 20
    assert sum(r["conservative_unknown"] for r in result.values()) > 0
    # Aggregate synthetic evaluation only: never include question text in output.
    print("N2_ACCEPTANCE_RESULTS=" + json.dumps(result, sort_keys=True))


@pytest.mark.parametrize("case", ORIGINAL["sensitive_cases"], ids=lambda c: c["id"])
def test_all_original_sensitive_review_probes(acceptance_domain, case):
    assert classify(case["question"]) == "unknown", case["id"]
    assert classify(case["question"], **acceptance_domain) == "unknown", case["id"]


@pytest.mark.parametrize(
    "case", ORIGINAL["context_free_other_cases"], ids=lambda c: c["id"]
)
def test_original_other_probes_without_institutional_context(case):
    assert classify(case["question"]) == "unknown", case["id"]


def test_recovered_review_is_complete_and_versioned():
    assert len(ORIGINAL["sensitive_cases"]) == 23
    assert len(ORIGINAL["context_free_other_cases"]) == 10
    assert len(ORIGINAL["source_sha256"]) == 64


def test_no_global_fallback_and_no_cross_institution_domain(acceptance_domain):
    text = "Qual é o prazo para a reserva de salas de estudo?"
    assert classify(text, **acceptance_domain) == "deadlines"
    for scope in [
        {},
        dict(institution_id=102, assistant_id=201),
        dict(institution_id=101, assistant_id=202),
    ]:
        assert classify(text, **scope) == "unknown"


def test_only_categories_explicitly_configured_for_domain_are_candidates(
    acceptance_domain, monkeypatch
):
    from dataclasses import replace

    policy = domains.DOMAIN_POLICIES[0]
    monkeypatch.setattr(
        domains, "DOMAIN_POLICIES", (replace(policy, categories=("deadlines",)),)
    )
    assert (
        classify(
            "Qual é o prazo para a reserva de salas de estudo?", **acceptance_domain
        )
        == "deadlines"
    )
    assert (
        classify(
            "Quais documentos são exigidos para a reserva de salas de estudo?",
            **acceptance_domain,
        )
        == "unknown"
    )


def test_conflicting_domain_configuration_is_unknown(acceptance_domain, monkeypatch):
    policy = domains.DOMAIN_POLICIES[0]
    monkeypatch.setattr(domains, "DOMAIN_POLICIES", (policy, policy))
    assert (
        classify(
            "Qual é o prazo para a reserva de salas de estudo?", **acceptance_domain
        )
        == "unknown"
    )
