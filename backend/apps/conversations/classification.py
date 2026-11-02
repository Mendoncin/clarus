"""One persisted insufficient-context rule for channel responses and Analytics."""

from django.db.models import Q

from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER

from .models import Message


def is_insufficient_context(message):
    return (
        message.role == Message.Role.ASSISTANT
        and message.sources == []
        and message.content == INSUFFICIENT_CONTEXT_ANSWER
    )


def insufficient_context_predicate():
    # SQL may examine content for exact equality; callers aggregate, never SELECT
    # individual answers. Keep this structurally identical to the object rule.
    return Q(
        role=Message.Role.ASSISTANT,
        sources=[],
        content=INSUFFICIENT_CONTEXT_ANSWER,
    )
