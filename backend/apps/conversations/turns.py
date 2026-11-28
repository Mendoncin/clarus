"""Trusted institutional user entry points; provider work runs in autocommit.

Call from authenticated context outside enclosing transactions so attempted USER
events survive downstream failures. No history is passed to RAG.
"""

import secrets

from config.throttling import enforce_institution_ai_limit
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.assistants.generation import GenerationError
from apps.assistants.models import Assistant
from apps.documents.rag import INSUFFICIENT_CONTEXT, answer_question

from .models import Conversation, Message, WidgetSession
from .widget_sessions import (
    InvalidWidgetSession,
    published_assistant,
    token_hash,
    validate_session,
)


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
    return _run_turn(conversation=conversation, question=question)


def _run_turn(*, conversation, question):
    enforce_institution_ai_limit(conversation.institution_id)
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
        if getattr(result, "status", None) == INSUFFICIENT_CONTEXT:
            from .knowledge_gaps import capture

            capture(
                conversation=conversation, question=question, response=assistant_message
            )
    return user_message, assistant_message


def start_visitor_session(*, assistant):
    assistant = published_assistant(assistant.public_id)
    token = secrets.token_urlsafe(32)
    with transaction.atomic():
        session = WidgetSession.objects.create(
            institution_id=assistant.institution_id,
            assistant=assistant,
            token_hash=token_hash(token),
            expires_at=timezone.now() + settings.CLARUS_WIDGET_SESSION_TTL,
        )
        Conversation.objects.create(
            institution_id=assistant.institution_id,
            assistant=assistant,
            widget_session=session,
        )
    return session, token


def ask_as_visitor(*, session, question):
    try:
        session = WidgetSession.objects.select_related("assistant").get(
            pk=session.pk, token_hash=session.token_hash
        )
    except WidgetSession.DoesNotExist:
        raise InvalidWidgetSession() from None
    assistant = validate_session(session)
    if not isinstance(question, str) or not question.strip() or len(question) > 4000:
        raise ValueError(
            "question must be a nonblank string of at most 4000 characters"
        )
    try:
        conversation = Conversation.objects.select_related("assistant").get(
            widget_session=session,
            user__isnull=True,
            assistant=assistant,
            institution_id=session.institution_id,
        )
    except Conversation.DoesNotExist:
        raise InvalidWidgetSession() from None
    return _run_turn(conversation=conversation, question=question)


def external_conversations(session):
    """Scope before lookup; identity ownership outlives temporary sessions."""
    return Conversation.objects.filter(
        integration_id=session.integration_id,
        external_user_id=session.external_user_id,
        institution_id=session.institution_id,
        assistant_id=session.assistant_id,
        user__isnull=True,
        widget_session__isnull=True,
    ).select_related("assistant")


def start_as_external(*, session):
    from apps.integrations.credentials import load_session

    session = load_session(pk=session.pk, token_hash=session.token_hash)
    return Conversation.objects.create(
        institution_id=session.institution_id,
        assistant_id=session.assistant_id,
        integration_id=session.integration_id,
        external_user_id=session.external_user_id,
    )


def ask_as_external(*, session, conversation_id, question):
    from apps.integrations.credentials import IntegrationUnavailable, load_session

    session = load_session(pk=session.pk, token_hash=session.token_hash)
    conversation = external_conversations(session).get(pk=conversation_id)
    if not isinstance(question, str) or not question.strip() or len(question) > 4000:
        raise ValueError(
            "question must be a nonblank string of at most 4000 characters"
        )
    if not conversation.assistant.is_active:
        raise IntegrationUnavailable()
    return _run_turn(conversation=conversation, question=question)
