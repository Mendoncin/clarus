"""Trusted institutional user entry points; provider work runs in autocommit.

Call from authenticated context outside enclosing transactions so attempted USER
events survive downstream failures. No history is passed to RAG.
"""

import secrets

from config.observability.events import (
    ERROR_CODES,
    bind_http_institution,
    emit,
    exception_fields,
    scoped_context,
)
from config.observability.operations import Stages
from config.observability.turns import diagnosis, note
from config.throttling import enforce_institution_ai_limit
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.assistants.generation import GenerationError, TransientGenerationError
from apps.assistants.models import Assistant
from apps.documents.embeddings import EmbeddingError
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
    bind_http_institution(conversation.institution_id)
    channel = (
        "widget"
        if conversation.widget_session_id is not None
        else "integration"
        if conversation.integration_id is not None
        else "chat"
    )
    with (
        scoped_context(
            institution_id=conversation.institution_id,
            assistant_id=conversation.assistant_id,
            channel=channel,
        ),
        diagnosis() as technical,
    ):
        stages = Stages()
        failure = None
        try:
            note(outcome="dependency_unavailable", failed_stage="throttle")
            enforce_institution_ai_limit(conversation.institution_id)
            note(failed_stage="user_persistence")
            with transaction.atomic():
                user_message = Message.objects.create(
                    conversation=conversation, role=Message.Role.USER, content=question
                )
                Conversation.objects.filter(pk=conversation.pk).update(
                    updated_at=timezone.now()
                )
            note(outcome="retrieval_failed", failed_stage="search")
            with stages.stage("search"):
                result = answer_question(
                    assistant=conversation.assistant, question=question
                )
            note(
                outcome="answered"
                if technical["outcome"] == "retrieval_failed"
                else technical["outcome"],
                failed_stage="persistence",
            )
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
                        conversation=conversation,
                        question=question,
                        response=assistant_message,
                    )
            return user_message, assistant_message
        except Exception as error:
            from rest_framework.exceptions import Throttled

            failure = error
            if isinstance(error, Throttled):
                note(outcome="throttled", failed_stage=None)
            elif isinstance(error, GenerationError) and error.args == (
                "generation_assistant_inactive",
            ):
                note(outcome="conflict", failed_stage=None)
            elif technical.get("failed_stage") in {"persistence", "user_persistence"}:
                note(outcome="persistence_failed")
            elif isinstance(error, EmbeddingError):
                note(outcome="retrieval_failed", failed_stage="embedding")
            elif isinstance(error, TransientGenerationError):
                note(outcome="generation_unavailable")
            elif isinstance(error, GenerationError):
                note(outcome="generation_failed", failed_stage="generation")
            raise
        except BaseException as error:
            failure = error
            note(outcome="unknown")
            raise
        finally:
            outcome = technical["outcome"]
            emit(
                "rag.turn",
                component="rag",
                outcome=outcome,
                anomaly_code=technical.get("anomaly_code"),
                level="INFO"
                if failure is None
                and outcome != "invalid_score"
                or outcome in {"throttled", "conflict"}
                else "WARNING"
                if outcome in {"invalid_score", "unknown"}
                else "ERROR",
                error_code=(
                    "interrupted"
                    if not isinstance(failure, Exception)
                    else failure.args[0]
                    if failure is not None
                    and failure.args
                    and type(failure.args[0]) is str
                    and failure.args[0] in ERROR_CODES
                    else outcome
                    if outcome in ERROR_CODES
                    else "internal_error"
                )
                if failure is not None
                else "invalid_score"
                if outcome == "invalid_score"
                else None,
                duration_ms=stages.fields()["duration_ms"],
                failed_stage=technical.get("failed_stage")
                if failure is not None
                else None,
                operation="generation"
                if technical.get("usage_status") == "not_called"
                else None,
                usage_status="not_called"
                if technical.get("usage_status") == "not_called"
                else None,
                **(exception_fields(failure) if failure is not None else {}),
            )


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
