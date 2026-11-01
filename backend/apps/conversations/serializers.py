from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.assistants.models import Assistant

from .feedback_validation import validate_feedback
from .models import Conversation, Feedback, Message


class AssistantSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Assistant
        fields = ["id", "name"]
        read_only_fields = fields


class SourceSerializer(serializers.Serializer):
    document_id = serializers.IntegerField(read_only=True)
    document_name = serializers.CharField(read_only=True)


class FeedbackStateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Feedback
        fields = ["rating", "comment", "updated_at"]
        read_only_fields = fields


class FeedbackSerializer(FeedbackStateSerializer):
    class Meta(FeedbackStateSerializer.Meta):
        fields = ["rating", "comment", "created_at", "updated_at"]
        read_only_fields = fields


class MessageFeedbackMixin(serializers.Serializer):
    feedback = serializers.SerializerMethodField()

    @extend_schema_field(FeedbackStateSerializer(allow_null=True))
    def get_feedback(self, message):
        # Turn responses are freshly persisted and cannot yet have Feedback.
        if self.context.get("fresh_turn"):
            return None
        feedback = getattr(message, "feedback", None)
        return FeedbackStateSerializer(feedback).data if feedback is not None else None


class MessageSerializer(MessageFeedbackMixin, serializers.ModelSerializer):
    sources = SourceSerializer(many=True, read_only=True)

    class Meta:
        model = Message
        fields = ["id", "role", "content", "created_at", "sources", "feedback"]
        read_only_fields = fields


class ConversationSerializer(serializers.ModelSerializer):
    assistant = AssistantSummarySerializer(read_only=True)

    class Meta:
        model = Conversation
        fields = ["id", "assistant", "created_at", "updated_at"]
        read_only_fields = fields


class ConversationDetailSerializer(ConversationSerializer):
    messages = MessageSerializer(many=True, read_only=True)

    class Meta(ConversationSerializer.Meta):
        fields = ConversationSerializer.Meta.fields + ["messages"]
        read_only_fields = fields


class ConversationCreateSerializer(serializers.Serializer):
    assistant = serializers.IntegerField(min_value=1, max_value=2**63 - 1)


class LiteralQuestionField(serializers.CharField):
    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail("invalid")
        return super().to_internal_value(data)


class MessageCreateSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if isinstance(data, dict) and "feedback" in data:
            raise serializers.ValidationError({"feedback": "This field is read-only."})
        return super().to_internal_value(data)

    content = LiteralQuestionField(trim_whitespace=False, max_length=4000)

    def validate_content(self, value):
        if not value.strip():
            raise serializers.ValidationError("Content must not be blank.")
        return value


class TurnSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["answered", "insufficient_context"])
    user_message = MessageSerializer()
    assistant_message = MessageSerializer()


class DomainErrorSerializer(serializers.Serializer):
    detail = serializers.CharField()
    code = serializers.CharField()


class FeedbackInputSerializer(serializers.Serializer):
    rating = serializers.ChoiceField(choices=Feedback.Rating.choices)
    comment = LiteralQuestionField(
        required=False, default="", allow_blank=True, trim_whitespace=False
    )

    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data) - {"rating", "comment"}:
            raise serializers.ValidationError(
                {"non_field_errors": ["Unsupported request fields."]}
            )
        return super().to_internal_value(data)

    def validate(self, attrs):
        try:
            attrs["comment"] = validate_feedback(attrs["rating"], attrs["comment"])
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.message_dict) from None
        return attrs


class FeedbackReportSerializer(FeedbackSerializer):
    assistant = AssistantSummarySerializer(
        source="message.conversation.assistant", read_only=True
    )
    channel = serializers.SerializerMethodField()
    message = serializers.IntegerField(source="message_id", read_only=True)

    @extend_schema_field(
        serializers.ChoiceField(choices=["chat", "widget", "integration"])
    )
    def get_channel(self, feedback):
        conversation = feedback.message.conversation
        return (
            "chat"
            if conversation.user_id
            else "widget"
            if conversation.widget_session_id
            else "integration"
        )

    class Meta(FeedbackSerializer.Meta):
        fields = [
            "id",
            *FeedbackSerializer.Meta.fields,
            "assistant",
            "channel",
            "message",
        ]
        read_only_fields = fields


FEEDBACK_REQUEST = {
    "type": "object",
    "additionalProperties": False,
    "required": ["rating"],
    "properties": {
        "rating": {"type": "string", "enum": ["positive", "negative"]},
        "comment": {
            "type": "string",
            "default": "",
            "description": "Optional plain text, at most 1000 characters after strip(). Newline and tab permitted; other control characters rejected. Omission clears the previous comment.",
        },
    },
}
