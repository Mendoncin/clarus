"""Real PostgreSQL races: first HTTP access, turn association and mark uniqueness."""

from threading import Barrier

import pytest
from apps.conversations import knowledge_gaps, turns
from apps.conversations.models import KnowledgeGapMark
from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER, RAGResult
from apps.institutions import analytics, monthly
from apps.institutions.models import AnalyticsMonthlyPublication
from django.utils import timezone
from rest_framework.test import APIClient

from .analytics_fixtures import institution_history as institution_history
from .knowledge_gap_fixtures import capture_enabled as capture_enabled_fixture
from .knowledge_gap_fixtures import knowledge_domain as knowledge_domain_fixture
from .test_analytics_v4 import MONTH
from .test_analytics_v4 import enabled as enabled_fixture
from .test_document_processing_concurrency import _join, _start
from .test_institution_activity_analytics import conversation, message
from .test_institution_analytics import REPORT_NOW
from .test_institution_users_api import institution_env as institution_fixture

enabled = enabled_fixture
institution_env = institution_fixture
knowledge_domain = knowledge_domain_fixture
capture_enabled = capture_enabled_fixture
pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.usefixtures("capture_enabled"),
]


@pytest.fixture(autouse=True)
def retention_clock(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)


@pytest.mark.parametrize("published", [False, True])
def test_two_simultaneous_http_reads_never_publish(
    enabled, institution_env, monkeypatch, published
):
    a, _ = institution_env
    monkeypatch.setattr(analytics.timezone, "now", lambda: REPORT_NOW)
    for _ in range(40):
        message(conversation(a), "user")
    if published:
        assert monthly.publish_month(
            institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
        )
    from apps.institutions import privacy

    monkeypatch.setattr(
        privacy, "discrete_laplace", lambda q: pytest.fail("HTTP reader sampled")
    )
    barrier = Barrier(2, timeout=5)

    def request():
        api = APIClient()
        api.force_authenticate(a.admin)
        barrier.wait()
        response = api.get("/api/institution/analytics/", {"month": "2026-10"})
        assert response.status_code == 200, response.data
        return response.json()

    workers = [_start(request), _start(request)]
    results = [_join(w) for w in workers]
    assert results[0] == results[1]
    assert AnalyticsMonthlyPublication.objects.filter(
        institution=a.institution
    ).count() == int(published)
    assert results[0]["publication"]["state"] == (
        "published" if published else "not_published"
    )


def test_parallel_turns_use_their_own_questions_and_months(
    institution_env, monkeypatch, knowledge_domain
):
    a, _ = institution_env
    conv = conversation(a)
    barrier = Barrier(2, timeout=5)

    def rag(**kwargs):
        barrier.wait()
        return RAGResult(
            "insufficient_context", INSUFFICIENT_CONTEXT_ANSWER, (), None, None
        )

    monkeypatch.setattr(turns, "answer_question", rag)
    questions = [
        "Quais documentos são exigidos para a emissão do cartão da biblioteca?",
        "Qual é o prazo para a emissão do cartão da biblioteca?",
    ]
    workers = [
        _start(
            lambda question=q: turns.ask(
                user=a.member, conversation_id=conv.pk, question=question
            )
        )
        for q in questions
    ]
    for worker in workers:
        assert _join(worker)[1].pk
    assert set(
        KnowledgeGapMark.objects.filter(conversation=conv).values_list(
            "category", flat=True
        )
    ) == {"required_documents", "deadlines"}
    assert KnowledgeGapMark.objects.filter(institution=a.institution).count() == 2


def test_concurrent_capture_uniqueness_without_turn_failure(
    institution_env, monkeypatch, knowledge_domain
):
    a, _ = institution_env
    from .test_knowledge_gap_retention import original_response

    response = original_response(a)
    conv = response.conversation
    barrier = Barrier(2, timeout=5)
    original = knowledge_gaps.classify

    def classify(question, **kwargs):
        return original(question, **kwargs)

    monkeypatch.setattr(knowledge_gaps, "classify", classify)

    def capture():
        barrier.wait()
        knowledge_gaps.capture(
            conversation=conv,
            question="Qual é o prazo para a emissão do cartão da biblioteca?",
            response=response,
        )

    workers = [_start(capture), _start(capture)]
    for worker in workers:
        _join(worker)
    assert (
        KnowledgeGapMark.objects.filter(conversation=conv, category="deadlines").count()
        == 1
    )
