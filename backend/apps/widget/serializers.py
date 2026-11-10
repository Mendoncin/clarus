from rest_framework import serializers

from apps.conversations.models import Message
from apps.conversations.serializers import MessageCreateSerializer, MessageFeedbackMixin


class WidgetQuestionSerializer(MessageCreateSerializer):
    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data) != {"content"}:
            raise serializers.ValidationError(
                {"non_field_errors": ["Provide only content."]}
            )
        return super().to_internal_value(data)


class WidgetSourceSerializer(serializers.Serializer):
    document_name = serializers.CharField(read_only=True)


class WidgetMessageSerializer(MessageFeedbackMixin, serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    sources = WidgetSourceSerializer(many=True, read_only=True)

    class Meta:
        model = Message
        fields = ["id", "role", "content", "created_at", "sources", "feedback"]
        read_only_fields = fields


class WidgetSessionSerializer(serializers.Serializer):
    token = serializers.CharField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)


class WidgetTurnSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["answered", "insufficient_context"])
    user_message = WidgetMessageSerializer()
    assistant_message = WidgetMessageSerializer()
