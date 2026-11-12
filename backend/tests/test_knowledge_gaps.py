"""Local synthetic evaluation (NOT an approved production evaluation set)."""

from datetime import UTC, date, datetime, timedelta

import pytest
from apps.conversations import knowledge_gaps, turns
from apps.conversations.knowledge_gaps import classify
from apps.conversations.models import (
    Conversation,
    KnowledgeGapCaptureEpoch,
    KnowledgeGapCoverageFailure,
    KnowledgeGapMark,
    Message,
)
from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER, RAGResult
from apps.institutions import disclosure, monthly
from apps.institutions.models import AnalyticsMonthlyPublication
from django.contrib import admin
from django.utils import timezone

from .analytics_fixtures import institution_history as institution_history
from .analytics_fixtures import publish
from .knowledge_gap_fixtures import approved_themes as approved_themes_fixture
from .knowledge_gap_fixtures import capture_enabled as capture_enabled_fixture
from .knowledge_gap_fixtures import knowledge_domain as knowledge_domain_fixture
from .test_analytics_v4 import MONTH, scope
from .test_analytics_v4 import enabled as enabled_fixture
from .test_institution_activity_analytics import conversation, message
from .test_institution_analytics import REPORT_NOW
from .test_institution_users_api import institution_env as institution_fixture

enabled = enabled_fixture
institution_env = institution_fixture
knowledge_domain = knowledge_domain_fixture
approved_themes = approved_themes_fixture
capture_enabled = capture_enabled_fixture
pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("capture_enabled")]


@pytest.fixture(autouse=True)
def retention_clock(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)


# Hand-authored examples. A labeled false positive and false negative are retained
# to prevent this fixture being mistaken for a real-world quality guarantee.
CASES = [
    ("Quais documentos exigidos?", "required_documents"),
    ("Qual documentação necessária?", "required_documents"),
    ("Quais documentos obrigatórios para inscrição?", "required_documents"),
    ("Preciso da documentação exigida para matrícula", "required_documents"),
    ("QUAIS DOCUMENTOS NECESSÁRIOS?", "required_documents"),
    ("Como solicitar uma certidão?", "procedures"),
    ("Como requerer uma declaração?", "procedures"),
    ("Qual procedimento para matrícula?", "procedures"),
    ("Como fazer uma inscrição?", "procedures"),
    ("Qual o passo a passo para inscrição?", "procedures"),
    ("Quais os requisitos?", "requirements"),
    ("Qual requisito para participar?", "requirements"),
    ("Quais critérios de elegibilidade?", "requirements"),
    ("Quem pode participar?", "requirements"),
    ("Quem pode solicitar a certidão?", "requirements"),
    ("Qual o prazo de inscrição?", "deadlines"),
    ("Até quando posso me inscrever?", "deadlines"),
    ("Qual a data limite?", "deadlines"),
    ("Quais prazos para renovação?", "deadlines"),
    ("Informe o prazo de matrícula", "deadlines"),
    ("Quais canais de atendimento?", "service_channels"),
    ("Qual o telefone de atendimento?", "service_channels"),
    ("Onde obter atendimento?", "service_channels"),
    ("Quais horários de atendimento?", "service_channels"),
    ("Onde entrar em contato?", "service_channels"),
    ("Qual o preço?", "unknown"),
    ("Bom dia", "unknown"),
    ("Qual prazo e quais requisitos?", "unknown"),
    ("Como solicitar documentos necessários?", "unknown"),
    ("Quais documentos exigidos para tratamento de saúde?", "unknown"),
    ("Qual prazo do laudo?", "unknown"),
    ("Quais requisitos para benefício?", "unknown"),
    ("Qual prazo da denúncia de assédio?", "unknown"),
    ("Quais requisitos de religião?", "unknown"),
    ("Quais procedimentos de demissão?", "unknown"),
    ("Quais requisitos para gravidez?", "unknown"),
    ("Qual prazo de processo criminal?", "unknown"),
    ("Meu CPF é privado. Qual o prazo?", "unknown"),
    ("Qual o prazo de março de 2026?", "unknown"),
    ("Meu email é pessoa@example.com. Qual prazo?", "unknown"),
    ("Não quero saber prazos", "unknown"),
    ('O que significa "requisitos"?', "unknown"),
    ("prazo " * 100, "unknown"),
    # Known lexical false positive: a non-operational discussion of intent words.
    ("Quais requisitos um diagrama UML representa?", "unknown"),
    # Known false negative: useful broad intent without a controlled phrase.
    ("O que devo levar para a matrícula?", "required_documents"),
]


def test_legacy_corpus_without_domain_is_now_conservatively_unknown():
    # Preserve the old cases, including the previously accepted false positive.
    # The old precision number never established a safe institutional domain.
    assert len(CASES) == 45
    assert all(classify(text) == "unknown" for text, _ in CASES)


@pytest.mark.parametrize("question,expected", CASES[:-2])
def test_unambiguous_ambiguous_sensitive_and_unknown(question, expected):
    assert (
        classify(question) == "unknown"
    )  # Legacy context-free predictions are unsafe.


@pytest.mark.parametrize(
    "question", ["Quais documentos exigidos?", "Qual o prazo?", "Quais requisitos?"]
)
def test_normalization_is_auditable(question):
    assert classify("  " + question.upper() + "  ") == classify(question)


def test_turn_capture_dedup_no_private_fields_or_admin(
    institution_env, monkeypatch, knowledge_domain
):
    a, _ = institution_env
    conv = conversation(a)
    monkeypatch.setattr(
        turns,
        "answer_question",
        lambda **kw: RAGResult(
            "insufficient_context", INSUFFICIENT_CONTEXT_ANSWER, (), None, None
        ),
    )
    for _ in range(2):
        turns.ask(
            user=a.member,
            conversation_id=conv.pk,
            question="Quais documentos são exigidos para a emissão do cartão da biblioteca?",
        )
    mark = KnowledgeGapMark.objects.get(conversation=conv)
    assert (
        mark.category == "required_documents"
        and mark.institution_id == a.institution.pk
    )
    assert mark.month == timezone.now().astimezone(UTC).date().replace(day=1)
    assert set(mark.__dict__) - {"_state"} == {
        "id",
        "institution_id",
        "conversation_id",
        "month",
        "category",
        "taxonomy_version",
        "cohort_month",
        "observation_days",
        "retention_scope_id",
    }
    # J2 now configures W=7; prospective original-turn metadata is expected.
    first_user = conv.messages.filter(role=Message.Role.USER).earliest("created_at")
    assert mark.cohort_month == first_user.created_at.astimezone(UTC).date().replace(
        day=1
    )
    assert mark.observation_days == 7
    assert KnowledgeGapMark not in admin.site._registry
    assert a.api.get("/api/knowledge-gap-marks/").status_code == 404


def test_failures_do_not_interrupt_turn_and_block_coverage(
    institution_env, monkeypatch
):
    a, _ = institution_env
    conv = conversation(a)
    monkeypatch.setattr(
        turns,
        "answer_question",
        lambda **kw: RAGResult(
            "insufficient_context", INSUFFICIENT_CONTEXT_ANSWER, (), None, None
        ),
    )

    def fail(_, **kwargs):
        raise RuntimeError("PRIVATE question must not be logged")

    monkeypatch.setattr(knowledge_gaps, "classify", fail)
    user, response = turns.ask(
        user=a.member, conversation_id=conv.pk, question="PRIVATE"
    )
    assert response.pk and user.pk
    assert not KnowledgeGapMark.objects.exists()
    assert KnowledgeGapCoverageFailure.objects.filter(
        institution=a.institution
    ).exists()


def test_capture_storage_failure_is_contained(institution_env, monkeypatch, caplog):
    from .test_knowledge_gap_retention import original_response

    a, _ = institution_env
    response = original_response(a)
    conv = response.conversation

    def fail(**kwargs):
        raise RuntimeError("PRIVATE storage error")

    monkeypatch.setattr(KnowledgeGapMark.objects, "get_or_create", fail)
    knowledge_gaps.capture(conversation=conv, question="Qual prazo?", response=response)
    assert KnowledgeGapCoverageFailure.objects.exists()
    assert "PRIVATE" not in caplog.text


def test_epoch_gate_is_independent_of_internal_diagnostics(
    approved_themes, institution_env
):
    a, _ = institution_env
    message(conversation(a), "user", content="Qual o prazo?")
    message(conversation(a), "assistant", content=INSUFFICIENT_CONTEXT_ANSWER)
    assert not KnowledgeGapMark.objects.exists()
    KnowledgeGapCaptureEpoch.objects.update_or_create(
        taxonomy_version=2, defaults={"started_at": datetime(2026, 10, 2, tzinfo=UTC)}
    )
    assert (
        monthly.protected_knowledge(institution_id=a.institution.pk, month=MONTH)[
            "state"
        ]
        == "not_classified"
    )
    KnowledgeGapCaptureEpoch.objects.filter(pk=2).update(
        started_at=datetime(2026, 9, 1, tzinfo=UTC)
    )
    KnowledgeGapCoverageFailure.objects.create(
        institution=a.institution, month=MONTH, taxonomy_version=2
    )
    assert (
        monthly.protected_knowledge(institution_id=a.institution.pk, month=MONTH)[
            "state"
        ]
        == "insufficient_data"
    )


def marks(a, category, count, month=MONTH):
    for _ in range(count):
        KnowledgeGapMark.objects.create(
            institution=a.institution,
            conversation=conversation(a),
            month=month,
            category=category,
            taxonomy_version=2,
        )


def test_themes_distinct_conversations_rare_hidden_no_residual_alphabetic(
    approved_themes, institution_env
):
    a, b = institution_env
    KnowledgeGapCaptureEpoch.objects.update_or_create(
        taxonomy_version=2, defaults={"started_at": datetime(2026, 9, 1, tzinfo=UTC)}
    )
    marks(a, "deadlines", 20)
    marks(a, "required_documents", 20)
    marks(a, "procedures", 9)
    marks(a, "unknown", 100)
    marks(b, "requirements", 100)
    # Duplicate marks never increase one conversation's contribution.
    first = KnowledgeGapMark.objects.filter(
        institution=a.institution, category="procedures"
    ).first()
    for _ in range(30):
        KnowledgeGapMark.objects.get_or_create(
            institution=a.institution,
            conversation=first.conversation,
            month=MONTH,
            category="procedures",
            taxonomy_version=2,
        )
    result = monthly.protected_knowledge(institution_id=a.institution.pk, month=MONTH)
    assert result["themes"] == [
        {"category": "required_documents", "state": "recurring"},
        {"category": "deadlines", "state": "recurring"},
    ]
    assert set(result) == {"state", "taxonomy_version", "coverage", "themes"}
    assert "unknown" not in str(result) and "total" not in result


def test_theme_boundary_depends_on_protected_count(
    approved_themes, institution_env, monkeypatch
):
    from apps.institutions import privacy

    a, _ = institution_env
    key = scope(a, "theme:deadlines")
    monkeypatch.setattr(privacy, "discrete_laplace", lambda q: 1)
    assert disclosure.theme_recurs(9, **key)
    monkeypatch.setattr(privacy, "discrete_laplace", lambda q: -1)
    assert not disclosure.theme_recurs(10, **key)
    monkeypatch.setattr(privacy, "discrete_laplace", lambda q: 100)
    assert disclosure.theme_recurs(
        0, **key
    )  # Full-support noise includes false positives.


def test_cleanup_published_deadline_idempotent_and_preserves_sources(
    enabled, institution_env
):
    a, _ = institution_env
    marks(a, "deadlines", 2)
    marks(a, "deadlines", 2, month=date(2026, 11, 1))
    before = Conversation.objects.count()
    assert monthly.cleanup_marks(now=REPORT_NOW) == 0
    publication = monthly.publish_month(
        institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
    )
    at = REPORT_NOW
    AnalyticsMonthlyPublication.objects.filter(pk=publication.pk).update(
        published_at=at
    )
    assert (
        monthly.cleanup_marks(now=at + timedelta(days=30) - timedelta(microseconds=1))
        == 0
    )
    assert monthly.cleanup_marks(now=at + timedelta(days=30)) == 2
    assert monthly.cleanup_marks(now=at + timedelta(days=31)) == 0
    assert KnowledgeGapMark.objects.count() == 2
    assert Conversation.objects.count() == before
    assert KnowledgeGapCoverageFailure.objects.filter(
        institution=a.institution, month=MONTH
    ).exists()


def test_capture_to_monthly_theme_publication_end_to_end(
    approved_themes, institution_env, monkeypatch
):
    from apps.institutions import analytics

    from .test_institution_analytics import NOW, metrics

    a, _ = institution_env
    KnowledgeGapCaptureEpoch.objects.update_or_create(
        taxonomy_version=2, defaults={"started_at": datetime(2026, 9, 1, tzinfo=UTC)}
    )
    monkeypatch.setattr(timezone, "now", lambda: NOW)
    monkeypatch.setattr(
        turns,
        "answer_question",
        lambda **kw: RAGResult(
            "insufficient_context", INSUFFICIENT_CONTEXT_ANSWER, (), None, None
        ),
    )
    for _ in range(20):
        conv = conversation(a)
        turns.ask(
            user=a.member,
            conversation_id=conv.pk,
            question="Qual é o prazo para a emissão do cartão da biblioteca?",
        )
    assert (
        KnowledgeGapMark.objects.filter(institution=a.institution, month=MONTH).count()
        == 20
    )
    monkeypatch.setattr(analytics.timezone, "now", lambda: REPORT_NOW)
    assert publish(a) is not None
    result = metrics(a.api, month="2026-10")
    assert result["knowledge"]["state"] == "classified"
    assert result["knowledge"]["themes"] == [
        {"category": "deadlines", "state": "recurring"}
    ]
    assert result["quality"]["fallback"] == {"state": "insufficient_data"}
    snapshot = AnalyticsMonthlyPublication.objects.get(institution=a.institution)
    assert snapshot.payload["knowledge"] == result["knowledge"]
    assert "Qual o prazo" not in str(snapshot.payload)
    assert metrics(a.api, month="2026-10") == result


def test_database_classifier_failure_rolls_back_savepoint_not_the_response(
    institution_env, monkeypatch
):
    from django.db import connection

    a, _ = institution_env
    conv = conversation(a)
    monkeypatch.setattr(
        turns,
        "answer_question",
        lambda **kw: RAGResult(
            "insufficient_context", INSUFFICIENT_CONTEXT_ANSWER, (), None, None
        ),
    )

    def database_failure(question, **kwargs):
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 / 0")

    monkeypatch.setattr(knowledge_gaps, "classify", database_failure)
    _, response = turns.ask(
        user=a.member,
        conversation_id=conv.pk,
        question="Qual é o prazo para a emissão do cartão da biblioteca?",
    )
    assert Message.objects.filter(pk=response.pk, role="assistant").exists()
    assert KnowledgeGapCoverageFailure.objects.filter(
        institution=a.institution
    ).exists()
    assert not KnowledgeGapMark.objects.filter(conversation=conv).exists()
