from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import models
from pgvector.django import VectorField

from apps.assistants.models import Assistant

CLEAR_RECOVERY = {
    "source_absent_since": None,
    "source_identity": "",
    "source_block": "",
    "recovery_kind": "",
    "recovery_task_id": None,
    "recovery_due_at": None,
    "recovery_lease": None,
    "recovery_published": False,
    "recovery_dispatched": False,
    "recovery_publish_failures": 0,
    "recovery_exhausted_at": None,
}


class Document(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        READY = "ready", "Ready"
        FAILED = "failed", "Failed"

    institution = models.ForeignKey(
        "institutions.Institution", on_delete=models.PROTECT, related_name="documents"
    )
    assistant = models.ForeignKey(
        Assistant, on_delete=models.PROTECT, related_name="documents"
    )
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    processed_text = models.TextField(blank=True, default="")
    processing_error = models.CharField(max_length=32, blank=True, default="")
    processed_at = models.DateTimeField(null=True, blank=True)
    processing_generation = models.PositiveBigIntegerField(default=0, editable=False)
    processing_attempt = models.PositiveBigIntegerField(default=0, editable=False)
    processing_task_id = models.TextField(null=True, editable=False)

    class IndexStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"

    # Blank denotes a legacy READY document with no durable indexing evidence.
    index_status = models.CharField(
        max_length=8,
        choices=IndexStatus.choices,
        default="",
        blank=True,
        editable=False,
    )
    index_since = models.DateTimeField(null=True, editable=False)
    index_revision = models.PositiveBigIntegerField(default=0, editable=False)
    index_claim_token = models.UUIDField(null=True, editable=False)

    class RecoveryKind(models.TextChoices):
        PROCESS = "process", "Process"
        INDEX = "index", "Index"

    source_absent_since = models.DateTimeField(null=True, editable=False)
    # Database defaults keep rows written by pre-0010 processes valid.
    source_identity = models.CharField(
        max_length=64, blank=True, default="", db_default="", editable=False
    )
    source_block = models.CharField(
        max_length=32, blank=True, default="", db_default="", editable=False
    )
    recovery_count = models.PositiveIntegerField(default=0, editable=False)
    recovery_kind = models.CharField(
        max_length=7,
        choices=RecoveryKind.choices,
        default="",
        blank=True,
        editable=False,
    )
    recovery_task_id = models.UUIDField(null=True, editable=False)
    # Due to retry, lease expiry, or publication aging depending on intent phase.
    recovery_due_at = models.DateTimeField(null=True, editable=False)
    recovery_lease = models.UUIDField(null=True, editable=False)
    recovery_published = models.BooleanField(default=False, editable=False)
    # A copy of the current recovery_task_id may have reached the broker. It
    # stays set while that identity is kept, so the copy keeps its slot.
    recovery_dispatched = models.BooleanField(
        default=False, db_default=False, editable=False
    )
    recovery_publish_failures = models.PositiveIntegerField(default=0, editable=False)
    recovery_exhausted_at = models.DateTimeField(null=True, editable=False)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(name=""), name="documents_name_not_empty"
            ),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=["pending", "processing", "ready", "failed"]
                ),
                name="documents_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(status="ready") | models.Q(processed_text=""),
                name="documents_text_only_ready",
            ),
            models.CheckConstraint(
                condition=~models.Q(status="ready") | ~models.Q(processed_text=""),
                name="documents_ready_requires_text",
            ),
            models.CheckConstraint(
                condition=models.Q(status="failed") | models.Q(processing_error=""),
                name="documents_error_only_failed",
            ),
        ]

    def clean(self):
        super().clean()
        if self.institution_id is not None and self.assistant_id is not None:
            owner = (
                Assistant.objects.filter(pk=self.assistant_id)
                .values_list("institution_id", flat=True)
                .first()
            )
            if owner is not None and owner != self.institution_id:
                raise ValidationError(
                    {
                        "assistant": "Assistant must belong to the Document's Institution."
                    }
                )

    def __str__(self):
        return self.name


def document_file_upload_to(instance, filename):
    extension = instance.original_name.rsplit(".", 1)[-1].lower()
    return f"documents/{uuid4()}.{extension}"


class Chunk(models.Model):
    document = models.ForeignKey(
        Document, on_delete=models.CASCADE, related_name="chunks"
    )
    institution = models.ForeignKey(
        "institutions.Institution", on_delete=models.PROTECT, related_name="chunks"
    )
    position = models.PositiveIntegerField()
    text = models.TextField()
    embedding = VectorField(dimensions=1536)
    embedding_model = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["document", "position"], name="chunks_document_position_unique"
            ),
            models.CheckConstraint(
                condition=~models.Q(text=""), name="chunks_text_not_empty"
            ),
        ]


class DocumentFile(models.Model):
    document = models.OneToOneField(
        Document, on_delete=models.CASCADE, related_name="file"
    )
    file = models.FileField(upload_to=document_file_upload_to)
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100)
    size = models.PositiveBigIntegerField()
    storage_token = models.UUIDField(null=True, editable=False)
    storage_sha256 = models.CharField(max_length=64, db_default="", editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(original_name=""),
                name="document_files_original_name_not_empty",
            ),
            models.CheckConstraint(
                condition=models.Q(size__gt=0), name="document_files_size_positive"
            ),
            models.UniqueConstraint(
                fields=["file"],
                condition=models.Q(storage_token__isnull=False),
                name="document_files_unique_object",
            ),
        ]


class StorageCleanup(models.Model):
    """Durable S3 reservation or committed deletion awaiting confirmation."""

    key = models.CharField(max_length=100, primary_key=True)
    namespace = models.CharField(max_length=20)
    token = models.UUIDField()
    institution_id = models.PositiveBigIntegerField()
    document_id = models.PositiveBigIntegerField()
    due_at = models.DateTimeField()
    upload = models.BooleanField()
    quarantined_at = models.DateTimeField(null=True, editable=False)
    size = models.PositiveBigIntegerField(null=True)
    digest = models.CharField(max_length=64, blank=True, default="", db_default="")
    absence_seen = models.BooleanField(default=False)

    class Meta:
        indexes = [
            models.Index(fields=["namespace", "due_at"], name="doc_storage_cleanup_due")
        ]
