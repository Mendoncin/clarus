from django.db import transaction
from rest_framework import serializers

from apps.assistants.models import Assistant

from .models import Document, DocumentFile
from .processing import dispatch_after_metadata_update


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
            "processing_error",
            "processed_at",
            "created_at",
            "updated_at",
            "file",
        )
        read_only_fields = (
            "id",
            "status",
            "processing_error",
            "processed_at",
            "created_at",
            "updated_at",
        )

    def update(self, instance, validated_data):
        # A worker may have finalized since retrieval: never write the loaded
        # lifecycle snapshot back while updating editable Document metadata.
        for field, value in validated_data.items():
            setattr(instance, field, value)
        with transaction.atomic():
            instance.save(update_fields=[*validated_data, "updated_at"])
            dispatch_after_metadata_update(instance.pk)
        instance.refresh_from_db()
        return instance

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request is not None and request.user.is_authenticated:
            self.fields["assistant"].queryset = Assistant.objects.filter(
                institution_id=request.user.institution_id
            ).order_by("id")
