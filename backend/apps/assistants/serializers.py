from rest_framework import serializers

from .models import Assistant


class AssistantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Assistant
        fields = (
            "id",
            "name",
            "description",
            "is_active",
            "system_prompt",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")
        extra_kwargs = {"system_prompt": {"trim_whitespace": False}}
