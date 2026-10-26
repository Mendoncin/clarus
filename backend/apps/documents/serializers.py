from rest_framework import serializers

from apps.assistants.models import Assistant

from .models import Document, DocumentFile


class DocumentFileSerializer(serializers.ModelSerializer):
    class Meta:
        model = DocumentFile
        fields = ("original_name", "content_type", "size", "created_at")
        read_only_fields = fields


class DocumentSerializer(serializers.ModelSerializer):
    assistant = serializers.PrimaryKeyRelatedField(queryset=Assistant.objects.none())
    file = DocumentFileSerializer(read_only=True)

    class Meta:
        model = Document
        fields = (
            "id",
            "name",
            "description",
            "assistant",
            "status",
            "created_at",
            "updated_at",
            "file",
        )
        read_only_fields = ("id", "status", "created_at", "updated_at")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request is not None and request.user.is_authenticated:
            self.fields["assistant"].queryset = Assistant.objects.filter(
                institution_id=request.user.institution_id
            ).order_by("id")
