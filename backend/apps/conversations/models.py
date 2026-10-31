from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.accounts.models import User
from apps.assistants.models import Assistant


class WidgetSession(models.Model):
    institution = models.ForeignKey(
        "institutions.Institution",
        on_delete=models.PROTECT,
        related_name="widget_sessions",
    )
    assistant = models.ForeignKey(
        Assistant, on_delete=models.PROTECT, related_name="widget_sessions"
    )
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)

    def clean(self):
        super().clean()
        if (
            self.assistant_id
            and self.institution_id
            and self.assistant.institution_id != self.institution_id
        ):
            raise ValidationError(
                {"assistant": "Assistant must belong to the session's Institution."}
            )


class Conversation(models.Model):
    institution = models.ForeignKey(
        "institutions.Institution",
        on_delete=models.PROTECT,
        related_name="conversations",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="conversations",
        null=True,
        blank=True,
    )
    assistant = models.ForeignKey(
        Assistant, on_delete=models.PROTECT, related_name="conversations"
    )
    widget_session = models.OneToOneField(
        WidgetSession,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="conversation",
    )
    integration = models.ForeignKey(
        "integrations.Integration",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="conversations",
    )
    external_user_id = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        user__isnull=False,
                        widget_session__isnull=True,
                        integration__isnull=True,
                        external_user_id="",
                    )
                    | models.Q(
                        user__isnull=True,
                        widget_session__isnull=False,
                        integration__isnull=True,
                        external_user_id="",
                    )
                    | (
                        models.Q(
                            user__isnull=True,
                            widget_session__isnull=True,
                            integration__isnull=False,
                        )
                        & ~models.Q(external_user_id="")
                    )
                ),
                name="conversations_single_owner",
            )
        ]

        indexes = [
            models.Index(
                fields=["integration", "external_user_id", "-updated_at", "-id"],
                name="conv_integration_user_recent",
            )
        ]

    def clean(self):
        super().clean()
        errors = {}
        if sum(
            owner is not None
            for owner in (self.user_id, self.widget_session_id, self.integration_id)
        ) != 1 or bool(self.integration_id) != bool(self.external_user_id):
            errors["widget_session"] = "Exactly one Conversation owner is required."
        if self.integration_id:
            from apps.integrations.models import Integration

            integration = Integration.objects.select_related("assistant").get(
                pk=self.integration_id
            )
            if (
                integration.institution_id != self.institution_id
                or integration.assistant_id != self.assistant_id
                or integration.assistant.institution_id != self.institution_id
            ):
                errors["integration"] = (
                    "Integration must match the Conversation's Institution and Assistant."
                )
        if self.widget_session_id:
            session = WidgetSession.objects.select_related("assistant").get(
                pk=self.widget_session_id
            )
            if (
                session.institution_id != self.institution_id
                or session.assistant_id != self.assistant_id
                or session.assistant.institution_id != self.institution_id
            ):
                errors["widget_session"] = (
                    "Session must match the Conversation's Institution and Assistant."
                )
        if self.institution_id is not None:
            for field, model in (("user", User), ("assistant", Assistant)):
                related_id = getattr(self, f"{field}_id")
                if related_id is not None:
                    owner = (
                        model.objects.filter(pk=related_id)
                        .values_list("institution_id", flat=True)
                        .first()
                    )
                    if owner != self.institution_id:
                        errors[field] = (
                            f"{field.capitalize()} must belong to the Conversation's Institution."
                        )
        if errors:
            raise ValidationError(errors)


class Message(models.Model):
    class Role(models.TextChoices):
        USER = "user", "User"
        ASSISTANT = "assistant", "Assistant"

    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="messages"
    )
    role = models.CharField(max_length=9, choices=Role.choices)
    content = models.TextField()
    sources = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(role__in=["user", "assistant"]),
                name="messages_role_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(content=""), name="messages_content_not_empty"
            ),
            models.CheckConstraint(
                condition=models.Q(role="assistant") | models.Q(sources=[]),
                name="messages_sources_only_assistant",
            ),
        ]
