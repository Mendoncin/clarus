"""Populated 0011 compatibility; no changed deadline or retrospective attestation."""

from datetime import UTC, date, datetime

import pytest
from apps.conversations.models import (
    KnowledgeGapCaptureEpoch,
    KnowledgeGapMark,
    KnowledgeGapRetentionScope,
)
from django.db import IntegrityError, connection, transaction
from django.db.migrations.exceptions import IrreversibleError
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from .test_cohort_inputs import conversation
from .test_f05_retention import enabled as enabled
from .test_f05_retention import institution_env as institution_env
from .test_f05_retention import pilot as pilot

pytestmark = pytest.mark.django_db(transaction=True)
BEFORE = [("conversations", "0011_capture_configuration_digest")]


def test_r1_r5_populated_0011_upgrade_preserves_unknown_history(institution_env):
    tenant = institution_env[0]
    conv = conversation(tenant)
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    try:
        executor = MigrationExecutor(connection)
        executor.migrate(BEFORE)
        apps = executor.loader.project_state(BEFORE).apps
        Scope = apps.get_model("conversations", "KnowledgeGapRetentionScope")
        Mark = apps.get_model("conversations", "KnowledgeGapMark")
        Epoch = apps.get_model("conversations", "KnowledgeGapCaptureEpoch")
        Epoch.objects.update_or_create(
            taxonomy_version=2,
            defaults=dict(
                started_at=datetime(2026, 9, 1, tzinfo=UTC),
                retention_owned_from=datetime(2026, 9, 1, tzinfo=UTC),
            ),
        )
        deadline = datetime(2026, 10, 2, tzinfo=UTC)
        scope = Scope.objects.create(
            institution_id=tenant.institution.pk,
            month=date(2026, 10, 1),
            deadline=deadline,
        )
        old = Mark.objects.create(
            institution_id=tenant.institution.pk,
            conversation_id=conv.pk,
            month=date(2026, 10, 1),
            category="unknown_historical_category",
            taxonomy_version=1,
        )
        before = timezone.now()
        MigrationExecutor(connection).migrate(latest)
        upgraded = KnowledgeGapRetentionScope.objects.get(pk=scope.pk)
        assert upgraded.deadline == deadline and upgraded.prepared_at is None
        assert (
            KnowledgeGapMark.objects.get(pk=old.pk).category
            == "unknown_historical_category"
        )
        assert KnowledgeGapMark.objects.get(pk=old.pk).retention_scope_id is None
        assert (
            KnowledgeGapCaptureEpoch.objects.get(
                taxonomy_version=2
            ).retention_integrity_from
            >= before
        )
        # NOT VALID preserves the old row, not authorization for new bad values.
        with pytest.raises(IntegrityError), transaction.atomic():
            KnowledgeGapMark.objects.create(
                institution=tenant.institution,
                conversation=conv,
                month=date(2026, 11, 1),
                category="unknown_historical_category",
                taxonomy_version=1,
            )
        MigrationExecutor(connection).migrate(BEFORE)
        assert Scope.objects.get(pk=scope.pk).deadline == deadline
    finally:
        MigrationExecutor(connection).migrate(latest)


def test_r1_prepared_metadata_cannot_be_silently_rolled_back(pilot):
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    before = list(KnowledgeGapRetentionScope.objects.values())
    try:
        with pytest.raises(
            IrreversibleError, match="prospective retention preparation"
        ):
            MigrationExecutor(connection).migrate(BEFORE)
        assert before == list(KnowledgeGapRetentionScope.objects.values())
    finally:
        MigrationExecutor(connection).migrate(latest)
