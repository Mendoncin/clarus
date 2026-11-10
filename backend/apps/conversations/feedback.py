"""Writes require a Conversation already authorized by the channel boundary."""

from django.db import transaction

from .feedback_validation import validate_feedback
from .models import Feedback, Message


def feedback_target(conversation, message_id, *, public=False):
    return conversation.messages.get(
        **{"public_id" if public else "pk": message_id}, role=Message.Role.ASSISTANT
    )


def record_feedback(*, conversation, message_id, rating, comment=""):
    with transaction.atomic():
        message = feedback_target(conversation, message_id)
        comment = validate_feedback(rating, comment)
        return Feedback.objects.update_or_create(
            message=message,
            defaults={
                "institution_id": conversation.institution_id,
                "rating": rating,
                "comment": comment,
            },
        )
