import uuid

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators
from django.contrib.postgres.functions import RandomUUID
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Length
from django.db.models.lookups import LessThanOrEqual

from apps.accounts.models import User
from apps.assistants.models import Assistant

from .feedback_validation import validate_feedback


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
    public_id = models.UUIDField(
        default=uuid.uuid4, db_default=RandomUUID(), unique=True, editable=False
    )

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
    public_id = models.UUIDField(
        default=uuid.uuid4, db_default=RandomUUID(), unique=True, editable=False
    )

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


class Feedback(models.Model):
    class Rating(models.TextChoices):
        POSITIVE = "positive", "Positive"
        NEGATIVE = "negative", "Negative"

    message = models.OneToOneField(
        Message, on_delete=models.CASCADE, related_name="feedback"
    )
    institution = models.ForeignKey(
        "institutions.Institution", on_delete=models.PROTECT
    )
    rating = models.CharField(max_length=8, choices=Rating.choices)
    comment = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rating__in=["positive", "negative"]),
                name="feedback_rating_valid",
            ),
            models.CheckConstraint(
                condition=LessThanOrEqual(Length("comment"), models.Value(1000)),
                name="feedback_comment_length",
            ),
        ]
        indexes = [
            models.Index(
                fields=["institution", "-updated_at", "-id"],
                name="feedback_institution_recent",
            )
        ]

    def _validate_target(self):
        if self.message_id:
            target = Message.objects.select_related("conversation").get(
                pk=self.message_id
            )
            if target.role != Message.Role.ASSISTANT:
                raise ValidationError({"message": "An Assistant response is required."})
            if self.institution_id != target.conversation.institution_id:
                raise ValidationError(
                    {"institution": "Institution must match the Conversation."}
                )

    def clean(self):
        super().clean()
        self._validate_target()
        self.comment = validate_feedback(self.rating, self.comment)

    def save(self, *args, **kwargs):
        self._validate_target()
        self.comment = validate_feedback(self.rating, self.comment)
        return super().save(*args, **kwargs)


class KnowledgeGapMark(models.Model):
    """Derived potentially personal data; never register in Admin or an API."""

    institution = models.ForeignKey(
        "institutions.Institution", on_delete=models.PROTECT
    )
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE)
    month = models.DateField()
    category = models.CharField(max_length=32)
    taxonomy_version = models.PositiveSmallIntegerField()
    # Prospective evidence only. NULL historical marks cannot be reconstructed
    # from Message ordering and are never eligible for v2 inputs.
    cohort_month = models.DateField(null=True, blank=True)
    observation_days = models.PositiveSmallIntegerField(null=True, blank=True)
    retention_scope = models.ForeignKey(
        "KnowledgeGapRetentionScope", on_delete=models.PROTECT, null=True, blank=True
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["conversation", "month", "category", "taxonomy_version"],
                name="knowledge_gap_conversation_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    category__in=(
                        "service_channels",
                        "required_documents",
                        "deadlines",
                        "procedures",
                        "requirements",
                        "unknown",
                    )
                ),
                name="kg_mark_category_domain",
            ),
        ]
        indexes = [
            models.Index(fields=["institution", "month"], name="knowledge_gap_month")
        ]


class KnowledgeGapRetentionScope(models.Model):
    """Durable upper deadline shared by all taxonomy/publication versions.

    Retain even after physical purge; ordinary operations may only shorten it.
    Contains no question, category or link to an individual conversation.
    """

    institution = models.ForeignKey(
        "institutions.Institution", on_delete=models.PROTECT
    )
    month = models.DateField()
    deadline = models.DateTimeField()
    # NULL is the historical event-month scope, retained without reinterpretation.
    cohort_month = models.DateField(null=True, blank=True)
    # Operator-created BEFORE the cohort starts, including empty institutions.
    # Private capture cannot establish this publication-integrity evidence.
    prepared_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["institution", "month", "cohort_month"],
                nulls_distinct=False,
                name="knowledge_gap_retention_owner_unique",
            )
        ]


class KnowledgeGapCaptureEpoch(models.Model):
    """One deployment epoch per taxonomy; seeded by migration, never inferred."""

    taxonomy_version = models.PositiveSmallIntegerField(primary_key=True)
    started_at = models.DateTimeField()
    # Independent deployment boundary, never inferred from marks/traffic.
    retention_owned_from = models.DateTimeField(null=True, blank=True)
    # R1 remediation boundary; previous ownership alone did not prove integrity.
    retention_integrity_from = models.DateTimeField(null=True, blank=True)


class KnowledgeGapCoverageFailure(models.Model):
    institution = models.ForeignKey(
        "institutions.Institution", on_delete=models.PROTECT
    )
    month = models.DateField()
    taxonomy_version = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["institution", "month", "taxonomy_version"],
                name="knowledge_gap_coverage_unique",
            )
        ]


class KnowledgeGapCaptureInterval(models.Model):
    """Global operational configuration, never created/closed by private turns.

    Open intervals are provisional. Only an independent operator certification
    at closure can establish retrospective operational coverage, not completeness.
    Immutable history is enforced by the migration's database trigger.
    """

    taxonomy_version = models.PositiveSmallIntegerField()
    revision = models.CharField(max_length=64)
    configuration_digest = models.CharField(max_length=64, blank=True, default="")
    enabled = models.BooleanField()
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True)
    recorded_at = models.DateTimeField(auto_now_add=True)
    certified = models.BooleanField(default=False)
    retention_checked_at = models.DateTimeField(null=True)
    published_retention_days = models.PositiveSmallIntegerField()
    unpublished_retention_days = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(ended_at__isnull=True)
                | models.Q(ended_at__gt=models.F("started_at")),
                name="kg_interval_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(certified=False) | models.Q(ended_at__isnull=False),
                name="kg_interval_certified_closed",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    published_retention_days__lte=30,
                    unpublished_retention_days__lte=45,
                    taxonomy_version__gt=0,
                )
                & ~models.Q(revision=""),
                name="kg_interval_valid_policy",
            ),
            models.CheckConstraint(
                condition=models.Q(retention_checked_at__isnull=True)
                | (
                    models.Q(retention_checked_at__gte=models.F("started_at"))
                    & (
                        models.Q(ended_at__isnull=True)
                        | models.Q(retention_checked_at__lte=models.F("ended_at"))
                    )
                ),
                name="kg_interval_clock_bounds",
            ),
            models.UniqueConstraint(
                models.Value(1),
                condition=models.Q(ended_at__isnull=True),
                name="kg_interval_one_open",
            ),
            ExclusionConstraint(
                name="kg_interval_no_overlap",
                expressions=[
                    (
                        models.Func(
                            "started_at",
                            "ended_at",
                            models.Value("[)"),
                            function="TSTZRANGE",
                            output_field=DateTimeRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    )
                ],
            ),
        ]
        indexes = [
            models.Index(
                fields=["taxonomy_version", "started_at"],
                name="kg_interval_version_start",
            )
        ]
