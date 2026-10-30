import uuid

from django.contrib.postgres.fields import ArrayField
from django.db import models

from .widget_config import normalize_origins, validate_color, validate_origins


class Assistant(models.Model):
    institution = models.ForeignKey(
        "institutions.Institution",
        on_delete=models.PROTECT,
        related_name="assistants",
    )
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    system_prompt = models.TextField(blank=True, default="")
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    widget_enabled = models.BooleanField(default=False)
    widget_allowed_origins = ArrayField(
        models.CharField(max_length=300),
        default=list,
        blank=True,
        validators=[validate_origins],
    )
    widget_primary_color = models.CharField(
        max_length=7, blank=True, default="", validators=[validate_color]
    )
    widget_greeting = models.CharField(max_length=500, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(name=""), name="assistants_name_not_empty"
            ),
        ]

    def clean(self):
        super().clean()
        self.widget_allowed_origins = normalize_origins(self.widget_allowed_origins)

    def __str__(self):
        return self.name
