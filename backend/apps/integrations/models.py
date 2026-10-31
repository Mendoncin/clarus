import uuid

from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import ValidationError
from django.db import models

from apps.assistants.widget_config import normalize_origins, validate_origins


class Integration(models.Model):
    institution = models.ForeignKey(
        "institutions.Institution",
        on_delete=models.PROTECT,
        related_name="integrations",
    )
    assistant = models.ForeignKey(
        "assistants.Assistant", on_delete=models.PROTECT, related_name="integrations"
    )
    name = models.CharField(max_length=255)
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    is_active = models.BooleanField(default=False)
    allowed_origins = ArrayField(
        models.CharField(max_length=300),
        default=list,
        blank=True,
        validators=[validate_origins],
        help_text="Reserved for a future authenticated iframe; does not authorize API calls.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(name=""), name="integrations_name_not_empty"
            )
        ]

    def _validate_scope(self):
        if self.pk and not self._state.adding:
            original = type(self).objects.get(pk=self.pk)
            if any(
                getattr(self, field) != getattr(original, field)
                for field in ("institution_id", "assistant_id", "public_id")
            ):
                raise ValidationError("Integration security scope is immutable.")
        if (
            self.assistant_id
            and self.institution_id
            and self.assistant.institution_id != self.institution_id
        ):
            raise ValidationError(
                {"assistant": "Assistant must belong to the Integration's Institution."}
            )

    def clean(self):
        super().clean()
        self._validate_scope()
        self.allowed_origins = normalize_origins(self.allowed_origins)

    def save(self, *args, **kwargs):
        self._validate_scope()
        return super().save(*args, **kwargs)


class IntegrationCredential(models.Model):
    integration = models.ForeignKey(
        Integration, on_delete=models.PROTECT, related_name="credentials"
    )
    key_id = models.CharField(max_length=12, unique=True)
    secret_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)


class IntegrationSession(models.Model):
    institution = models.ForeignKey(
        "institutions.Institution",
        on_delete=models.PROTECT,
        related_name="integration_sessions",
    )
    assistant = models.ForeignKey(
        "assistants.Assistant",
        on_delete=models.PROTECT,
        related_name="integration_sessions",
    )
    integration = models.ForeignKey(
        Integration, on_delete=models.PROTECT, related_name="sessions"
    )
    credential = models.ForeignKey(
        IntegrationCredential, on_delete=models.PROTECT, related_name="sessions"
    )
    external_user_id = models.CharField(max_length=128)
    metadata = models.JSONField(default=dict, blank=True)
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)

    def clean(self):
        super().clean()
        if self.integration_id and (
            self.institution_id != self.integration.institution_id
            or self.assistant_id != self.integration.assistant_id
            or self.integration.assistant.institution_id != self.institution_id
            or (
                self.credential_id
                and self.credential.integration_id != self.integration_id
            )
        ):
            raise ValidationError(
                "Session scope must match its Integration and credential."
            )
