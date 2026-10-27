"""Trusted institutional user entry points; provider work runs in autocommit.

Call from authenticated context outside enclosing transactions so attempted USER
events survive downstream failures. No history is passed to RAG.
"""

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.assistants.generation import GenerationError
from apps.assistants.models import Assistant
from apps.documents.rag import answer_question

from .models import Conversation, Message


def _validate_user(user):
    if (
        not isinstance(user, User)
        or user._state.adding
        or type(user.pk) is not int
        or user.pk <= 0
        or type(user.institution_id) is not int
        or user.institution_id <= 0
    ):
        raise ValueError("user must be a saved institutional User")


def _require_active(assistant):
    if not assistant.is_active:
        raise GenerationError("generation_assistant_inactive")


def start_conversation(*, user: User, assistant_id: int) -> Conversation:
    _validate_user(user)
    assistant = Assistant.objects.get(
        pk=assistant_id, institution_id=user.institution_id
    )
    _require_active(assistant)
    return Conversation.objects.create(
        institution_id=user.institution_id, user=user, assistant=assistant
    )


def ask(*, user: User, conversation_id: int, question: str) -> tuple[Message, Message]:
    _validate_user(user)
    if not isinstance(question, str) or not question.strip():
        raise ValueError("question must be a nonblank string")
    conversation = Conversation.objects.select_related("assistant").get(
        pk=conversation_id, institution_id=user.institution_id, user=user
    )
    _require_active(conversation.assistant)
    with transaction.atomic():
        user_message = Message.objects.create(
            conversation=conversation, role=Message.Role.USER, content=question
        )
        Conversation.objects.filter(pk=conversation.pk).update(
            updated_at=timezone.now()
        )
    result = answer_question(assistant=conversation.assistant, question=question)
    sources = [
        {
            "document_id": source.document_id,
            "document_name": source.document_name,
            "chunk_ids": list(source.chunk_ids),
        }
        for source in result.sources
    ]
    with transaction.atomic():
        assistant_message = Message.objects.create(
            conversation=conversation,
            role=Message.Role.ASSISTANT,
            content=result.answer,
            sources=sources,
        )
        Conversation.objects.filter(pk=conversation.pk).update(
            updated_at=timezone.now()
        )
    return user_message, assistant_message
