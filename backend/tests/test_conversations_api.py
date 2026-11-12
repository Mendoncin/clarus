from datetime import timedelta

import pytest
from apps.accounts.models import User
from apps.assistants.models import Assistant
from apps.conversations.models import Conversation, Message
from apps.conversations.turns import start_conversation
from django.utils import timezone
from rest_framework.test import APIClient

from .test_conversations import conversation as conversation_fixture
from .test_conversations import people as people_fixture
from .test_documents_api import authenticated_client

pytestmark = pytest.mark.django_db
conversation = conversation_fixture
people = people_fixture
URL = "/api/conversations/"


def detail(row):
    return f"{URL}{row.public_id}/"


@pytest.mark.parametrize("owner", [0, 1, 2])
def test_own_list_and_scoped_reads(people, owner):
    rows = [
        start_conversation(user=user, assistant_id=people.assistants[index == 2].pk)
        for index, user in enumerate(people.users)
    ]
    api = authenticated_client(people.users[owner])
    assert [row["id"] for row in api.get(URL).json()["results"]] == [
        str(rows[owner].public_id)
    ]
    for index, row in enumerate(rows):
        expected = 200 if index == owner else 404
        assert api.get(detail(row)).status_code == expected
        assert api.head(detail(row)).status_code == expected
    # Query/header ownership input never broadens the queryset.
    assert [
        row["id"]
        for row in api.get(
            URL,
            {"user": people.users[2].pk, "institution": people.institutions[1].pk},
            HTTP_X_INSTITUTION_ID=str(people.institutions[1].pk),
        ).json()["results"]
    ] == [str(rows[owner].public_id)]


def test_representation_and_id_order(conversation):
    first = Message.objects.create(
        conversation=conversation, role="user", content="  Olá\n "
    )
    second = Message.objects.create(
        conversation=conversation,
        role="assistant",
        content="Answer",
        sources=[
            {"document_id": 12, "document_name": "Regimento", "chunk_ids": [87, 88]}
        ],
    )
    Message.objects.filter(pk=first.pk).update(
        created_at=timezone.now() + timedelta(days=1)
    )
    api = authenticated_client(conversation.user)
    listing = api.get(URL).json()["results"][0]
    assert set(listing) == {"id", "assistant", "created_at", "updated_at"}
    assert listing["assistant"] == {
        "id": conversation.assistant_id,
        "name": "Assistant",
    }
    data = api.get(detail(conversation)).json()
    assert set(data) == set(listing) | {"messages"}
    assert [row["id"] for row in data["messages"]] == [
        str(first.public_id),
        str(second.public_id),
    ]
    assert set(data["messages"][0]) == {
        "id",
        "role",
        "content",
        "created_at",
        "sources",
        "feedback",
    }
    assert data["messages"][0]["content"] == first.content
    assert data["messages"][1]["sources"] == [
        {"document_id": 12, "document_name": "Regimento"}
    ]
    second.refresh_from_db()
    assert second.sources[0]["chunk_ids"] == [87, 88]
    assert "system_prompt" not in str(data)


def test_activity_ordering(conversation):
    rows = [conversation] + [
        start_conversation(
            user=conversation.user, assistant_id=conversation.assistant_id
        )
        for _ in range(2)
    ]
    Conversation.objects.all().update(updated_at=timezone.now())
    api = authenticated_client(conversation.user)
    assert [row["id"] for row in api.get(URL).json()["results"]] == [
        str(row.public_id) for row in reversed(rows)
    ]
    Conversation.objects.filter(pk=conversation.pk).update(
        updated_at=timezone.now() + timedelta(days=1)
    )
    assert [row["id"] for row in api.get(URL).json()["results"]] == [
        str(rows[0].public_id),
        str(rows[2].public_id),
        str(rows[1].public_id),
    ]


def test_inactive_assistant_history(conversation):
    Message.objects.create(conversation=conversation, role="user", content="old")
    Assistant.objects.filter(pk=conversation.assistant_id).update(is_active=False)
    api = authenticated_client(conversation.user)
    assert len(api.get(URL).json()["results"]) == 1
    assert len(api.get(detail(conversation)).json()["messages"]) == 1


@pytest.mark.parametrize(
    "method,is_detail",
    [
        (method, detail)
        for method in ["post", "put", "patch", "delete"]
        for detail in [False, True]
        if method != "post" or detail
    ],
)
def test_methods(conversation, method, is_detail):
    api = authenticated_client(conversation.user)
    before = list(Conversation.objects.values())
    response = getattr(api, method)(
        detail(conversation) if is_detail else URL,
        {"assistant": 999, "content": "injected"},
        format="json",
    )
    assert response.status_code == 405
    assert list(Conversation.objects.values()) == before
    assert not Message.objects.exists()


@pytest.mark.parametrize(
    "state,status", [("anonymous", 401), ("internal", 403), ("inactive", 403)]
)
@pytest.mark.parametrize("method", ["get", "head", "options"])
def test_authentication(conversation, state, status, method):
    if state == "anonymous":
        api = APIClient()
    elif state == "internal":
        api = authenticated_client(User.objects.create_user("internal@example.com"))
    else:
        institution = conversation.institution
        institution.is_active = False
        institution.save(update_fields=["is_active"])
        api = authenticated_client(conversation.user)
    for url in [URL, detail(conversation)]:
        assert getattr(api, method)(url).status_code == status


def test_query_counts(conversation, django_assert_num_queries):
    api = authenticated_client(conversation.user)
    for count in (1, 8):
        for _ in range(count):
            row = start_conversation(
                user=conversation.user, assistant_id=conversation.assistant_id
            )
            Message.objects.create(conversation=row, role="user", content="q")
            Message.objects.create(conversation=conversation, role="user", content="q")
        # Token + User join, Institution, count + list; detail uses one prefetch.
        with django_assert_num_queries(4):
            assert api.get(URL).status_code == 200
        with django_assert_num_queries(4):
            assert api.get(detail(conversation)).status_code == 200


def test_assistant_delete_conflict_from_history_only(conversation, people):
    api = authenticated_client(people.users[1])
    assert (
        api.delete(f"/api/assistants/{conversation.assistant_id}/").status_code == 409
    )
    assert Conversation.objects.filter(pk=conversation.pk).exists()
    assert Assistant.objects.filter(pk=conversation.assistant_id).exists()
