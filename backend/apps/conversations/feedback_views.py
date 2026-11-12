"""Common HTTP write contract, after channel-specific Conversation authorization."""

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from .feedback import feedback_target, record_feedback
from .models import Message
from .public_identifiers import public_uuid
from .serializers import FeedbackInputSerializer, FeedbackSerializer


def feedback_response(view, request, conversation, message_id, throttle=None):
    public = getattr(view, "public_message_ids", False)
    if public:
        message_id = public_uuid(message_id)
    try:
        target = feedback_target(conversation, message_id, public=public)
        message_id = target.pk
    except Message.DoesNotExist:
        raise NotFound() from None
    serializer = FeedbackInputSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    if throttle is not None and not throttle.allow_request(request, view):
        view.throttled(request, wait=throttle.wait())
    try:
        feedback, created = record_feedback(
            conversation=conversation,
            message_id=message_id,
            **serializer.validated_data,
        )
    except Message.DoesNotExist:
        raise NotFound() from None
    except DjangoValidationError as error:
        raise serializers.ValidationError(error.message_dict) from None
    return Response(FeedbackSerializer(feedback).data, status=201 if created else 200)
