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
