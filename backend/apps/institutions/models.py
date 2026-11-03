from django.db import models
from django.db.models.functions import Lower


class Institution(models.Model):
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(slug=Lower("slug")),
                name="institutions_slug_lowercase",
            ),
            models.CheckConstraint(
                condition=~models.Q(slug=""),
                name="institutions_slug_not_empty",
            ),
        ]

    def __str__(self):
        return self.name


class AnalyticsMonthlyPublication(models.Model):
    institution = models.ForeignKey(Institution, on_delete=models.PROTECT)
    month = models.DateField()
    definitions_version = models.PositiveSmallIntegerField()
    policy_version = models.CharField(max_length=64)
    published_at = models.DateTimeField(auto_now_add=True)
    payload = models.JSONField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["institution", "month", "definitions_version"],
                name="analytics_month_definition_unique",
            )
        ]


class AnalyticsPrivacyRelease(models.Model):
    """Permanent release tombstone/accounting; deliberately no FK to snapshots.

    Deleting a snapshot must not authorize another independent draw. Legacy
    releases have unknown privacy cost and are explicitly outside DP claims.
    """

    institution = models.ForeignKey(Institution, on_delete=models.PROTECT)
    month = models.DateField()
    legacy = models.BooleanField(default=False)
    profile_digest = models.CharField(max_length=64, blank=True)
    profile = models.JSONField(default=dict)
    charge_ratio = models.TextField(default="unknown")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["institution", "month"], name="analytics_privacy_month_unique"
            )
        ]
