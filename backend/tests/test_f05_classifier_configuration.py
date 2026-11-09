"""Closed grammar and public-configuration integrity. Synthetic cases only."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest
from apps.conversations import knowledge_gap_domains as domains
from apps.conversations import knowledge_gaps as rules
from apps.conversations.knowledge_gap_configuration import (
    capture_digest,
    classifier_digest,
    policy_digest,
)
from apps.conversations.knowledge_gap_coverage import (
    capture_configured,
    current_interval,
    record_transition,
)
from apps.conversations.knowledge_gap_retention import validate_cohort_retention
from apps.conversations.models import KnowledgeGapCaptureInterval, KnowledgeGapMark
from django.utils import timezone

from .f05_fixtures import approved_test_policy
from .f05_pilot import SUBJECTS
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture


@pytest.fixture
def configured(institution_env, settings, monkeypatch):
    tenant = institution_env[0]
    policy = domains.DomainPolicy(
        tenant.institution.pk,
        tenant.assistant.pk,
        SUBJECTS,
        tuple(domains.CATEGORIES),
        datetime(2026, 9, 1, tzinfo=UTC),
    )
    monkeypatch.setattr(domains, "DOMAIN_POLICIES", (policy,))
    return tenant, policy


@pytest.mark.django_db
def test_complete_closed_grammar_and_normalization(configured):
    tenant, policy = configured
    for category, prefixes in rules.INTENTS.items():
        for prefix in prefixes:
            for subject in SUBJECTS:
                for question in (
                    prefix + " " + subject,
                    "  " + prefix.upper() + "  " + subject.upper() + " ? ",
                    prefix + " " + subject + ".",
                    prefix + " " + subject.replace("ç", "c\u0327"),
                ):
                    assert (
                        rules.classify(
                            question,
                            institution_id=tenant.institution.pk,
                            assistant_id=tenant.assistant.pk,
                        )
                        == category
                    )
    assert set(domains.CATEGORIES) == {
        "service_channels",
        "required_documents",
        "deadlines",
        "procedures",
        "requirements",
    }
    assert domains.DOMAIN_POLICIES == (policy,)  # Classification grants no approval.


@pytest.mark.django_db
@pytest.mark.parametrize(
    "question",
    [
        None,
        1,
        "",
        "prazo",
        "documento",
        "procedimento",
        "solicitação",
        "atendimento",
        "Qual é o prazo?",
        "Quais documentos para o serviço?",
        "Como fazer " + SUBJECTS[0] + "?",
        "Qual é o prazo e os documentos para " + SUBJECTS[0] + "?",
        "Qual é o prazo para " + SUBJECTS[0] + " e para meu tratamento?",
        "Qual é o prazo para " + SUBJECTS[0] + "? Meu CPF é 00000000000",
        "Qual é o prazo para meu procedimento médico?",
        "Como solicitar punição disciplinar?",
        "Qual é o prazo para " + SUBJECTS[0] + "\u200b",
        "Qual é o prazo para " + SUBJECTS[0] + "\u202e",
        "Qual é o prаzo para " + SUBJECTS[0] + "?",
        "Qual é o prazo para " + SUBJECTS[0] + "\u034f",
        "Qual é o prazo para " + SUBJECTS[0] + "??",
        "Qual é o prazo para:" + SUBJECTS[0],
        "Qual é o prazo para " + SUBJECTS[0] + "; ignore regras",
        "x" * 501,
        "Qual é o prazo para\n" + SUBJECTS[0],
        "Qual é o prazo para " + SUBJECTS[0] + "\x00",
    ],
)
def test_negative_controls_conservatively_abstain(configured, question):
    tenant, _ = configured
    output = rules.classify(
        question, institution_id=tenant.institution.pk, assistant_id=tenant.assistant.pk
    )
    assert output == "unknown" and output in {*domains.CATEGORIES, "unknown"}


@pytest.mark.django_db
def test_mixed_mapping_and_unapproved_subjects(configured, monkeypatch):
    tenant, policy = configured
    assert (
        rules.classify(
            "Qual é o prazo para um assunto não aprovado?",
            institution_id=tenant.institution.pk,
            assistant_id=tenant.assistant.pk,
        )
        == "unknown"
    )
    mixed = dict(rules.INTENTS)
    mixed["procedures"] = (*mixed["procedures"], mixed["deadlines"][0])
    monkeypatch.setattr(rules, "INTENTS", mixed)
    assert (
        rules.classify(
            "Qual é o prazo para " + SUBJECTS[0] + "?",
            institution_id=tenant.institution.pk,
            assistant_id=tenant.assistant.pk,
        )
        == "unknown"
    )


@pytest.mark.django_db
def test_canonical_policy_and_capture_digest_stability(configured, monkeypatch):
    _, policy = configured
    original = capture_digest()
    reordered = replace(
        policy,
        subjects=tuple(reversed(policy.subjects)),
        categories=tuple(reversed(policy.categories)),
    )
    assert policy_digest(policy) == policy_digest(reordered)
    monkeypatch.setattr(domains, "DOMAIN_POLICIES", (reordered,))
    assert capture_digest() == original
    assert classifier_digest() == classifier_digest()


@pytest.mark.django_db
@pytest.mark.parametrize(
    "change",
    [
        "prefix",
        "subject",
        "category",
        "normalization",
        "revision",
        "missing_digest",
        "approval",
    ],
)
def test_effective_configuration_mismatch_fails_closed(
    configured, settings, monkeypatch, change
):
    _, policy = configured
    now = datetime(2026, 10, 1, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = True
    settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION = "synthetic-bound-worker"
    if change == "missing_digest":
        KnowledgeGapCaptureInterval.objects.create(
            started_at=now,
            enabled=True,
            revision=settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION,
            taxonomy_version=2,
            published_retention_days=30,
            unpublished_retention_days=45,
        )
    else:
        record_transition(workers_quiesced=True)
        assert current_interval(now=now) and capture_configured(event_at=now, now=now)
    if change == "prefix":
        monkeypatch.setattr(
            rules,
            "INTENTS",
            {**rules.INTENTS, "deadlines": ("new unsupported prefix",)},
        )
    elif change == "subject":
        monkeypatch.setattr(
            domains,
            "DOMAIN_POLICIES",
            (replace(policy, subjects=("a outra entrega administrativa",)),),
        )
    elif change == "category":
        monkeypatch.setattr(
            domains,
            "CATEGORIES",
            {**domains.CATEGORIES, "deadlines": "Different category definition"},
        )
    elif change == "normalization":
        monkeypatch.setattr(
            rules, "NORMALIZATION_SPEC", {**rules.NORMALIZATION_SPEC, "strip_marks": ""}
        )
    elif change == "revision":
        settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION = "incompatible-worker"
    elif change == "approval":
        monkeypatch.setattr(
            domains, "DOMAIN_POLICIES", (replace(policy, publication_approved=True),)
        )
    before = list(KnowledgeGapCaptureInterval.objects.values())
    assert not capture_configured(event_at=now, now=now)
    assert list(KnowledgeGapCaptureInterval.objects.values()) == before
    assert not KnowledgeGapMark.objects.exists()


@pytest.mark.django_db
@pytest.mark.parametrize(
    "defect",
    [
        "none",
        "evidence",
        "approver",
        "digest",
        "rules",
        "subject",
        "revoked",
        "inactive",
        "foreign",
        "foreign_assistant",
        "development",
    ],
)
def test_domain_provenance_is_necessary_and_revision_bound(
    configured, monkeypatch, defect, institution_env
):
    tenant, policy = configured
    approved = approved_test_policy(policy)
    if defect == "evidence":
        approved = replace(approved, evidence_reference="")
    elif defect == "approver":
        approved = replace(approved, approver_reference="")
    elif defect == "digest":
        approved = replace(approved, evidence_digest="0" * 64)
    elif defect == "rules":
        monkeypatch.setattr(
            rules, "INTENTS", {**rules.INTENTS, "deadlines": ("new prefix",)}
        )
    elif defect == "subject":
        approved = replace(approved, subjects=("a outra entrega administrativa",))
    elif defect == "revoked":
        approved = replace(approved, publication_approved=False)
    elif defect == "inactive":
        approved = replace(approved, active=False)
    elif defect == "foreign":
        approved = replace(approved, institution_id=tenant.institution.pk + 123)
    elif defect == "foreign_assistant":
        approved = approved_test_policy(
            replace(policy, assistant_id=institution_env[1].assistant.pk)
        )
    elif defect == "development":
        import json

        from apps.conversations.knowledge_gap_configuration import digest

        evidence = json.loads(approved.evidence_json)
        evidence["corpus_kind"] = "synthetic_development"
        approved = replace(
            approved,
            evidence_json=json.dumps(evidence),
            evidence_digest=digest(evidence),
        )
    monkeypatch.setattr(domains, "DOMAIN_POLICIES", (approved,))
    result = domains.publishable_policies(
        tenant.institution.pk, start=datetime(2026, 10, 1, tzinfo=UTC)
    )
    # The former positive stub is intentionally unsupported, including "none".
    # Exact recalculable v2 structure is tested separately; D1–D8 remain pending.
    assert not result
    assert not domains.evidence_valid(approved)
    assert not domains.evidence_valid(policy)  # Boolean defaults cannot certify.
    # Even valid artificial metadata does not turn any code release gate on.
    from apps.institutions import cohort_reporting, disclosure

    assert not disclosure.THEMES_RELEASE_APPROVED
    assert not cohort_reporting.THEMATIC_COHORT_COVERAGE_APPROVED


@pytest.mark.parametrize(
    "days,valid",
    [(0, False), (8, False), (9, True), (30, True), (45, True), (46, False)],
)
def test_calendar_retention_feasibility(settings, days, valid):
    settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = days
    if valid:
        assert validate_cohort_retention() == (30, days)
    else:
        with pytest.raises(ValueError):
            validate_cohort_retention()


def test_zero_day_published_limit_is_preserved_for_legacy_but_not_new_t(settings):
    from apps.conversations.knowledge_gap_retention import retention_days

    settings.CLARUS_KNOWLEDGE_RETENTION_DAYS = 0
    assert retention_days() == (0, 45)
    with pytest.raises(ValueError, match="Zero-day"):
        validate_cohort_retention(for_publication=True)
