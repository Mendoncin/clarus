from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.accounts.models import User
from apps.assistants.models import Assistant


class Conversation(models.Model):
    institution = models.ForeignKey(
        "institutions.Institution",
        on_delete=models.PROTECT,
        related_name="conversations",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="conversations"
    )
    assistant = models.ForeignKey(
        Assistant, on_delete=models.PROTECT, related_name="conversations"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        super().clean()
        errors = {}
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
