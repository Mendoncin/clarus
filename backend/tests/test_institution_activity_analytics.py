"""Quantitative BK-019: exact aggregates without content or owner drilldown."""

import json
from datetime import timedelta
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


@pytest.mark.parametrize("channel", ["chat", "widget", "integration"])
def test_empty_then_first_question_defines_start_not_conversation_row(
    institution_env, channel
):
    a, _ = institution_env
    empty = conversation(a, channel=channel)
    future = conversation(a, channel=channel)
    message(future, "user", END)  # Row exists now, but first question is outside.
    older = conversation(a, channel=channel, created=START - timedelta(days=10))
    message(
        older, "assistant", START - timedelta(days=1)
    )  # Never use first Message of any role.
    message(older, "user", START)
    message(older, "user", NOW)
    assert metrics(a.api)["conversations"] == {"started": 1}
    assert metrics(a.api)["messages"] == {"total": 2, "user": 2, "assistant": 0}
    message(empty, "user", NOW)
    assert metrics(a.api)["conversations"] == {"started": 2}


def test_first_user_is_computed_over_full_history_and_exact_boundaries(institution_env):
    a, _ = institution_env
    for first, extra in (
        (START - timedelta(microseconds=1), NOW),
        (START, NOW),
        (END - timedelta(microseconds=1), None),
        (END, None),
    ):
        conv = conversation(a, created=NOW)
        message(conv, "user", first)
        if extra:
            message(conv, "user", extra)
    assistant_only = conversation(a)
    message(assistant_only, "assistant")
    data = metrics(a.api)
    assert data["conversations"] == {"started": 2}
    assert data["messages"] == {"total": 5, "user": 4, "assistant": 1}


def test_first_persisted_question_counts_even_when_generation_fails(
    institution_env, monkeypatch
):
    a, _ = institution_env
    conv = conversation(a, created=START - timedelta(days=40))

    def failed(**kwargs):
        raise GenerationError("generation_failed")

    monkeypatch.setattr(turns, "answer_question", failed)
    response = a.member_api.post(
        f"/api/conversations/{conv.pk}/messages/",
        {"content": "CPF 123..."},
        format="json",
    )
    assert response.status_code == 502
    assert list(conv.messages.values_list("role", flat=True)) == ["user"]
    conv.messages.update(created_at=NOW)
    data = metrics(a.api)
    assert data["conversations"] == {"started": 1}
    assert data["messages"] == {"total": 1, "user": 1, "assistant": 0}
    assert data["knowledge"] == {
        "fallback_count": 0,
        "fallback_rate": None,
        "insufficient_context_count": 0,
    }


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
def test_all_channel_statuses_and_persistence_feed_same_analytics(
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
    data = metrics(e.client)
    assert data["messages"] == {
        "total": 1 + int(success),
        "user": 1,
        "assistant": int(success),
    }
    assert data["knowledge"] == {
        "fallback_count": int(outcome == "fallback"),
        "fallback_rate": (1.0 if outcome == "fallback" else 0.0) if success else None,
        "insufficient_context_count": int(outcome == "fallback"),
    }
    assert (
        data["conversations"]["started"] == 0
    )  # A subsequent turn is not a new start.


def test_multiple_assistants_two_tenants_exact_metrics_and_no_content(
    institution_env, caplog
):
    a, b = institution_env
    second = Assistant.objects.create(
        institution=a.institution, name="Inactive", is_active=False
    )
    for env, amount in ((a, 2), (b, 20)):
        for _ in range(amount):
            conv = conversation(env, created=START - timedelta(days=90))
            message(conv, "user")
            response = message(conv, "assistant", content=INSUFFICIENT_CONTEXT_ANSWER)
            message(
                conv,
                "assistant",
                content="Não encontrei detalhes. CPF 123...",
                sources=[{"document_id": 1}],
            )
            row = Feedback.objects.create(
                institution=env.institution,
                message=response,
                rating="positive",
                comment="PRIVATE COMMENT",
            )
            Feedback.objects.filter(pk=row.pk).update(created_at=NOW)
    additional = conversation(a, assistant=second)
    message(additional, "user")  # Failed turn, no answer and no Feedback.
    data = metrics(a.api)
    assert data["conversations"] == {"started": 3}
    assert data["messages"] == {"total": 7, "user": 3, "assistant": 4}
    assert data["feedback"] == {
        "positive": 2,
        "negative": 0,
        "total": 2,
        "positive_rate": 1,
        "negative_rate": 0,
    }
    assert data["knowledge"] == {
        "fallback_count": 2,
        "fallback_rate": 0.5,
        "insufficient_context_count": 2,
    }
    filtered = metrics(a.api, assistant=second.pk)
    assert filtered["conversations"]["started"] == 1
    assert filtered["messages"] == {"total": 1, "user": 1, "assistant": 0}
    assert (
        filtered["feedback"]["total"] == 0
        and filtered["knowledge"]["fallback_rate"] is None
    )
    other = metrics(b.api)
    assert other["conversations"] == {"started": 20}
    assert other["messages"] == {"total": 60, "user": 20, "assistant": 40}
    assert other["feedback"]["total"] == 20
    assert other["knowledge"] == {
        "fallback_count": 20,
        "fallback_rate": 0.5,
        "insufficient_context_count": 20,
    }
    assert a.api.get(f"/api/conversations/{additional.pk}/").status_code == 404
    for private in (
        "CPF 123",
        "PRIVATE COMMENT",
        "PRIVATE SOURCE",
        "external_user_id",
        "user_id",
        "conversation_id",
        "message_id",
        "metadata",
        "by_channel",
    ):
        assert private not in str(data) and private not in caplog.text


@pytest.mark.parametrize("period,days", [("7d", 7), ("30d", 30), ("90d", 90)])
def test_all_metrics_share_window_and_fallback_alias_without_feedback_multiplication(
    institution_env, period, days
):
    a, _ = institution_env
    start = NOW.replace(hour=0, minute=0) - timedelta(days=days - 1)
    for when in (
        start - timedelta(microseconds=1),
        start,
        END - timedelta(microseconds=1),
        END,
    ):
        conv = conversation(a)
        message(conv, "user", when)
        fallback = message(conv, "assistant", when, content=INSUFFICIENT_CONTEXT_ANSWER)
        message(conv, "assistant", when, content="Ordinary")
        row = Feedback.objects.create(
            institution=a.institution, message=fallback, rating="negative"
        )
        Feedback.objects.filter(pk=row.pk).update(created_at=when)
    data = metrics(a.api, period=period)
    assert data["conversations"]["started"] == 2
    assert data["messages"] == {"total": 6, "user": 2, "assistant": 4}
    assert data["feedback"]["total"] == 2
    assert data["knowledge"] == {
        "fallback_count": 2,
        "fallback_rate": 0.5,
        "insufficient_context_count": 2,
    }


def test_empty_window_and_future_error_fields(institution_env):
    a, _ = institution_env
    data = metrics(a.api, start="2024-02-29", end="2024-02-29")
    assert data["conversations"] == {"started": 0}
    assert data["messages"] == {"total": 0, "user": 0, "assistant": 0}
    assert data["knowledge"] == {
        "fallback_count": 0,
        "fallback_rate": None,
        "insufficient_context_count": 0,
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


@pytest.mark.parametrize(
    "fallback,total,expected", [(1, 3, 0.3333), (1, 32, 0.0312), (0, 3, 0)]
)
def test_fallback_precision_and_feedback_independent_denominator(
    institution_env, fallback, total, expected
):
    a, _ = institution_env
    conv = conversation(a)
    for index in range(total):
        message(
            conv,
            "assistant",
            content=INSUFFICIENT_CONTEXT_ANSWER if index < fallback else "Ordinary",
        )
    data = metrics(a.api)
    assert data["conversations"]["started"] == 0
    assert data["messages"] == {"total": total, "user": 0, "assistant": total}
    assert data["feedback"]["total"] == 0 and data["feedback"]["positive_rate"] is None
    assert data["knowledge"] == {
        "fallback_count": fallback,
        "fallback_rate": expected,
        "insufficient_context_count": fallback,
    }


def test_representative_aggregate_query_plans(
    institution_env, django_assert_num_queries
):
    a, b = institution_env
    for env, size in ((a, 1000), (b, 3000)):
        convs = Conversation.objects.bulk_create(
            [
                Conversation(
                    institution=env.institution,
                    assistant=env.assistant,
                    user=env.member,
                )
                for _ in range(size)
            ]
        )
        rows = Message.objects.bulk_create(
            [
                Message(conversation=conv, role=role, content=content, sources=[])
                for conv in convs
                for role, content in (
                    ("user", "CPF 123..."),
                    ("user", "Private follow-up"),
                    ("assistant", INSUFFICIENT_CONTEXT_ANSWER),
                    ("assistant", "Ordinary answer"),
                )
            ]
        )
        Message.objects.filter(conversation__institution=env.institution).update(
            created_at=NOW
        )
        ratings = Feedback.objects.bulk_create(
            [
                Feedback(
                    institution=env.institution,
                    message=row,
                    rating="positive",
                    comment="PRIVATE COMMENT",
                )
                for row in rows
                if row.role == "assistant"
            ][: size // 5]
        )
        Feedback.objects.filter(pk__in=[row.pk for row in ratings]).update(
            created_at=NOW
        )
    with connection.cursor() as cursor:
        for table in (
            "conversations_conversation",
            "conversations_message",
            "conversations_feedback",
        ):
            cursor.execute(f"ANALYZE {table}")
    with django_assert_num_queries(3), CaptureQueriesContext(connection) as queries:
        data = analytics.feedback_analytics(
            institution_id=a.institution.pk, start=START, end_exclusive=END
        )
    assert data["conversations"]["started"] == 1000
    assert data["messages"] == {"total": 4000, "user": 2000, "assistant": 2000}
    assert (
        data["knowledge"]["fallback_count"] == 1000 and data["feedback"]["total"] == 200
    )

    def nodes(plan):
        yield plan
        for child in plan.get("Plans", []):
            yield from nodes(child)

    for query in queries:
        sql = query["sql"]
        assert "SELECT" in sql and "COUNT(" in sql
        assert "institution_id" in sql
        # Only aggregate SELECTs; the fallback text is a static FILTER predicate.
        assert 'SELECT "conversations_message"."content"' not in sql
        assert '"comment"' not in sql
        with connection.cursor() as cursor:
            cursor.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql)
            result = cursor.fetchone()[0][0]
        all_nodes = list(nodes(result["Plan"]))
        print(
            "analytics_plan "
            + json.dumps(
                {
                    "metric": "feedback"
                    if 'FROM "conversations_feedback"' in sql
                    else "conversations"
                    if "MIN(" in sql
                    else "messages",
                    "execution_ms": result["Execution Time"],
                    "nodes": sorted({node["Node Type"] for node in all_nodes}),
                    "indexes": sorted(
                        {
                            node["Index Name"]
                            for node in all_nodes
                            if "Index Name" in node
                        }
                    ),
                    "shared_hit_blocks": result["Plan"].get("Shared Hit Blocks", 0),
                }
            )
        )
