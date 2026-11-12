"""Monthly v4 Feedback semantics, protected activity, temporal contract and RBAC."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from apps.accounts.models import User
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
NOW = datetime(2026, 10, 15, 15, 30, tzinfo=UTC)
REPORT_NOW = datetime(2026, 11, 10, tzinfo=UTC)


@pytest.fixture(autouse=True)
def fixed_analytics_clock(monkeypatch):
    monkeypatch.setattr(analytics, "timezone", SimpleNamespace(now=lambda: REPORT_NOW))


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
        "policy_version",
        "month",
        "available_months",
        "publication",
        "utilization",
        "quality",
        "knowledge",
    }
    assert data["definitions_version"] == 4
    assert data["quality"]["feedback_semantics"] == "current_state_by_created_at"
    return data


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
    assert metrics(browser)["quality"]["feedback"]["total"] == 0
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
def test_feedback_state_and_own_denominator(institution_env, positive, negative, rates):
    a, _ = institution_env
    rows = feedback(a, ["positive"] * positive + ["negative"] * negative)
    conv = Conversation.objects.filter(institution=a.institution).first()
    Message.objects.bulk_create(
        [
            Message(conversation=conv, role="assistant", content="Unrated")
            for _ in range(25)
        ]
    )
    Message.objects.filter(pk__in=[row.message_id for row in rows]).update(
        created_at=NOW - timedelta(days=120)
    )
    assert metrics(a.api)["quality"]["feedback"] == {
        "positive": positive,
        "negative": negative,
        "total": len(rows),
        "positive_rate": rates[0],
        "negative_rate": rates[1],
    }


def test_feedback_updates_original_month_and_month_boundaries(institution_env):
    a, _ = institution_env
    for when in [
        datetime(2026, 9, 30, 23, 59, 59, tzinfo=UTC),
        datetime(2026, 10, 1, tzinfo=UTC),
        datetime(2026, 10, 31, 23, 59, 59, tzinfo=UTC),
        datetime(2026, 11, 1, tzinfo=UTC),
    ]:
        feedback(a, ["positive"], when=when)
    rows = feedback(a, ["positive"], when=NOW)
    row = rows[0]
    row.rating = "negative"
    row.save(update_fields=["rating", "updated_at"])
    with timezone.override("America/Bahia"):
        data = metrics(a.api, month="2026-10")
    assert data["quality"]["feedback"] == {
        "total": 3,
        "positive": 2,
        "negative": 1,
        "positive_rate": 0.6667,
        "negative_rate": 0.3333,
    }
    assert data["month"] == "2026-10"


@pytest.mark.parametrize(
    "query",
    [
        "period=7d",
        "start=2026-10-01&end=2026-10-31",
        "assistant=1",
        "institution_id=1",
        "page=1",
        "month=2026-10&month=2026-10",
        "month=2026-1",
        "month=2026-13",
        "month=0000-01",
        "month=2026-11",
        "month=2027-01",
        "month=",
        "month=" + "9" * 10000,
    ],
)
def test_v3_filters_and_invalid_month_rejected_without_echo(institution_env, query):
    response = institution_env[0].api.get(URL + "?" + query)
    assert response.status_code == 400
    assert "no-store" in response["Cache-Control"]
    assert "999999999999999999999999" not in response.content.decode()


def test_old_month_404_and_foreign_assistant_never_selects_scope(institution_env):
    a, b = institution_env
    assert a.api.get(URL, {"month": "2026-09"}).status_code == 404
    for pk in [a.assistant.pk, b.assistant.pk, 2**63 - 1]:
        assert a.api.get(URL, {"assistant": pk}).status_code == 400


def test_feedback_isolation_corrupt_relations_and_private_fields(institution_env):
    a, b = institution_env
    own = feedback(a, ["positive"])[0]
    foreign = feedback(b, ["negative"] * 20)[0]
    Feedback.objects.filter(pk=foreign.pk).update(institution=a.institution)
    user_message = Message.objects.create(
        conversation=own.message.conversation, role="user", content="PRIVATE"
    )
    Feedback.objects.bulk_create(
        [Feedback(institution=a.institution, message=user_message, rating="negative")]
    )
    Feedback.objects.filter(message=user_message).update(created_at=NOW)
    data = metrics(a.api)
    assert data["quality"]["feedback"]["total"] == 1
    assert "PRIVATE" not in str(data)
    assert data["publication"]["state"] == "withheld_by_policy"


def test_flag_off_does_not_calculate_private_activity(institution_env, monkeypatch):
    from apps.institutions import monthly
    from apps.institutions.models import AnalyticsMonthlyPublication

    def forbidden(**kwargs):
        raise AssertionError("Private calculation while release gated")

    monkeypatch.setattr(monthly, "activity_counts", forbidden)
    a, _ = institution_env
    with CaptureQueriesContext(connection) as queries:
        data = metrics(a.api)
    assert data["utilization"]["messages"] == {"state": "withheld_by_policy"}
    assert not AnalyticsMonthlyPublication.objects.exists()
    assert sum('FROM "conversations_feedback"' in q["sql"] for q in queries) == 1
    assert all(
        '"content"' not in q["sql"] and '"comment"' not in q["sql"] for q in queries
    )
