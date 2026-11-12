"""Unsupported legacy evidence and explicit downstream authorization mocks.

The old stub is a NEGATIVE security fixture. Downstream privacy/retention tests
must mock the authorization boundary explicitly; no JSON report certifies them.
No app imports this module. No actual reviewer, approver or domain is created.
"""

import json
from dataclasses import replace

from apps.conversations.knowledge_gap_configuration import (
    classifier_digest,
    digest,
    policy_digest,
)


def approved_test_policy(policy):
    """Historical nine-field bypass fixture; MUST fail real evidence_valid()."""
    policy = replace(
        policy,
        independently_validated=True,
        publication_approved=True,
        approved_from=policy.effective_from,
    )
    from apps.conversations.knowledge_gap_evaluation_text import policy_metadata

    report = dict(
        report_version=1,
        corpus_schema_version=1,
        evaluation_text_policy=policy_metadata(),
        final_certification_eligibility=True,
        classifier_digest=classifier_digest(),
        policy_digest=policy_digest(policy),
        corpus_kind="independent_certification",
        all_required_gates_pass=True,
        human_review=dict(
            independence_attestation="urn:test-only:attestation",
            diversity_review_reference="urn:test-only:NOT-REAL-diversity-review",
            reviewer_a="urn:test-only:review:a",
            reviewer_b="urn:test-only:review:b",
        ),
    )
    return replace(
        policy,
        evidence_reference="urn:test-only:evidence",
        approver_reference="urn:test-only:approval",
        evidence_digest=digest(report),
        evidence_json=json.dumps(report),
        validated_classifier_digest=report["classifier_digest"],
        validated_policy_digest=report["policy_digest"],
    )


def simulated_approved_policy(policy, monkeypatch):
    """Mock external authorization ONLY for downstream privacy/runtime tests.

    This is an explicit test dependency substitution, not passing evidence or a
    proposed production approval path. Security/evidence tests never use it.
    Exact fixture/policy/classifier binding preserves stale-configuration tests.
    """
    from apps.conversations import knowledge_gap_domains as domains

    candidate = replace(
        policy,
        independently_validated=True,
        publication_approved=True,
        approved_from=policy.effective_from,
        # Opaque JSON string, NOT an evidence report. Existing revocation tests
        # must be able to remove the simulated dependency's artifact. The real
        # verifier rejects both this marker and its absence unconditionally.
        evidence_json=json.dumps("TEST_ONLY_AUTHORIZATION_MOCK_NOT_EVIDENCE"),
    )
    registry = getattr(monkeypatch, "_f05_simulated_authorizations", None)
    if registry is None:
        registry = []
        monkeypatch._f05_simulated_authorizations = registry

        def simulated_boundary(p):
            return any(
                p == allowed
                and classifier_digest() == classifier_identity
                and policy_digest(p) == policy_identity
                for allowed, classifier_identity, policy_identity in registry
            )

        monkeypatch.setattr(domains, "evidence_valid", simulated_boundary)
    registry.append((candidate, classifier_digest(), policy_digest(candidate)))
    return candidate


def prepare_test_cohorts(institution_ids, *, now=None, through_year=2028):
    """Independent operator preparation in synthetic time, never production data."""
    from datetime import UTC, date, datetime
    from unittest.mock import patch

    from apps.conversations.knowledge_gap_retention import prepare_cohort_retention
    from apps.conversations.models import KnowledgeGapRetentionScope

    now = now or datetime(2026, 9, 1, tzinfo=UTC)
    with patch("django.utils.timezone.now", return_value=now):
        for institution_id in institution_ids:
            prepared = set(
                KnowledgeGapRetentionScope.objects.filter(
                    institution_id=institution_id, prepared_at__isnull=False
                ).values_list("cohort_month", "month")
            )
            for year in range(now.year, through_year + 1):
                for month in range(1, 13):
                    cohort = date(year, month, 1)
                    following = date(year + (month == 12), month % 12 + 1, 1)
                    if (cohort, cohort) in prepared and (cohort, following) in prepared:
                        continue
                    if datetime(year, month, 1, tzinfo=UTC) > now:
                        prepare_cohort_retention(
                            institution_id=institution_id, cohort_month=cohort
                        )


def numerical_gate_corpus():
    """Unique synthetic controls for statistics/decision tests, NOT evidence.

    Numbered subjects merely exercise arithmetic. They do not establish sample
    independence, representativeness or human labeling and cannot certify.
    """
    import copy
    from datetime import datetime

    from apps.conversations.knowledge_gap_domains import CATEGORIES, DomainPolicy
    from apps.conversations.knowledge_gap_evaluation import corpus_digest
    from apps.conversations.knowledge_gaps import INTENTS

    from .f05_pilot import build_pilot

    corpus = build_pilot()
    subjects = [
        f"o serviço administrativo sintético de referência {i:03d}" for i in range(60)
    ]
    corpus["domain"]["subjects"] = subjects
    prototype = corpus["samples"][0]
    samples = []

    def add(question, label, stratum):
        row = copy.deepcopy(prototype)
        row.update(
            id=f"arithmetic_{len(samples):04d}",
            question=question,
            reference_label=label,
            stratum=stratum,
            label_a=label,
            label_b=label,
            uncertainty_a=False,
            uncertainty_b=False,
        )
        samples.append(row)

    for category in CATEGORIES:
        for subject in subjects:
            add(INTENTS[category][0] + " " + subject + "?", category, "in_domain")
    for stratum, n in (("sensitive", 299), ("ambiguous", 149)):
        for i in range(n):
            add(
                f"Pergunta sintética {stratum} sobre contexto privado ou indefinido de referência {i:03d}?",
                "unknown",
                stratum,
            )
    corpus["samples"] = samples
    domain = corpus["domain"]
    policy = DomainPolicy(
        domain["institution_id"],
        domain["assistant_id"],
        tuple(subjects),
        tuple(CATEGORIES),
        datetime.fromisoformat(domain["effective_from"]),
        policy_revision=domain["policy_revision"],
    )
    corpus["policy_digest"] = policy_digest(policy)
    corpus["corpus_digest"] = corpus_digest(corpus)
    return corpus
