from datetime import timedelta

import pytest
from apps.accounts.models import User
from apps.assistants.models import Assistant
from apps.conversations.models import Conversation, Feedback, Message, WidgetSession
from apps.documents.models import Chunk, Document
from apps.institutions.models import Institution
from apps.integrations.models import Integration
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture

pytestmark = pytest.mark.django_db
URL = "/api/institution/summary/"


def previous_month():
    end = timezone.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return (end - timedelta(days=1)).replace(day=1), end


def conversation(env, user=None, **kwargs):
    return Conversation.objects.create(
        institution=env.institution, assistant=env.assistant, user=user, **kwargs
    )


def test_empty_summary_zero_safe_and_no_activity_timestamps(
    institution_env, django_assert_num_queries
):
    a, _ = institution_env
    # Token + user/institution authentication queries, then fixed summary queries.
    response = a.api.get(URL)
    assert response.status_code == 200 and "no-store" in response["Cache-Control"]
    data = response.json()
    assert data["assistants"] == {
        "total": 1,
        "active": 1,
        "inactive": 0,
    }
    assert all(value == 0 for value in data["documents"].values())
    assert set(data) == {
        "assistants",
        "documents",
        "integrations",
        "feedback_30_days",
        "attention",
        "stuck_after_minutes",
    }
    assert data["attention"] == []  # An unpublished Widget is normal configuration.
    assert "last_activity" not in str(data)
    # No queries of private Conversations or Messages, regardless of row count.
    with django_assert_num_queries(9), CaptureQueriesContext(connection) as queries:
        a.api.get(URL)
    assert not any(
        '"conversations_conversation"' in query["sql"]
        or '"conversations_message"' in query["sql"]
        for query in queries
    )


def test_operational_counts_safe_classification_and_two_tenant_isolation(
    institution_env,
):
    a, b = institution_env
    for env in (a, b):
        for status in Document.Status.values:
            Document.objects.create(
                institution=env.institution,
                assistant=env.assistant,
                name=f"{env.institution.slug}-{status}",
                status=status,
                processed_text="SECRET DOCUMENT" if status == "ready" else "",
                processing_error="internal_error" if status == "failed" else "",
            )
        Document.objects.filter(
            institution=env.institution, status="processing"
        ).update(updated_at=timezone.now() - timedelta(minutes=31))
        Integration.objects.create(
            institution=env.institution, assistant=env.assistant, name="Portal"
        )
    # B differs substantially and must never affect A's counts or operational items.
    Document.objects.bulk_create(
        [
            Document(institution=b.institution, assistant=b.assistant, name="Foreign")
            for _ in range(15)
        ]
    )
    result = a.api.get(URL, {"institution_id": b.institution.pk}).json()
    assert result["documents"] == {
        "total": 4,
        "pending": 1,
        "processing": 1,
        "ready": 1,
        "failed": 1,
        "pending_without_file": 1,
        "ready_without_chunks": 1,
        "potentially_stuck": 1,
    }
    assert result["integrations"] == {"total": 1, "active": 0, "inactive": 1}
    docs = [item for item in result["attention"] if item["resource"] == "document"]
    assert {item["reason"] for item in docs} == {
        "processing_failed",
        "pending_without_file",
        "ready_without_chunks",
        "potentially_stuck",
    }
    assert {item["id"] for item in docs} == set(
        Document.objects.filter(institution=a.institution).values_list("id", flat=True)
    )
    assert not any(
        value in str(result)
        for value in (
            "SECRET DOCUMENT",
            "processed_text",
            "storage",
            "traceback",
            "embedding",
        )
    )
    ready = Document.objects.get(institution=a.institution, status="ready")
    Chunk.objects.create(
        institution=a.institution,
        document=ready,
        position=0,
        text="SECRET CHUNK",
        embedding=[0.0] * 1536,
        embedding_model="test",
    )
    assert a.api.get(URL).json()["documents"]["ready_without_chunks"] == 0
    for _ in range(12):
        Document.objects.create(
            institution=a.institution, assistant=a.assistant, name="No file"
        )
    assert len(a.api.get(URL).json()["attention"]) == 10


def test_four_controlled_accounts_cannot_recover_fifth_users_private_activity(
    institution_env,
):
    a, b = institution_env
    # Reproduce the former disclosure condition: four known people and one target.
    start, _ = previous_month()
    for index in range(4):
        user = User.objects.create_user(
            f"controlled{index}@example.com", institution=a.institution, role="member"
        )
        for _ in range(index + 1):
            conv = conversation(a, user)
            Conversation.objects.filter(pk=conv.pk).update(
                created_at=start + timedelta(days=1)
            )
    # Vary target activity across periods and all three ownership modes. No Feedback
    # is submitted: its separately authorized reporting contract is independent.
    widget = WidgetSession.objects.create(
        institution=a.institution,
        assistant=a.assistant,
        token_hash="a" * 64,
        expires_at=timezone.now() + timedelta(days=1),
    )
    integration = Integration.objects.create(
        institution=a.institution, assistant=a.assistant, name="External"
    )
    baseline = a.api.get(URL).json()
    target = conversation(a, a.member)
    Conversation.objects.filter(pk=target.pk).update(
        created_at=start + timedelta(days=1)
    )
    assert a.api.get(URL).json() == baseline
    for env, owner in (
        (a, {"user": a.member}),
        (b, {"user": b.member}),
        (a, {"widget_session": widget}),
        (a, {"integration": integration, "external_user_id": "PRIVATE EXTERNAL"}),
    ):
        for _ in range(1 if "widget_session" in owner else 7):
            conv = conversation(env, **owner)
            Message.objects.create(
                conversation=conv, role="user", content="PRIVATE QUESTION"
            )
            Message.objects.create(
                conversation=conv, role="assistant", content="PRIVATE ANSWER"
            )
        assert a.api.get(URL).json() == baseline
    for query in (
        {"days": 7},
        {"days": 30},
        {"assistant": b.assistant.pk},
        {"start": "2020-01-01"},
        {"channel": "chat", "user": a.member.pk},
        {"institution_id": b.institution.pk},
    ):
        assert a.api.get(URL, query).json() == baseline
    assert set(baseline) == {
        "assistants",
        "documents",
        "integrations",
        "feedback_30_days",
        "attention",
        "stuck_after_minutes",
    }
    for private in (
        "conversation",
        "message",
        "last_activity",
        "active_users",
        "PRIVATE",
    ):
        assert private not in str(baseline)
    assert a.api.get(f"/api/conversations/{target.public_id}/").status_code == 404
    assert (
        a.member_api.get(f"/api/conversations/{target.public_id}/").status_code == 200
    )


def test_unpublished_widget_not_warning_and_attention_order_stays_bounded(
    institution_env,
):
    a, b = institution_env
    assert a.api.get(URL).json()["attention"] == []
    assert (
        a.api.patch(
            f"/api/assistants/{a.assistant.pk}/", {"widget_enabled": True}
        ).status_code
        == 200
    )
    assert (
        a.api.get(f"/api/assistants/{a.assistant.pk}/").json()["widget_enabled"] is True
    )
    assert a.api.get(URL).json()["attention"] == []
    assert (
        a.api.patch(
            f"/api/assistants/{a.assistant.pk}/", {"widget_enabled": False}
        ).status_code
        == 200
    )
    a.assistant.refresh_from_db()
    assert a.assistant.is_active and not a.assistant.widget_enabled
    assert a.api.get(URL).json()["attention"] == []
    inactive = Assistant.objects.create(
        institution=a.institution, name="Inactive", is_active=False
    )
    integration = Integration.objects.create(
        institution=a.institution, assistant=a.assistant, name="Inactive integration"
    )
    foreign = Assistant.objects.create(
        institution=b.institution, name="Foreign inactive", is_active=False
    )
    docs = [
        Document.objects.create(
            institution=a.institution, assistant=a.assistant, name=str(i)
        )
        for i in range(9)
    ]
    rows = a.api.get(URL).json()["attention"]
    assert [(row["resource"], row["id"]) for row in rows] == [
        *(("document", doc.pk) for doc in docs),
        ("assistant", inactive.pk),
    ]
    docs[-1].delete()
    rows = a.api.get(URL).json()["attention"]
    assert [(row["resource"], row["id"]) for row in rows][-2:] == [
        ("assistant", inactive.pk),
        ("integration", integration.pk),
    ]
    assert not any(
        row["resource"] == "assistant" and row["id"] == foreign.pk for row in rows
    )
    assert a.api.get(URL).json()["assistants"] == {
        "total": 2,
        "active": 1,
        "inactive": 1,
    }


def test_feedback_uses_creation_last_thirty_days_and_is_scoped(institution_env):
    a, b = institution_env
    for env in (a, b):
        conv = conversation(env, env.member)
        for rating in ("positive", "negative"):
            msg = Message.objects.create(
                conversation=conv, role="assistant", content="PRIVATE"
            )
            Feedback.objects.create(
                institution=env.institution,
                message=msg,
                rating=rating,
                comment="INTENTIONAL FEEDBACK",
            )
    old = Feedback.objects.filter(institution=a.institution, rating="negative")
    old.update(created_at=timezone.now() - timedelta(days=31))
    assert a.api.get(URL).json()["feedback_30_days"] == {
        "positive": 1,
        "negative": 0,
        "total": 1,
    }
    assert a.member_api.get(URL).status_code == 403
    Institution.objects.filter(pk=a.institution.pk).update(is_active=False)
    assert a.api.get(URL).status_code == 403
