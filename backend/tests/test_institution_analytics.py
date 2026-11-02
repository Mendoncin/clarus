"""BK-019 exact aggregates: Feedback regression, permissions and limited disclosure."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from apps.accounts.models import User
from apps.assistants.models import Assistant
from apps.conversations.models import Conversation, Feedback, Message
from apps.institutions import analytics
from django.core.cache import cache
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from .test_feedback import env as feedback_fixture
from .test_institution_users_api import PASSWORD, api_for
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
feedback_env = feedback_fixture
pytestmark = pytest.mark.django_db
URL = "/api/institution/analytics/"
NOW = datetime(2026, 11, 1, 15, 30, tzinfo=UTC)


@pytest.fixture(autouse=True)
def fixed_analytics_clock(monkeypatch):
    monkeypatch.setattr(analytics, "timezone", SimpleNamespace(now=lambda: NOW))


def feedback(env, ratings, *, when=NOW, assistant=None):
    conversation = Conversation.objects.create(
        institution=env.institution,
        assistant=assistant or env.assistant,
        user=env.member,
    )
    Message.objects.create(
        conversation=conversation, role="user", content="PRIVATE QUESTION"
    )
    messages = Message.objects.bulk_create(
        [
            Message(
                conversation=conversation,
                role="assistant",
                content="PRIVATE ANSWER",
                sources=[
                    {
                        "document_id": 9,
                        "document_name": "PRIVATE SOURCE",
                        "chunk_ids": [7],
                    }
                ],
            )
            for _ in ratings
        ]
    )
    Message.objects.filter(conversation=conversation).update(created_at=when)
    rows = Feedback.objects.bulk_create(
        [
            Feedback(
                institution=env.institution,
                message=message,
                rating=rating,
                comment="PRIVATE COMMENT",
            )
            for message, rating in zip(messages, ratings)
        ]
    )
    Feedback.objects.filter(pk__in=[row.pk for row in rows]).update(created_at=when)
    return rows


def metrics(client, **params):
    response = client.get(URL, params)
    assert response.status_code == 200, response.data
    assert response["Cache-Control"] == "private, no-store"
    data = response.json()
    assert set(data) == {
        "definitions_version",
        "window",
        "scope",
        "conversations",
        "messages",
        "feedback",
        "knowledge",
    }
    assert data["definitions_version"] == 2
    assert set(data["window"]) == {"start", "end_exclusive", "timezone"}
    assert data["window"]["timezone"] == "UTC"
    assert set(data["scope"]) == {"assistant_id"}
    assert set(data["feedback"]) == {
        "positive",
        "negative",
        "total",
        "positive_rate",
        "negative_rate",
    }
    assert set(data["conversations"]) == {"started"}
    assert set(data["messages"]) == {"total", "user", "assistant"}
    assert set(data["knowledge"]) == {
        "fallback_count",
        "fallback_rate",
        "insufficient_context_count",
    }
    assert (
        data["messages"]["total"]
        == data["messages"]["user"] + data["messages"]["assistant"]
    )
    assert data["knowledge"]["fallback_count"] <= data["messages"]["assistant"]
    assert (
        data["knowledge"]["insufficient_context_count"]
        == data["knowledge"]["fallback_count"]
    )
    return data


@pytest.mark.parametrize(
    "positive,negative,rates",
    [
        (0, 0, (None, None)),
        (3, 0, (1, 0)),
        (0, 3, (0, 1)),
        (2, 1, (0.6667, 0.3333)),
        (1, 31, (0.0312, 0.9688)),
    ],
)
def test_feedback_metrics_and_unrated_messages_not_denominator(
    institution_env, positive, negative, rates
):
    a, _ = institution_env
    rows = feedback(a, ["positive"] * positive + ["negative"] * negative)
    conv = Conversation.objects.filter(institution=a.institution).first()
    Message.objects.bulk_create(
        [
            Message(conversation=conv, role="assistant", content="Unrated")
            for _ in range(25)
        ]
    )
    Message.objects.filter(conversation=conv, content="Unrated").update(created_at=NOW)
    # Feedback creation, rather than the evaluated Message's creation, selects the window.
    Message.objects.filter(pk__in=[row.message_id for row in rows]).update(
        created_at=NOW - timedelta(days=120)
    )
    values = metrics(a.api)["feedback"]
    assert values == {
        "positive": positive,
        "negative": negative,
        "total": len(rows),
        "positive_rate": rates[0],
        "negative_rate": rates[1],
    }
    assert values["positive"] + values["negative"] == values["total"]
    if rows:
        assert sum((values["positive_rate"], values["negative_rate"])) == pytest.approx(
            1
        )


@pytest.mark.parametrize("period,days", [("7d", 7), ("30d", 30), ("90d", 90)])
def test_presets_exact_utc_boundaries_and_default(institution_env, period, days):
    a, _ = institution_env
    start = NOW.replace(hour=0, minute=0) - timedelta(days=days - 1)
    end = NOW.replace(hour=0, minute=0) + timedelta(days=1)
    for when in (
        start - timedelta(microseconds=1),
        start,
        end - timedelta(microseconds=1),
        end,
    ):
        feedback(a, ["positive"], when=when)
    with timezone.override("America/Bahia"):
        data = metrics(a.api, period=period)
    assert data["window"] == {
        "start": start.isoformat().replace("+00:00", "Z"),
        "end_exclusive": end.isoformat().replace("+00:00", "Z"),
        "timezone": "UTC",
    }
    assert data["feedback"]["total"] == 2
    if period == "30d":
        assert metrics(a.api) == data


def test_custom_leap_day_inclusive_end_and_366_day_limit(institution_env):
    a, _ = institution_env
    for when in (
        datetime(2024, 2, 29, tzinfo=UTC),
        datetime(2024, 2, 29, 23, 59, 59, tzinfo=UTC),
        datetime(2024, 3, 1, tzinfo=UTC),
    ):
        feedback(a, ["positive"], when=when)
    result = metrics(a.api, start="2024-02-29", end="2024-02-29")
    assert result["feedback"]["total"] == 2
    assert result["window"] == {
        "start": "2024-02-29T00:00:00Z",
        "end_exclusive": "2024-03-01T00:00:00Z",
        "timezone": "UTC",
    }
    assert (
        metrics(a.api, start="2024-01-01", end="2024-12-31")["feedback"]["total"] == 3
    )


def test_rating_updates_change_original_created_period_not_updated_period(
    institution_env,
):
    a, _ = institution_env
    old = feedback(a, ["positive"], when=datetime(2026, 10, 1, tzinfo=UTC))[0]
    old.rating = "negative"
    old.save(update_fields=["rating", "updated_at"])
    Feedback.objects.filter(pk=old.pk).update(updated_at=NOW)
    old.refresh_from_db()
    assert old.updated_at == NOW
    assert metrics(a.api, start="2026-10-01", end="2026-10-01")["feedback"] == {
        "positive": 0,
        "negative": 1,
        "total": 1,
        "positive_rate": 0,
        "negative_rate": 1,
    }
    assert metrics(a.api, period="7d")["feedback"]["total"] == 0


@pytest.mark.parametrize(
    "query",
    [
        "period=1d",
        "period=",
        "period=30D",
        "period=%2030d",
        "start=2024-01-01",
        "end=2024-01-01",
        "start=2024-01-01&end=2024-01-02&period=7d",
        "start=no&end=2024-01-01",
        "start=2024-1-01&end=2024-01-02",
        "start=2023-02-29&end=2023-03-01",
        "start=2024-02-30&end=2024-03-01",
        "start=2026-11-02&end=2026-11-02",
        "start=2026-10-01&end=2026-11-02",
        "start=2024-02-02&end=2024-02-01",
        "start=2024-01-01&end=2025-01-01",
        "start=0000-01-01&end=2024-01-01",
        "start=&end=",
        "institution_id=1",
        "user=1",
        "channel=widget",
        "page=1",
        "period=7d&period=90d",
        "period=7d&period=7d",
        "assistant=1&assistant=2",
        "start=2024-01-01&start=2024-01-02&end=2024-01-02",
        "assistant=",
        "assistant=abc",
        "assistant=0",
        "assistant=-1",
        "assistant=1.5",
        "assistant=9223372036854775808",
        "assistant=" + "9" * 10000,
        "assistant=%D9%A1",
        "assistant=%2B1",
        "assistant=01",
    ],
)
def test_invalid_filters_rejected_without_echoing_input(institution_env, query):
    response = institution_env[0].api.get(URL + "?" + query)
    assert response.status_code == 400
    assert "no-store" in response["Cache-Control"]
    assert "999999999999999999999999" not in response.content.decode()


def test_assistant_and_tenant_scope_foreign_and_missing_indistinguishable(
    institution_env,
):
    a, b = institution_env
    second = Assistant.objects.create(
        institution=a.institution, name="Other", is_active=False
    )
    feedback(a, ["positive"] * 8 + ["negative"] * 2)
    feedback(a, ["negative"] * 3, assistant=second)
    baseline = metrics(a.api)
    feedback(b, ["negative"] * 500)
    assert metrics(a.api) == baseline
    assert baseline["feedback"]["total"] == 13
    assert metrics(b.api)["feedback"]["total"] == 500
    assert metrics(a.api, assistant=a.assistant.pk)["feedback"]["total"] == 10
    assert metrics(a.api, assistant=second.pk)["feedback"]["negative"] == 3
    responses = [
        a.api.get(URL, {"assistant": pk}) for pk in (b.assistant.pk, 2**63 - 1)
    ]
    assert all(response.status_code == 404 for response in responses)
    assert responses[0].json() == responses[1].json()


def test_defense_in_depth_excludes_inconsistent_feedback_targets(institution_env):
    a, b = institution_env
    own = feedback(a, ["positive"])[0]
    foreign = feedback(b, ["negative"])[0]
    # Bulk writes bypass model validation, simulating inconsistent legacy/imported data.
    Feedback.objects.filter(pk=foreign.pk).update(institution=a.institution)
    user_message = Message.objects.create(
        conversation=own.message.conversation, role="user", content="PRIVATE"
    )
    Feedback.objects.bulk_create(
        [Feedback(institution=a.institution, message=user_message, rating="negative")]
    )
    Feedback.objects.filter(message=user_message).update(created_at=NOW)
    assert metrics(a.api)["feedback"]["total"] == 1


def test_bounded_queries_preserve_feedback_aggregates_without_content_projection(
    institution_env, django_assert_num_queries
):
    a, _ = institution_env
    for size in (1, 100):
        feedback(a, ["positive"] * size)
        with django_assert_num_queries(5), CaptureQueriesContext(connection) as queries:
            metrics(a.api)
        aggregate = [
            query["sql"]
            for query in queries
            if 'FROM "conversations_feedback"' in query["sql"]
        ]
        assert len(aggregate) == 1
        sql = aggregate[0]
        assert 'COUNT("conversations_feedback"."id")' in sql
        for forbidden in (
            '"comment"',
            '"content"',
            '"sources"',
            'COUNT("conversations_message"',
            'COUNT("conversations_conversation"',
            "GROUP BY",
        ):
            assert forbidden not in sql
        with django_assert_num_queries(6):
            metrics(a.api, assistant=a.assistant.pk)


def test_permissions_real_session_and_read_only_contract(institution_env):
    a, _ = institution_env
    assert APIClient().get(URL).status_code == 401
    for scheme in ("Widget", "IntegrationSession"):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"{scheme} invalid-test-token")
        assert client.get(URL).status_code == 401
    assert a.member_api.get(URL).status_code == 403
    staff = User.objects.create_user(
        "analytics-staff@example.com", PASSWORD, is_staff=True, is_superuser=True
    )
    assert api_for(staff).get(URL).status_code == 403
    browser = Client(enforce_csrf_checks=True)
    browser.get("/login/")
    assert (
        browser.post(
            "/login/",
            {
                "username": a.admin.email,
                "password": PASSWORD,
                "csrfmiddlewaretoken": browser.cookies["csrftoken"].value,
            },
        ).status_code
        == 302
    )
    assert metrics(browser)["feedback"]["total"] == 0
    assert a.api.post(URL, {}).status_code == 405
    assert a.api.patch(URL, {}).status_code == 405
    a.institution.is_active = False
    a.institution.save(update_fields=["is_active"])
    assert a.api.get(URL).status_code == browser.get(URL).status_code == 403
    a.institution.is_active = True
    a.institution.save(update_fields=["is_active"])
    a.admin.is_active = False
    a.admin.save(update_fields=["is_active"])
    assert a.api.get(URL).status_code == browser.get(URL).status_code == 401


@pytest.mark.parametrize("limit", [30, 2])
def test_dedicated_throttle_per_user_and_no_generation_buckets(
    institution_env, monkeypatch, limit
):
    a, b = institution_env
    monkeypatch.setattr(SimpleRateThrottle, "timer", staticmethod(lambda: 1000))
    assert SimpleRateThrottle.THROTTLE_RATES["institution_analytics"] == "30/min"
    monkeypatch.setattr(
        SimpleRateThrottle,
        "THROTTLE_RATES",
        {**SimpleRateThrottle.THROTTLE_RATES, "institution_analytics": f"{limit}/min"},
    )
    scopes = [
        "widget_messages_session",
        "widget_messages_ip",
        "widget_messages_assistant",
        "integration_messages_session",
        "integration_messages_identity",
        "integration_messages_assistant",
        "conversation_messages",
    ]
    keys = [f"throttle_{scope}_{a.admin.pk}" for scope in scopes]
    for key in keys:
        cache.set(key, [999], 120)
    before = {key: cache.get(key) for key in keys}
    for _ in range(limit):
        assert a.api.get(URL).status_code == 200
    rejected = a.api.get(URL)
    assert rejected.status_code == 429 and rejected["Retry-After"] == "60"
    assert rejected["Cache-Control"] == "private, no-store"
    assert b.api.get(URL).status_code == 200
    replacement = User.objects.create_user(
        "analytics-admin2@example.com",
        PASSWORD,
        institution=a.institution,
        role="admin",
    )
    assert api_for(replacement).get(URL).status_code == 200
    assert {key: cache.get(key) for key in keys} == before


def test_exact_counts_disclose_activity_but_never_content_or_record_access(
    institution_env,
):
    a, b = institution_env
    second = Assistant.objects.create(institution=a.institution, name="Other")
    feedback(a, ["positive", "negative"])
    for index in range(4):
        owner = User.objects.create_user(
            f"controlled-analytics{index}@example.com",
            institution=a.institution,
            role="member",
        )
        for _ in range(index + 1):
            known = Conversation.objects.create(
                institution=a.institution, assistant=a.assistant, user=owner
            )
            Message.objects.bulk_create(
                [
                    Message(
                        conversation=known,
                        role=role,
                        content="KNOWN CONTROLLED ACTIVITY",
                    )
                    for role in ("user", "assistant")
                ]
            )
            Conversation.objects.filter(pk=known.pk).update(
                created_at=NOW, updated_at=NOW
            )
            Message.objects.filter(conversation=known).update(created_at=NOW)
    filters = [
        {"period": period, **({"assistant": pk} if pk else {})}
        for period in ("7d", "30d", "90d")
        for pk in (None, a.assistant.pk, second.pk)
    ]
    before = [metrics(a.api, **query) for query in filters]
    for env in (a, b):
        for assistant in [a.assistant, second] if env == a else [b.assistant]:
            conv = Conversation.objects.create(
                institution=env.institution, assistant=assistant, user=env.member
            )
            Message.objects.bulk_create(
                [
                    Message(
                        conversation=conv,
                        role=role,
                        content="PRIVATE QUESTION ANSWER",
                        sources=[],
                    )
                    for _ in range(11)
                    for role in ("user", "assistant")
                ]
            )
            Conversation.objects.filter(pk=conv.pk).update(
                created_at=NOW, updated_at=NOW
            )
            Message.objects.filter(conversation=conv).update(created_at=NOW)
            assert a.api.get(f"/api/conversations/{conv.pk}/").status_code == 404
    after = [metrics(a.api, **query) for query in filters]
    for previous, current, query in zip(before, after, filters):
        assert current["feedback"] == previous["feedback"]
        assert current["conversations"]["started"] == previous["conversations"][
            "started"
        ] + (2 if "assistant" not in query else 1)
        assert current["messages"]["total"] == previous["messages"]["total"] + (
            44 if "assistant" not in query else 22
        )
    for data in before:
        text = str(data).lower()
        for forbidden in (
            "conversation_id",
            "message_id",
            "user_id",
            "user_activity",
            "last_activity",
            "private",
            "comment",
            "external_user",
            "widget",
            "integration",
            "email",
        ):
            assert forbidden not in text


def test_widget_and_employee_integration_counts_grant_no_record_access(feedback_env):
    e = feedback_env
    for client in (e.widget_client, e.integration_client):
        assert client.get(URL).status_code == 401
    filters = [
        {"period": period, **({"assistant": e.assistant.pk} if filtered else {})}
        for period in ("7d", "30d", "90d")
        for filtered in (False, True)
    ]
    for index, channel in enumerate(e.channels.values()):
        row = Feedback.objects.create(
            institution=e.institution,
            message=channel.message,
            rating="positive" if index != 1 else "negative",
            comment="PRIVATE COMMENT",
        )
        Feedback.objects.filter(pk=row.pk).update(created_at=NOW)
        channel.conversation.messages.update(created_at=NOW)
    before = [metrics(e.client, **query) for query in filters]
    for channel in e.channels.values():
        Message.objects.bulk_create(
            [
                Message(
                    conversation=channel.conversation,
                    role=role,
                    content="PRIVATE EMPLOYEE CONTENT",
                    sources=[],
                )
                for _ in range(12)
                for role in ("user", "assistant")
            ]
        )
        Message.objects.filter(conversation=channel.conversation).update(created_at=NOW)
    assert all(data["feedback"]["total"] == 3 for data in before)
    after = [metrics(e.client, **query) for query in filters]
    for previous, current in zip(before, after):
        assert current["feedback"] == previous["feedback"]
        assert current["messages"]["user"] == previous["messages"]["user"] + 36
        assert (
            current["messages"]["assistant"] == previous["messages"]["assistant"] + 36
        )
        assert "PRIVATE EMPLOYEE CONTENT" not in str(current)
        assert "PRIVATE COMMENT" not in str(current)
    e.rag.assert_not_called()
