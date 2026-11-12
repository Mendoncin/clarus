import pytest
from apps.assistants.models import Assistant
from apps.conversations.models import Conversation, Message
from apps.documents.models import Document

from .test_conversations import conversation as conversation_fixture
from .test_conversations import people as people_fixture
from .test_documents_api import authenticated_client

conversation = conversation_fixture
people = people_fixture

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "resource", ["assistants", "documents", "conversations", "messages"]
)
def test_pagination_bounds_ordering_and_isolation(conversation, people, resource):
    user = conversation.user
    assistant = conversation.assistant
    if resource == "assistants":
        Assistant.objects.bulk_create(
            [
                Assistant(
                    institution=user.institution, name=f"a{i}", system_prompt="private"
                )
                for i in range(104)
            ]
        )
        expected = list(
            Assistant.objects.filter(institution=user.institution)
            .order_by("id")
            .values_list("id", flat=True)
        )
    elif resource == "documents":
        Document.objects.bulk_create(
            [
                Document(
                    institution=user.institution, assistant=assistant, name=f"d{i}"
                )
                for i in range(105)
            ]
        )
        Document.objects.create(
            institution=people.institutions[1],
            assistant=people.assistants[1],
            name="foreign",
        )
        expected = list(
            Document.objects.filter(institution=user.institution)
            .order_by("id")
            .values_list("id", flat=True)
        )
    elif resource == "conversations":
        Conversation.objects.bulk_create(
            [
                Conversation(
                    institution=user.institution, user=user, assistant=assistant
                )
                for _ in range(104)
            ]
        )
        Conversation.objects.create(
            institution=user.institution, user=people.users[1], assistant=assistant
        )
        expected = list(
            Conversation.objects.filter(user=user)
            .order_by("-updated_at", "-id")
            .values_list("public_id", flat=True)
        )
        expected = list(map(str, expected))
    else:
        Message.objects.bulk_create(
            [
                Message(conversation=conversation, role="user", content=str(i))
                for i in range(105)
            ]
        )
        expected = list(
            map(
                str,
                conversation.messages.order_by("id").values_list(
                    "public_id", flat=True
                ),
            )
        )
    url = (
        f"/api/{resource}/"
        if resource != "messages"
        else f"/api/conversations/{conversation.public_id}/messages/"
    )
    api = authenticated_client(user)
    response = api.get(url)
    assert response.status_code == 200
    assert set(response.data) == {"count", "next", "previous", "results"}
    assert response.data["count"] == 105
    assert len(response.data["results"]) == 20
    assert response.data["previous"] is None
    assert [row["id"] for row in response.data["results"]] == expected[:20]
    for page_size, count in [(7, 7), (1000, 100)]:
        assert len(api.get(url, {"page_size": page_size}).data["results"]) == count
    final = api.get(url, {"page": 6})
    assert final.data["next"] is None
    assert [row["id"] for row in final.data["results"]] == expected[100:]
    for page in ["bad", 0, 99]:
        assert api.get(url, {"page": page}).status_code == 404
    all_ids = []
    for page in range(1, 7):
        all_ids.extend(
            row["id"] for row in api.get(url, {"page": page}).data["results"]
        )
    assert all_ids == expected


def test_assistant_filter(conversation, people):
    api = authenticated_client(conversation.user)
    url = "/api/conversations/"
    assert api.get(url, {"assistant": "bad"}).status_code == 400
    assert api.get(url, {"assistant": people.assistants[1].pk}).data["results"] == []
    response = api.get(
        url,
        {
            "assistant": conversation.assistant_id,
            "user": people.users[2].pk,
            "institution": people.institutions[1].pk,
        },
    )
    assert [row["id"] for row in response.data["results"]] == [
        str(conversation.public_id)
    ]

    # Same Institution and requested Assistant must not bypass User ownership.
    other_assistant = Assistant.objects.create(
        institution=conversation.institution, name="Another personal history"
    )
    Conversation.objects.create(
        institution=conversation.institution,
        user=people.users[1],
        assistant=other_assistant,
    )
    response = api.get(url, {"assistant": other_assistant.pk})
    assert response.status_code == 200
    assert response.data["count"] == 0
    assert response.data["results"] == []
