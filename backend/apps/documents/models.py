from django.core.exceptions import ValidationError
from django.db import models

from apps.assistants.models import Assistant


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
