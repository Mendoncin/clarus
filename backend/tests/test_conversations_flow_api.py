from unittest.mock import Mock

import pytest
from apps.assistants.generation import GenerationError, TransientGenerationError
from apps.conversations import turns
from apps.conversations.models import Conversation, Message
from apps.documents.embeddings import EmbeddingError, TransientEmbeddingError
from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER, RAGResult, RAGSource
from django.db import DatabaseError, connection
from rest_framework.test import APIClient

from .test_conversations import conversation as conversation_fixture
from .test_conversations import people as people_fixture
from .test_documents_api import authenticated_client

conversation = conversation_fixture
people = people_fixture

pytestmark = pytest.mark.django_db(transaction=True)
URL = "/api/conversations/"


def messages(row):
    return f"{URL}{row.public_id}/messages/"


@pytest.mark.parametrize("owner", [0, 1])
def test_create_derived_ownership(people, owner):
    user = people.users[owner]
    response = authenticated_client(user).post(
        URL,
        {
            "assistant": people.assistants[0].pk,
            "user": people.users[2].pk,
            "institution": people.institutions[1].pk,
        },
        format="json",
    )
    assert response.status_code == 201
    row = Conversation.objects.get(public_id=response.data["id"])
    assert row.user == user and row.institution == user.institution
    assert "system_prompt" not in str(response.data)


@pytest.mark.parametrize("value", [None, -1, 0, "bad", 999999999, "foreign"])
def test_invalid_assistant(people, value):
    if value == "foreign":
        value = people.assistants[1].pk
    response = authenticated_client(people.users[0]).post(
        URL, {} if value is None else {"assistant": value}, format="json"
    )
    assert response.status_code == 400
    assert "assistant" in response.data
    assert not Conversation.objects.exists()


def test_inactive_assistant(conversation):
    assistant = conversation.assistant
    assistant.is_active = False
    assistant.save()
    api = authenticated_client(conversation.user)
    for url, body in [
        (URL, {"assistant": assistant.pk}),
        (messages(conversation), {"content": "question"}),
    ]:
        response = api.post(url, body, format="json")
        assert (
            response.status_code == 409
            and response.data["code"] == "assistant_inactive"
        )
    assert Conversation.objects.count() == 1
    assert not Message.objects.exists()


@pytest.mark.parametrize("content", [None, 12, True, [], {}, "", " \n\t", "x" * 4001])
def test_invalid_question(conversation, content, monkeypatch):
    ask = Mock()
    monkeypatch.setattr(turns, "ask", ask)
    response = authenticated_client(conversation.user).post(
        messages(conversation), {"content": content}, format="json"
    )
    assert response.status_code == 400 and "content" in response.data
    ask.assert_not_called()
    assert not Message.objects.exists()


@pytest.mark.parametrize("insufficient", [False, True])
@pytest.mark.parametrize("owner", [0, 1])
def test_literal_turn_and_retry(conversation, people, monkeypatch, insufficient, owner):
    if owner == 1:
        conversation = turns.start_conversation(
            user=people.users[1], assistant_id=people.assistants[0].pk
        )
    question = "  Qual é o prazo?\n "

    def rag(**kwargs):
        assert not connection.in_atomic_block
        assert kwargs["question"] == question
        assert Message.objects.filter(role="user").exists()
        return RAGResult(
            "insufficient_context" if insufficient else "answered",
            INSUFFICIENT_CONTEXT_ANSWER if insufficient else "Quinze dias.",
            () if insufficient else (RAGSource(5, "Regimento", (87,)),),
            None,
            None,
        )

    monkeypatch.setattr(turns, "answer_question", rag)
    api = authenticated_client(conversation.user)
    for _ in range(2):
        response = api.post(
            messages(conversation), {"content": question}, format="json"
        )
        assert response.status_code == 201
        assert set(response.data.keys()) == {
            "status",
            "user_message",
            "assistant_message",
        }
        assert response.data["status"] == (
            "insufficient_context" if insufficient else "answered"
        )
        assert response.data["user_message"]["content"] == question
        assert response.data["assistant_message"]["sources"] == (
            [] if insufficient else [{"document_id": 5, "document_name": "Regimento"}]
        )
        assert "chunk_ids" not in str(response.data)
    assert Message.objects.count() == 4
    assert [m["id"] for m in api.get(messages(conversation)).data["results"]] == list(
        map(str, Message.objects.order_by("id").values_list("public_id", flat=True))
    )


@pytest.mark.parametrize(
    "exception,status,code",
    [
        (EmbeddingError, 503, "retrieval_unavailable"),
        (TransientEmbeddingError, 503, "retrieval_unavailable"),
        (TransientGenerationError, 503, "generation_unavailable"),
        (GenerationError, 502, "generation_failed"),
    ],
)
def test_safe_failure_preserves_user(
    conversation, monkeypatch, caplog, exception, status, code
):
    monkeypatch.setattr(
        turns, "answer_question", Mock(side_effect=exception("provider-private-marker"))
    )
    response = authenticated_client(conversation.user).post(
        messages(conversation), {"content": "question-private-marker"}, format="json"
    )
    assert response.status_code == status and response.data["code"] == code
    assert Message.objects.filter(role="user").count() == 1
    assert not Message.objects.filter(role="assistant").exists()
    assert "provider-private-marker" not in str(response.data) + caplog.text
    assert "question-private-marker" not in caplog.text


@pytest.mark.parametrize("exception", [DatabaseError, ValueError, RuntimeError])
def test_unexpected_failures_propagate(conversation, monkeypatch, exception):
    monkeypatch.setattr(
        turns, "answer_question", Mock(side_effect=exception("internal"))
    )
    with pytest.raises(exception):
        authenticated_client(conversation.user).post(
            messages(conversation), {"content": "question"}, format="json"
        )
    assert Message.objects.filter(role="user").count() == 1
    assert not Message.objects.filter(role="assistant").exists()


@pytest.mark.parametrize("owner", [1, 2])
def test_other_users_including_admin_cannot_access(
    conversation, people, owner, monkeypatch
):
    ask = Mock()
    monkeypatch.setattr(turns, "ask", ask)
    api = authenticated_client(people.users[owner])
    for url in [f"{URL}{conversation.public_id}/", messages(conversation)]:
        assert api.get(url).status_code == 404
    assert (
        api.post(messages(conversation), {"content": "q"}, format="json").status_code
        == 404
    )
    ask.assert_not_called()


@pytest.mark.parametrize(
    "state,status",
    [
        ("anonymous", 401),
        ("invalid", 401),
        ("inactive_user", 401),
        ("no_institution", 403),
        ("inactive_institution", 403),
    ],
)
def test_authentication_matrix(conversation, state, status):
    api = APIClient()
    user = conversation.user
    if state == "inactive_user":
        user.is_active = False
        user.save()
    elif state == "no_institution":
        user.institution = None
        user.role = ""
        user.save()
    elif state == "inactive_institution":
        institution = user.institution
        institution.is_active = False
        institution.save()
    if state == "invalid":
        api.credentials(HTTP_AUTHORIZATION="Token invalid")
    elif state != "anonymous":
        api = authenticated_client(user)
    for url, body in [
        (URL, {"assistant": conversation.assistant_id}),
        (messages(conversation), {"content": "q"}),
    ]:
        assert api.post(url, body, format="json").status_code == status
    assert api.get(messages(conversation)).status_code == status


def test_source_bearing_canonical_text_is_answered(conversation, monkeypatch):
    monkeypatch.setattr(
        turns,
        "answer_question",
        Mock(
            return_value=RAGResult(
                "answered",
                INSUFFICIENT_CONTEXT_ANSWER,
                (RAGSource(5, "Regimento", (87,)),),
                None,
                None,
            )
        ),
    )
    response = authenticated_client(conversation.user).post(
        messages(conversation), {"content": "question"}, format="json"
    )
    assert response.status_code == 201
    assert response.data["status"] == "answered"


def test_history_head_and_missing_content(conversation):
    api = authenticated_client(conversation.user)
    assert api.head(messages(conversation)).status_code == 200
    response = api.post(messages(conversation), {}, format="json")
    assert response.status_code == 400 and "content" in response.data
    assert not Message.objects.exists()


def test_missing_conversation(people, monkeypatch):
    ask = Mock()
    monkeypatch.setattr(turns, "ask", ask)
    api = authenticated_client(people.users[0])
    assert api.get("/api/conversations/999999/").status_code == 404
    url = "/api/conversations/999999/messages/"
    assert api.get(url).status_code == 404
    assert api.post(url, {"content": "question"}, format="json").status_code == 404
    ask.assert_not_called()
    assert not Message.objects.exists()
