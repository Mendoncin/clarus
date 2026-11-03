"""Protected disclosure, shared channel classification and real capture regressions."""

from datetime import timedelta
from importlib import import_module
from types import SimpleNamespace

import pytest
from apps.assistants.generation import GenerationError
from apps.conversations import turns
from apps.conversations.classification import (
    insufficient_context_predicate,
    is_insufficient_context,
)
from apps.conversations.models import (
    Conversation,
    Feedback,
    KnowledgeGapMark,
    Message,
    WidgetSession,
)
from apps.documents.embeddings import EmbeddingError
from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER, RAGResult, RAGSource
from apps.institutions import analytics
from apps.integrations.models import Integration

from .knowledge_gap_fixtures import capture_enabled as capture_enabled_fixture
from .test_feedback import env as feedback_fixture
from .test_institution_analytics import NOW, REPORT_NOW, metrics
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
feedback_env = feedback_fixture
capture_enabled = capture_enabled_fixture
pytestmark = pytest.mark.django_db
START = NOW.replace(hour=0, minute=0) - timedelta(days=29)
END = NOW.replace(hour=0, minute=0) + timedelta(days=1)


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(analytics, "timezone", SimpleNamespace(now=lambda: REPORT_NOW))


def conversation(env, *, assistant=None, channel="chat", created=NOW):
    owner = {"user": env.member}
    if channel == "widget":
        import secrets

        session = WidgetSession.objects.create(
            institution=env.institution,
            assistant=assistant or env.assistant,
            token_hash=secrets.token_hex(32),
            expires_at=END + timedelta(days=1),
        )
        owner = {"widget_session": session}
    elif channel == "integration":
        integration = Integration.objects.create(
            institution=env.institution,
            assistant=assistant or env.assistant,
            name="Employees",
        )
        owner = {"integration": integration, "external_user_id": "PRIVATE EMPLOYEE ID"}
    conv = Conversation.objects.create(
        institution=env.institution, assistant=assistant or env.assistant, **owner
    )
    Conversation.objects.filter(pk=conv.pk).update(created_at=created)
    return conv


def message(conv, role, when=NOW, *, content="CPF 123... PRIVATE TEXT", sources=None):
    row = Message.objects.create(
        conversation=conv, role=role, content=content, sources=sources or []
    )
    Message.objects.filter(pk=row.pk).update(created_at=when)
    return row


@pytest.mark.parametrize(
    "role,content,sources,expected",
    [
        ("assistant", INSUFFICIENT_CONTEXT_ANSWER, [], True),
        ("assistant", INSUFFICIENT_CONTEXT_ANSWER, [{"document_id": 1}], False),
        (
            "assistant",
            "Não encontrei informações suficientes.",
            [{"document_id": 1}],
            False,
        ),
        ("assistant", INSUFFICIENT_CONTEXT_ANSWER + " ", [], False),
        ("assistant", "Ordinary historical answer", [], False),
        ("assistant", INSUFFICIENT_CONTEXT_ANSWER, {}, False),
        ("user", INSUFFICIENT_CONTEXT_ANSWER, [], False),
    ],
)
def test_historical_object_and_sql_classification_agree(
    institution_env, role, content, sources, expected
):
    a, _ = institution_env
    conv = conversation(a)
    row = Message.objects.create(
        conversation=conv, role=role, content=content, sources=sources
    )
    assert is_insufficient_context(row) is expected
    assert (
        Message.objects.filter(pk=row.pk)
        .filter(insufficient_context_predicate())
        .exists()
        is expected
    )


@pytest.mark.parametrize("channel", ["chat", "widget", "integration"])
@pytest.mark.parametrize(
    "outcome", ["fallback", "answered", "uncertain", "generation", "retrieval"]
)
def test_three_real_channel_paths_use_shared_classifier_without_analytics_disclosure(
    feedback_env, monkeypatch, channel, outcome, capture_enabled
):
    e = feedback_env
    c = e.channels[channel]
    # Existing USER history is deliberately outside the report, before the new turn.
    c.conversation.messages.update(created_at=START - timedelta(days=5))
    before_id = c.conversation.messages.order_by("-id").first().pk
    source = RAGSource(9, "PRIVATE SOURCE", (7,))

    def result(**kwargs):
        if outcome == "generation":
            raise GenerationError("generation_failed")
        if outcome == "retrieval":
            raise EmbeddingError("embedding_provider_error")
        return RAGResult(
            "insufficient_context" if outcome == "fallback" else "answered",
            INSUFFICIENT_CONTEXT_ANSWER
            if outcome == "fallback"
            else "Não encontrei informações suficientes."
            if outcome == "uncertain"
            else "Grounded answer",
            () if outcome == "fallback" else (source,),
            None,
            None,
        )

    consumer = import_module(
        {
            "chat": "apps.conversations.views",
            "widget": "apps.widget.views",
            "integration": "apps.integrations.views",
        }[channel]
    )
    assert consumer.is_insufficient_context is is_insufficient_context
    classified = []

    def observed(row):
        assert row.pk and not row._state.adding
        classified.append(row.pk)
        return is_insufficient_context(row)

    monkeypatch.setattr(consumer, "is_insufficient_context", observed)
    monkeypatch.setattr(turns, "answer_question", result)
    response = c.client.post(c.history, {"content": "CPF 123..."}, format="json")
    expected_status = (
        502 if outcome == "generation" else 503 if outcome == "retrieval" else 201
    )
    assert response.status_code == expected_status, response.data
    fresh = c.conversation.messages.filter(pk__gt=before_id)
    fresh.update(created_at=NOW)
    assert fresh.filter(role="user").count() == 1
    success = outcome not in ("generation", "retrieval")
    assert fresh.filter(role="assistant").count() == int(success)
    if success:
        assert response.data["status"] == (
            "insufficient_context" if outcome == "fallback" else "answered"
        )
        persisted = fresh.get(role="assistant")
        assert is_insufficient_context(persisted) == (outcome == "fallback")
        if outcome == "fallback":
            assert (
                persisted.content == INSUFFICIENT_CONTEXT_ANSWER
                and persisted.sources == []
            )
        else:
            assert persisted.sources  # Including LLM-written uncertainty.
    data = metrics(e.client)
    marks = KnowledgeGapMark.objects.filter(conversation=c.conversation)
    assert marks.count() == int(outcome == "fallback")
    if outcome == "fallback":
        assert marks.get().category == "unknown"  # CPF is deliberately excluded.
        assert marks.get().institution_id == e.institution.pk
    assert len(classified) == int(success)
    assert data["quality"]["feedback"]["total"] == 0
    assert data["knowledge"]["state"] == "withheld_by_policy"
    assert data["utilization"]["messages"] == {"state": "withheld_by_policy"}
    assert "CPF 123" not in str(data)


@pytest.mark.parametrize("channel", ["chat", "widget", "integration"])
def test_private_activity_cannot_be_recovered_while_release_gated(
    institution_env, channel, caplog
):
    a, b = institution_env
    before = metrics(a.api, month="2026-10")
    for env in (a, b):
        for _ in range(35):
            conv = conversation(env, channel=channel)
            message(conv, "user")
            message(conv, "assistant", content=INSUFFICIENT_CONTEXT_ANSWER)
            assert a.api.get(f"/api/conversations/{conv.pk}/").status_code == 404
    assert metrics(a.api, month="2026-10") == before
    for metric in before["utilization"].values():
        assert metric == {"state": "withheld_by_policy"}
    assert before["quality"]["fallback"] == {"state": "withheld_by_policy"}
    assert "PRIVATE" not in str(before) and "CPF" not in caplog.text


def test_feedback_report_still_authorized_while_analytics_excludes_comments(
    institution_env,
):
    a, b = institution_env
    for env, size in ((a, 2), (b, 20)):
        conv = conversation(env)
        for _ in range(size):
            row = message(conv, "assistant")
            rating = Feedback.objects.create(
                institution=env.institution,
                message=row,
                rating="positive",
                comment="AUTHORIZED FEEDBACK COMMENT",
            )
            Feedback.objects.filter(pk=rating.pk).update(created_at=NOW)
    assert metrics(a.api)["quality"]["feedback"]["total"] == 2
    assert metrics(b.api)["quality"]["feedback"]["total"] == 20
    assert "AUTHORIZED FEEDBACK COMMENT" not in str(metrics(a.api))
    report = a.api.get("/api/feedback/")
    assert report.status_code == 200 and report.json()["count"] == 2
    assert all(
        row["comment"] == "AUTHORIZED FEEDBACK COMMENT"
        for row in report.json()["results"]
    )
    assert a.member_api.get("/api/feedback/").status_code == 403


def test_feedback_report_filters_preserved(institution_env):
    a, b = institution_env
    for env in (a, b):
        conv = conversation(env)
        row = message(conv, "assistant")
        Feedback.objects.create(
            institution=env.institution,
            message=row,
            rating="positive",
            comment="AUTHORIZED",
        )
    result = a.api.get(
        "/api/feedback/", {"assistant": a.assistant.pk, "rating": "positive"}
    )
    assert result.status_code == 200 and result.json()["count"] == 1
    assert (
        a.api.get("/api/feedback/", {"assistant": b.assistant.pk}).json()["count"] == 0
    )
