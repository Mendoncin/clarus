from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import Assistant
from .widget_config import normalize_origins


class MemberAssistantSerializer(serializers.ModelSerializer):
    """BK-018: members need selection metadata, never administrative configuration."""

    class Meta:
        model = Assistant
        fields = (
            "id",
            "public_id",
            "name",
            "description",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class AssistantSerializer(serializers.ModelSerializer):
    widget_allowed_origins = serializers.ListField(
        child=serializers.CharField(trim_whitespace=False, max_length=300),
        required=False,
        max_length=10,
    )

    def validate_widget_allowed_origins(self, value):
        try:
            return normalize_origins(value)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from None

    class Meta:
        model = Assistant
        fields = (
            "id",
            "public_id",
            "widget_enabled",
            "widget_allowed_origins",
            "widget_primary_color",
            "widget_greeting",
            "name",
            "description",
            "is_active",
            "system_prompt",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("public_id", "id", "created_at", "updated_at")
        extra_kwargs = {"system_prompt": {"trim_whitespace": False}}
