from datetime import timedelta

import pytest
from apps.accounts.models import User
from apps.conversations.models import Conversation, Feedback, Message, WidgetSession
from apps.documents.models import Chunk, Document
from apps.institutions.models import Institution
from apps.integrations.models import Integration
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
        "widget_disabled": 1,
    }
    assert all(value == 0 for value in data["documents"].values())
    assert data["conversations"]["chat"] == {"count": 0, "disclosure": "empty"}
    assert data["conversations"]["widget"]["count"] is None
    assert data["conversations"]["integration"]["count"] is None
    assert "last_activity" not in str(data)
    # Eight fixed SQL queries plus Token/institution authentication, independent of rows.
    with django_assert_num_queries(10):
        a.api.get(URL)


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


def test_privacy_suppresses_distinct_people_not_number_of_conversations(
    institution_env,
):
    a, b = institution_env
    start, _ = previous_month()
    for _ in range(12):
        conv = conversation(a, a.member)
        Conversation.objects.filter(pk=conv.pk).update(
            created_at=start + timedelta(days=1)
        )
    foreign = conversation(b, b.member)
    Conversation.objects.filter(pk=foreign.pk).update(
        created_at=start + timedelta(days=1)
    )
    data = a.api.get(URL).json()["conversations"]
    assert data["chat"] == {"count": None, "disclosure": "suppressed"}
    # No totals/subtotals or overlapping windows to reconstruct the small value.
    assert set(data) == {
        "policy",
        "window_start",
        "window_end",
        "chat",
        "widget",
        "integration",
    }
    assert data["widget"]["count"] is data["integration"]["count"] is None
    for query in (
        {"days": 7},
        {"days": 30},
        {"assistant": b.assistant.pk},
        {"start": "2020-01-01"},
        {"channel": "chat", "user": a.member.pk},
    ):
        assert a.api.get(URL, query).json()["conversations"] == data


def test_sufficient_activity_single_closed_window_no_owner_or_content(institution_env):
    a, b = institution_env
    start, end = previous_month()
    for index in range(5):
        user = User.objects.create_user(
            f"participant{index}@example.com", institution=a.institution, role="member"
        )
        conv = conversation(a, user)
        Conversation.objects.filter(pk=conv.pk).update(
            created_at=start + timedelta(days=1)
        )
        Message.objects.create(
            conversation=conv, role="user", content="PRIVATE QUESTION"
        )
    conversation(a, a.member)  # Current month excluded.
    widget = WidgetSession.objects.create(
        institution=a.institution,
        assistant=a.assistant,
        token_hash="a" * 64,
        expires_at=timezone.now() + timedelta(days=1),
    )
    conversation(a, widget_session=widget)
    external = Integration.objects.create(
        institution=a.institution, assistant=a.assistant, name="External"
    )
    conversation(a, integration=external, external_user_id="SECRET EXTERNAL")
    body = a.api.get(URL).json()
    assert body["conversations"]["chat"] == {"count": 5, "disclosure": "disclosed"}
    text = str(body)
    for private in (
        "PRIVATE QUESTION",
        "SECRET EXTERNAL",
        "external_user_id",
        "widget_session",
        "owner",
        "metadata",
        "conversation_id",
        "message_id",
        "last_activity",
        "by_assistant",
    ):
        assert private not in text
    assert end.isoformat().replace("+00:00", "Z") == body["conversations"]["window_end"]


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
