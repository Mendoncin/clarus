from unittest.mock import Mock, patch

import pytest
from apps.accounts.models import User
from apps.assistants.generation import GenerationError, TransientGenerationError
from apps.assistants.models import Assistant
from apps.conversations import turns
from apps.conversations.models import Conversation, Message
from apps.documents.embeddings import EmbeddingError, TransientEmbeddingError
from apps.documents.rag import (
    ANSWERED,
    INSUFFICIENT_CONTEXT,
    INSUFFICIENT_CONTEXT_ANSWER,
    RAGResult,
    RAGSource,
)
from django.db import DatabaseError, IntegrityError, connection

from .test_conversations import conversation as conversation_fixture
from .test_conversations import people as people_fixture
from .test_documents_api import authenticated_client

# Actual commits, not pytest's enclosing rollback transaction.
pytestmark = pytest.mark.django_db(transaction=True)
conversation = conversation_fixture
people = people_fixture


@pytest.fixture
def rag(monkeypatch):
    mock = Mock(
        return_value=RAGResult(
            ANSWERED,
            "  Resposta\n",
            (RAGSource(12, "Regimento", (87, 88)),),
            None,
            "not stored",
        )
    )
    monkeypatch.setattr(turns, "answer_question", mock)
    return mock


def test_start(people):
    row = turns.start_conversation(
        user=people.users[0], assistant_id=people.assistants[0].pk
    )
    assert (row.user_id, row.institution_id, row.assistant_id) == (
        people.users[0].pk,
        people.institutions[0].pk,
        people.assistants[0].pk,
    )


@pytest.mark.parametrize("foreign", [True, False])
def test_start_missing_or_foreign(people, foreign):
    with pytest.raises(Assistant.DoesNotExist):
        turns.start_conversation(
            user=people.users[0],
            assistant_id=people.assistants[1].pk if foreign else 999999,
        )
    assert not Conversation.objects.exists()


def test_start_inactive(people):
    assistant = people.assistants[0]
    assistant.is_active = False
    assistant.save(update_fields=["is_active"])
    with pytest.raises(GenerationError, match="generation_assistant_inactive"):
        turns.start_conversation(user=people.users[0], assistant_id=assistant.pk)
    assert not Conversation.objects.exists()


@pytest.mark.parametrize(
    "kind", ["none", "object", "unsaved", "internal", "invalid_institution"]
)
def test_invalid_user(people, rag, kind):
    user = {
        "none": None,
        "object": object(),
        "unsaved": User(institution=people.institutions[0]),
        "internal": User.objects.create_user("internal@example.com"),
        "invalid_institution": people.users[0],
    }[kind]
    if kind == "invalid_institution":
        user.institution_id = 0
    with pytest.raises(ValueError):
        turns.start_conversation(user=user, assistant_id=people.assistants[0].pk)
    with pytest.raises(ValueError):
        turns.ask(user=user, conversation_id=1, question="q")
    assert not Conversation.objects.exists()
    assert not Message.objects.exists()
    rag.assert_not_called()


def test_ask_literal_commit_and_snapshot(conversation, rag):
    question = "  Olá\npergunta?  "
    result = rag.return_value
    before = conversation.updated_at
    user_activity = []

    def answer(**kwargs):
        assert not connection.in_atomic_block
        assert connection.get_autocommit()
        user_activity.append(Conversation.objects.get(pk=conversation.pk).updated_at)
        assert user_activity[0] > before
        assert list(conversation.messages.values_list("role", "content")) == [
            ("user", question)
        ]
        return result

    rag.side_effect = answer
    user_message, assistant_message = turns.ask(
        user=conversation.user, conversation_id=conversation.pk, question=question
    )
    rag.assert_called_once_with(assistant=conversation.assistant, question=question)
    assert user_message.content == question
    assert assistant_message.content == result.answer
    assert assistant_message.sources == [
        {"document_id": 12, "document_name": "Regimento", "chunk_ids": [87, 88]}
    ]
    assert list(conversation.messages.order_by("id")) == [
        user_message,
        assistant_message,
    ]
    assert set(Message.objects.values().get(pk=assistant_message.pk)) == {
        "id",
        "conversation_id",
        "public_id",
        "role",
        "content",
        "sources",
        "created_at",
    }
    conversation.refresh_from_db()
    assert conversation.updated_at > user_activity[0]


def test_insufficient_context(conversation, rag):
    rag.return_value = RAGResult(
        INSUFFICIENT_CONTEXT, INSUFFICIENT_CONTEXT_ANSWER, (), None, None
    )
    _, response = turns.ask(
        user=conversation.user, conversation_id=conversation.pk, question="q"
    )
    assert response.content == INSUFFICIENT_CONTEXT_ANSWER
    assert response.sources == []
    assert conversation.messages.count() == 2


@pytest.mark.parametrize(
    "error_type",
    [
        GenerationError,
        TransientGenerationError,
        EmbeddingError,
        TransientEmbeddingError,
        DatabaseError,
        ValueError,
        RuntimeError,
    ],
)
def test_rag_failure_keeps_committed_user(conversation, rag, error_type):
    error = error_type("failure")
    before = conversation.updated_at
    rag.side_effect = error
    with pytest.raises(error_type) as caught:
        turns.ask(
            user=conversation.user, conversation_id=conversation.pk, question="attempt"
        )
    assert caught.value is error
    assert list(conversation.messages.values_list("role", "content")) == [
        ("user", "attempt")
    ]
    conversation.refresh_from_db()
    assert conversation.updated_at > before
    assert not connection.in_atomic_block


def test_failed_rag_moves_conversation_to_top(conversation, rag):
    newer = turns.start_conversation(
        user=conversation.user, assistant_id=conversation.assistant_id
    )
    api = authenticated_client(conversation.user)
    assert [row["id"] for row in api.get("/api/conversations/").json()["results"]] == [
        str(newer.public_id),
        str(conversation.public_id),
    ]
    rag.side_effect = GenerationError("failure")
    with pytest.raises(GenerationError):
        turns.ask(user=conversation.user, conversation_id=conversation.pk, question="q")
    assert list(conversation.messages.values_list("role", flat=True)) == ["user"]
    response = api.get("/api/conversations/")
    assert response.status_code == 200
    assert [row["id"] for row in response.json()["results"]] == [
        str(conversation.public_id),
        str(newer.public_id),
    ]


@pytest.mark.parametrize("question", ["", " \n\t", None, 12, [], {}])
def test_invalid_question(conversation, rag, question):
    with pytest.raises(ValueError):
        turns.ask(
            user=conversation.user, conversation_id=conversation.pk, question=question
        )
    assert not Message.objects.exists()
    rag.assert_not_called()


def test_inactive_before_turn(conversation, rag):
    old = Message.objects.create(conversation=conversation, role="user", content="old")
    Assistant.objects.filter(pk=conversation.assistant_id).update(is_active=False)
    with pytest.raises(GenerationError, match="generation_assistant_inactive"):
        turns.ask(user=conversation.user, conversation_id=conversation.pk, question="q")
    assert list(conversation.messages.all()) == [old]
    rag.assert_not_called()


@pytest.mark.parametrize("other", [1, 2])
def test_ask_owner_scope(conversation, people, rag, other):
    with pytest.raises(Conversation.DoesNotExist):
        turns.ask(
            user=people.users[other], conversation_id=conversation.pk, question="q"
        )
    assert not Message.objects.exists()
    rag.assert_not_called()


def test_missing_conversation(people, rag):
    with pytest.raises(Conversation.DoesNotExist):
        turns.ask(user=people.users[0], conversation_id=999999, question="q")
    rag.assert_not_called()


def test_sequential_turns_and_large_question(conversation, rag):
    questions = ["first", "second", "x" * 100000]
    for question in questions:
        turns.ask(
            user=conversation.user, conversation_id=conversation.pk, question=question
        )
    rows = list(conversation.messages.order_by("id"))
    assert [row.role for row in rows] == ["user", "assistant"] * 3
    assert [row.content for row in rows[::2]] == questions


@pytest.mark.parametrize("failed_role", ["user", "assistant"])
def test_insert_failure(conversation, rag, failed_role):
    before = conversation.updated_at
    create = Message.objects.create
    user_activity = []
    result = rag.return_value

    def answer(**kwargs):
        user_activity.append(Conversation.objects.get(pk=conversation.pk).updated_at)
        return result

    rag.side_effect = answer

    def insert(**kwargs):
        if kwargs["role"] == failed_role:
            # Real DB CHECK failure exercises transaction rollback.
            kwargs["content"] = ""
        return create(**kwargs)

    with patch.object(Message.objects, "create", side_effect=insert):
        with pytest.raises(IntegrityError):
            turns.ask(
                user=conversation.user, conversation_id=conversation.pk, question="q"
            )
    assert list(conversation.messages.values_list("role", flat=True)) == (
        [] if failed_role == "user" else ["user"]
    )
    assert rag.call_count == (0 if failed_role == "user" else 1)
    conversation.refresh_from_db()
    if failed_role == "user":
        assert conversation.updated_at == before
    else:
        assert conversation.updated_at == user_activity[0] > before


@pytest.mark.parametrize("failed_phase", ["user", "assistant"])
def test_activity_failure_rolls_back_message(conversation, rag, failed_phase):
    from django.db.models.query import QuerySet

    before = conversation.updated_at
    update = QuerySet.update
    user_activity = []
    result = rag.return_value
    error = DatabaseError("update failed")

    def answer(**kwargs):
        assert not connection.in_atomic_block
        user_activity.append(Conversation.objects.get(pk=conversation.pk).updated_at)
        return result

    def activity_update(queryset, **kwargs):
        count = update(queryset, **kwargs)
        # Fail after the actual UPDATE to prove both writes roll back together.
        if failed_phase == "user" or user_activity:
            raise error
        return count

    rag.side_effect = answer
    with patch.object(QuerySet, "update", autospec=True, side_effect=activity_update):
        with pytest.raises(DatabaseError) as caught:
            turns.ask(
                user=conversation.user, conversation_id=conversation.pk, question="q"
            )
    assert caught.value is error
    assert list(conversation.messages.values_list("role", flat=True)) == (
        [] if failed_phase == "user" else ["user"]
    )
    conversation.refresh_from_db()
    if failed_phase == "user":
        rag.assert_not_called()
        assert conversation.updated_at == before
    else:
        rag.assert_called_once()
        assert conversation.updated_at == user_activity[0] > before
