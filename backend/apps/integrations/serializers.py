import re
import unicodedata

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.assistants.models import Assistant
from apps.assistants.widget_config import normalize_origins
from apps.conversations.models import Conversation, Message
from apps.conversations.serializers import (
    LiteralQuestionField,
    MessageCreateSerializer,
    MessageFeedbackMixin,
)

from .models import Integration, IntegrationCredential


class ExactFieldsMixin:
    """DRF normally ignores unsupported input fields; this contract rejects them."""

    def to_internal_value(self, data):
        allowed = {name for name, field in self.fields.items() if not field.read_only}
        if not isinstance(data, dict) or set(data) - allowed:
            raise serializers.ValidationError(
                {"non_field_errors": ["Unsupported request fields."]}
            )
        return super().to_internal_value(data)


class IntegrationSerializer(ExactFieldsMixin, serializers.ModelSerializer):
    assistant = serializers.PrimaryKeyRelatedField(queryset=Assistant.objects.none())
    allowed_origins = serializers.ListField(
        child=LiteralQuestionField(trim_whitespace=False, max_length=300),
        required=False,
        max_length=10,
        help_text="Reserved for a future authenticated iframe. No effect on API authorization or CORS.",
    )

    class Meta:
        model = Integration
        fields = [
            "id",
            "public_id",
            "assistant",
            "name",
            "is_active",
            "allowed_origins",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "public_id", "created_at", "updated_at"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request is not None and request.user.is_authenticated:
            self.fields["assistant"].queryset = Assistant.objects.filter(
                institution_id=request.user.institution_id
            )
        if self.instance is not None:
            self.fields["assistant"].read_only = True

    def validate_allowed_origins(self, value):
        try:
            return normalize_origins(value)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from None

    def update(self, instance, validated_data):
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save(update_fields=[*validated_data, "updated_at"])
        return instance


class CredentialSerializer(serializers.ModelSerializer):
    class Meta:
        model = IntegrationCredential
        fields = ["key_id", "created_at", "revoked_at"]
        read_only_fields = fields


class CredentialIssuedSerializer(serializers.Serializer):
    key_id = serializers.CharField(read_only=True)
    credential = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


class EmptySerializer(ExactFieldsMixin, serializers.Serializer):
    pass


class StrictBooleanField(serializers.BooleanField):
    def to_internal_value(self, data):
        if type(data) is not bool:
            self.fail("invalid", input=data)
        return data


class RevokeCredentialSerializer(ExactFieldsMixin, serializers.Serializer):
    revoke_sessions = StrictBooleanField(default=False)


class ExternalIdentityField(LiteralQuestionField):
    def __init__(self, **kwargs):
        super().__init__(trim_whitespace=False, min_length=1, max_length=128, **kwargs)

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        if re.fullmatch(r"[A-Za-z0-9._:@-]{1,128}", value) is None:
            raise serializers.ValidationError("Invalid external identity format.")
        return value


class MetadataValueField(LiteralQuestionField):
    def __init__(self, **kwargs):
        super().__init__(
            trim_whitespace=False, min_length=1, max_length=64, required=False, **kwargs
        )

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        if not value.strip() or any(
            unicodedata.category(char) == "Cc" for char in value
        ):
            raise serializers.ValidationError(
                "Provide a nonblank string without control characters."
            )
        return value


class IntegrationMetadataSerializer(ExactFieldsMixin, serializers.Serializer):
    unit = MetadataValueField()
    department = MetadataValueField()


class SessionExchangeSerializer(ExactFieldsMixin, serializers.Serializer):
    external_user_id = ExternalIdentityField()
    metadata = IntegrationMetadataSerializer(required=False, default=dict)


class IntegrationSessionIssuedSerializer(serializers.Serializer):
    token = serializers.CharField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)


class IntegrationConversationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Conversation
        fields = ["id", "created_at", "updated_at"]
        read_only_fields = fields


class IntegrationSourceSerializer(serializers.Serializer):
    document_name = serializers.CharField(read_only=True)


class IntegrationMessageSerializer(MessageFeedbackMixin, serializers.ModelSerializer):
    sources = IntegrationSourceSerializer(many=True, read_only=True)

    class Meta:
        model = Message
        fields = ["id", "role", "content", "created_at", "sources", "feedback"]
        read_only_fields = fields


class IntegrationQuestionSerializer(ExactFieldsMixin, MessageCreateSerializer):
    pass


class IntegrationTurnSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["answered", "insufficient_context"])
    user_message = IntegrationMessageSerializer()
    assistant_message = IntegrationMessageSerializer()


# Explicit object schemas document the exact input contract, including rejection
# of unsupported authority/metadata keys. Runtime validation uses the serializers.
EMPTY_REQUEST = {"type": "object", "properties": {}, "additionalProperties": False}
EXCHANGE_REQUEST = {
    "type": "object",
    "additionalProperties": False,
    "required": ["external_user_id"],
    "properties": {
        "external_user_id": {
            "type": "string",
            "minLength": 1,
            "maxLength": 128,
            "pattern": "^[A-Za-z0-9._:@-]{1,128}$",
        },
        "metadata": {
            "type": "object",
            "additionalProperties": False,
            "description": "Descriptive only; no authorization or RAG effect. No control characters or blank values.",
            "properties": {
                name: {"type": "string", "minLength": 1, "maxLength": 64}
                for name in ("unit", "department")
            },
        },
    },
}
QUESTION_REQUEST = {
    "type": "object",
    "additionalProperties": False,
    "required": ["content"],
    "properties": {
        "content": {
            "type": "string",
            "minLength": 1,
            "maxLength": 4000,
            "description": "Nonblank question; literal input is preserved.",
        }
    },
}
REVOKE_REQUEST = {
    "type": "object",
    "additionalProperties": False,
    "properties": {"revoke_sessions": {"type": "boolean", "default": False}},
}


INTEGRATION_CONFIGURATION = {
    "name": {"type": "string", "minLength": 1, "maxLength": 255},
    "is_active": {"type": "boolean", "default": False},
    "allowed_origins": {
        "type": "array",
        "maxItems": 10,
        "items": {"type": "string", "maxLength": 300},
        "description": "Validated exact HTTPS origins, reserved for a future iframe. No effect on API authorization or CORS.",
    },
}
INTEGRATION_CREATE_REQUEST = {
    "type": "object",
    "additionalProperties": False,
    "required": ["name", "assistant"],
    "properties": {
        **INTEGRATION_CONFIGURATION,
        "assistant": {
            "type": "integer",
            "description": "Assistant in the authenticated administrator's Institution. Immutable after creation.",
        },
    },
}
INTEGRATION_UPDATE_REQUEST = {
    "type": "object",
    "additionalProperties": False,
    "properties": INTEGRATION_CONFIGURATION,
}


class UUIDIntegrationConversationSerializer(IntegrationConversationSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)


class UUIDIntegrationMessageSerializer(IntegrationMessageSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)


class UUIDIntegrationTurnSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["answered", "insufficient_context"])
    user_message = UUIDIntegrationMessageSerializer()
    assistant_message = UUIDIntegrationMessageSerializer()
