"""Synthetic historical configuration for isolated tests ONLY; no app imports.

Production transitions never accept dates or synthesize enabled history.
"""

from datetime import UTC, datetime


def ensure_operational_history(settings, request=None):
    from apps.conversations.models import (
        KnowledgeGapCaptureEpoch,
        KnowledgeGapCaptureInterval,
    )

    if settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED is True or (
        request is not None and "capture_enabled" in request.fixturenames
    ):
        KnowledgeGapCaptureEpoch.objects.update_or_create(
            taxonomy_version=2,
            defaults={
                "started_at": datetime(2026, 9, 1, tzinfo=UTC),
                "retention_owned_from": datetime(2026, 9, 1, tzinfo=UTC),
                "retention_integrity_from": datetime(2026, 9, 1, tzinfo=UTC),
            },
        )
        from apps.institutions.models import Institution

        from .f05_fixtures import prepare_test_cohorts

        prepare_test_cohorts(
            Institution.objects.values_list("pk", flat=True), through_year=2026
        )
    settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION = "synthetic-capture-v1"
    if KnowledgeGapCaptureInterval.objects.exists():
        return
    enabled = settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED is True or (
        request is not None and "capture_enabled" in request.fixturenames
    )
    from apps.conversations.knowledge_gap_configuration import capture_digest

    common = dict(
        configuration_digest=capture_digest(),
        taxonomy_version=2,
        revision=settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION,
        published_retention_days=30,
        unpublished_retention_days=45,
    )
    KnowledgeGapCaptureInterval.objects.create(
        **common,
        enabled=True,
        started_at=datetime(2026, 9, 1, tzinfo=UTC),
        ended_at=datetime(2026, 11, 1, tzinfo=UTC),
        certified=True,
    )
    KnowledgeGapCaptureInterval.objects.create(
        **common,
        enabled=enabled,
        started_at=datetime(2026, 11, 1, tzinfo=UTC),
    )
