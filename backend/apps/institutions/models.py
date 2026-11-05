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


class AnalyticsCohortRelease(models.Model):
    """Permanent v2 reservation and protected vector, independent of serializers."""

    institution = models.ForeignKey(Institution, on_delete=models.PROTECT)
    family = models.CharField(max_length=1, choices=[(f, f) for f in "HFT"])
    month = models.DateField()
    partition = models.CharField(max_length=64)
    mechanism = models.CharField(max_length=64)
    profile_version = models.CharField(max_length=64)
    profile_digest = models.CharField(max_length=64)
    profile = models.JSONField()
    charge_ratio = models.TextField()
    # Monthly releases cover exactly this cohort. Explicit bounds permit
    # independent validation without inferring coverage from publication time.
    cohort_start = models.DateField()
    cohort_end = models.DateField()
    protected_cells = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["institution", "family", "month"],
                name="analytics_cohort_family_month_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(family__in=["H", "F", "T"]),
                name="analytics_cohort_family_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    cohort_start=models.F("month"), cohort_end=models.F("month")
                ),
                name="analytics_cohort_month_coverage",
            ),
        ]


class AnalyticsCohortSnapshot(models.Model):
    release = models.OneToOneField(AnalyticsCohortRelease, on_delete=models.PROTECT)
    definitions_version = models.PositiveSmallIntegerField()
    payload = models.JSONField()
    published_at = models.DateTimeField(auto_now_add=True)
