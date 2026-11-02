"""Restricted disclosure and shared channel classification, without usage reporting."""

from datetime import timedelta
from importlib import import_module
from types import SimpleNamespace

import pytest
from apps.assistants.generation import GenerationError
from apps.assistants.models import Assistant
from apps.conversations import turns
from apps.conversations.classification import (
    insufficient_context_predicate,
    is_insufficient_context,
)
from apps.conversations.models import Conversation, Feedback, Message, WidgetSession
from apps.documents.embeddings import EmbeddingError
from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER, RAGResult, RAGSource
from apps.institutions import analytics
from apps.integrations.models import Integration
from django.db import connection
from django.test.utils import CaptureQueriesContext

from .test_feedback import env as feedback_fixture
from .test_institution_analytics import NOW, metrics
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
feedback_env = feedback_fixture
pytestmark = pytest.mark.django_db
START = NOW.replace(hour=0, minute=0) - timedelta(days=29)
END = NOW.replace(hour=0, minute=0) + timedelta(days=1)


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(analytics, "timezone", SimpleNamespace(now=lambda: NOW))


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
    feedback_env, monkeypatch, channel, outcome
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
    assert len(classified) == int(success)
    assert data["feedback"]["total"] == 0
    assert "knowledge" not in data and "messages" not in data
    assert "CPF 123" not in str(data)


def test_empty_window_and_future_error_fields(institution_env):
    a, _ = institution_env
    data = metrics(a.api, start="2024-02-29", end="2024-02-29")
    assert data["feedback"] == {
        "total": 0,
        "positive": 0,
        "negative": 0,
        "positive_rate": None,
        "negative_rate": None,
    }
    for start, end, fields in (
        ("2026-11-02", "2026-11-01", {"start"}),
        ("2026-11-01", "2026-11-02", {"end"}),
        ("2026-11-02", "2026-11-03", {"start", "end"}),
    ):
        response = a.api.get(
            "/api/institution/analytics/", {"start": start, "end": end}
        )
        assert response.status_code == 400 and set(response.json()) == fields


@pytest.mark.parametrize("channel", ["chat", "widget", "integration"])
def test_private_activity_cannot_be_recovered_for_any_feedback_window_or_assistant(
    institution_env, channel, caplog
):
    a, b = institution_env
    other = Assistant.objects.create(
        institution=a.institution, name="Other", is_active=False
    )
    filters = [
        {"period": period, **({"assistant": assistant.pk} if assistant else {})}
        for period in ("7d", "30d", "90d")
        for assistant in (None, a.assistant, other)
    ]
    filters += [
        {"start": "2026-10-01", "end": "2026-10-01"},
        {"start": "2026-11-01", "end": "2026-11-01", "assistant": other.pk},
    ]
    before = [metrics(a.api, **query) for query in filters]
    for env, assistant in ((a, a.assistant), (a, other), (b, b.assistant)):
        for when in (START - timedelta(days=120), START, NOW, END):
            conv = conversation(env, assistant=assistant, channel=channel)
            message(conv, "user", when)
            message(conv, "assistant", when, content=INSUFFICIENT_CONTEXT_ANSWER)
            message(
                conv,
                "assistant",
                when,
                content="CPF 123... PRIVATE ANSWER",
                sources=[{"document_id": 1}],
            )
            assert a.api.get(f"/api/conversations/{conv.pk}/").status_code == 404
    assert [metrics(a.api, **query) for query in filters] == before
    assert a.api.get("/api/institution/analytics/1/").status_code == 404
    assert "CPF 123" not in caplog.text
    for forbidden in (
        "conversation",
        "message",
        "knowledge",
        "fallback",
        "insufficient",
        "user_id",
        "session",
        "external_user",
        "PRIVATE",
        "CPF 123",
    ):
        assert forbidden not in str(before)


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
    assert metrics(a.api)["feedback"]["total"] == 2
    assert metrics(b.api)["feedback"]["total"] == 20
    assert "AUTHORIZED FEEDBACK COMMENT" not in str(metrics(a.api))
    report = a.api.get("/api/feedback/")
    assert report.status_code == 200 and report.json()["count"] == 2
    assert all(
        row["comment"] == "AUTHORIZED FEEDBACK COMMENT"
        for row in report.json()["results"]
    )
    assert a.member_api.get("/api/feedback/").status_code == 403


def test_only_feedback_is_aggregated_with_legitimate_relationship_joins(
    institution_env, django_assert_num_queries
):
    a, _ = institution_env
    conv = conversation(a)
    for _ in range(40):
        message(conv, "user")
        message(conv, "assistant", content=INSUFFICIENT_CONTEXT_ANSWER)
    for query, count in (({}, 3), ({"assistant": a.assistant.pk}, 4)):
        with (
            django_assert_num_queries(count),
            CaptureQueriesContext(connection) as captured,
        ):
            metrics(a.api, **query)
        aggregates = [
            row["sql"]
            for row in captured
            if any(
                operator in row["sql"]
                for operator in ("COUNT(", "MIN(", "MAX(", "SUM(", "AVG(")
            )
        ]
        assert len(aggregates) == 1
        sql = aggregates[0]
        assert 'FROM "conversations_feedback"' in sql
        assert 'COUNT("conversations_feedback"."id")' in sql
        for row in captured:
            for field in (
                '"content"',
                '"comment"',
                '"sources"',
                "MIN(",
                'COUNT("conversations_message"',
                'COUNT("conversations_conversation"',
            ):
                assert field not in row["sql"]
