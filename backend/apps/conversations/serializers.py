from rest_framework import serializers

from apps.assistants.models import Assistant

from .models import Conversation, Message


class AssistantSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Assistant
        fields = ["id", "name"]
        read_only_fields = fields


class SourceSerializer(serializers.Serializer):
    document_id = serializers.IntegerField(read_only=True)
    document_name = serializers.CharField(read_only=True)


class MessageSerializer(serializers.ModelSerializer):
    sources = SourceSerializer(many=True, read_only=True)

    class Meta:
        model = Message
        fields = ["id", "role", "content", "created_at", "sources"]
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
