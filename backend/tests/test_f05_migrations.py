"""Additive F05 upgrades preserve history and forbid loss of owned deadlines."""

from datetime import UTC, date, datetime, timedelta

import pytest
from apps.conversations.models import (
    KnowledgeGapCaptureEpoch,
    KnowledgeGapCaptureInterval,
    KnowledgeGapMark,
    KnowledgeGapRetentionScope,
)
from django.db import IntegrityError, connection, transaction
from django.db.migrations.exceptions import IrreversibleError
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from .test_cohort_inputs import conversation, message
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
pytestmark = pytest.mark.django_db(transaction=True)
BEFORE = [("conversations", "0009_knowledgegapmark_cohort_month_and_more")]


def test_populated_upgrade_preserves_deadlines_and_does_not_certify(institution_env):
    tenant = institution_env[0]
    conv = conversation(tenant)
    message(conv, datetime(2026, 10, 1, tzinfo=UTC))
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    try:
        executor = MigrationExecutor(connection)
        executor.migrate(BEFORE)
        apps = executor.loader.project_state(BEFORE).apps
        Scope = apps.get_model("conversations", "KnowledgeGapRetentionScope")
        Mark = apps.get_model("conversations", "KnowledgeGapMark")
        Interval = apps.get_model("conversations", "KnowledgeGapCaptureInterval")
        old_deadline = datetime(2026, 10, 2, tzinfo=UTC)
        scope = Scope.objects.create(
            institution_id=tenant.institution.pk,
            month=date(2026, 10, 1),
            deadline=old_deadline,
        )
        mark = Mark.objects.create(
            institution_id=tenant.institution.pk,
            conversation_id=conv.pk,
            month=date(2026, 10, 1),
            category="deadlines",
            taxonomy_version=2,
            cohort_month=date(2026, 10, 1),
            observation_days=7,
        )
        interval = Interval.objects.create(
            taxonomy_version=2,
            revision="historical-unbound",
            enabled=False,
            started_at=datetime(2026, 9, 1, tzinfo=UTC),
            published_retention_days=30,
            unpublished_retention_days=45,
        )
        start = timezone.now()
        MigrationExecutor(connection).migrate(latest)
        assert (
            KnowledgeGapRetentionScope.objects.get(pk=scope.pk).deadline == old_deadline
        )
        assert KnowledgeGapRetentionScope.objects.get(pk=scope.pk).cohort_month is None
        assert KnowledgeGapMark.objects.get(pk=mark.pk).retention_scope_id is None
        assert (
            KnowledgeGapCaptureInterval.objects.get(pk=interval.pk).configuration_digest
            == ""
        )
        assert not KnowledgeGapCaptureInterval.objects.get(pk=interval.pk).certified
        assert all(
            e.retention_owned_from >= start
            for e in KnowledgeGapCaptureEpoch.objects.all()
        )
        # Safe reverse with only historical rows retains their exact deadlines.
        MigrationExecutor(connection).migrate(BEFORE)
        assert Scope.objects.get(pk=scope.pk).deadline == old_deadline
        MigrationExecutor(connection).migrate(latest)
    finally:
        MigrationExecutor(connection).migrate(latest)


def test_consuming_scope_cannot_be_discarded_or_extended(institution_env):
    tenant = institution_env[0]
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    scope = KnowledgeGapRetentionScope.objects.create(
        institution=tenant.institution,
        month=date(2026, 11, 1),
        cohort_month=date(2026, 10, 1),
        deadline=datetime(2026, 12, 1, tzinfo=UTC),
    )
    try:
        with pytest.raises(IrreversibleError, match="consuming-cohort"):
            MigrationExecutor(connection).migrate(BEFORE)
        # Later additive migrations may already have reversed successfully;
        # restore the current schema before using current model definitions.
        MigrationExecutor(connection).migrate(latest)
        assert (
            KnowledgeGapRetentionScope.objects.filter(pk=scope.pk)
            .values_list("deadline", flat=True)
            .get()
            == scope.deadline
        )
        with pytest.raises(IntegrityError), transaction.atomic():
            KnowledgeGapRetentionScope.objects.filter(pk=scope.pk).update(
                deadline=scope.deadline + timedelta(seconds=1)
            )
        with pytest.raises(IntegrityError), transaction.atomic():
            KnowledgeGapRetentionScope.objects.filter(pk=scope.pk).delete()
    finally:
        MigrationExecutor(connection).migrate(latest)


def test_bound_capture_history_cannot_lose_its_digest(settings):
    from apps.conversations.knowledge_gap_coverage import record_transition

    settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION = "f05-schema-off"
    row = record_transition(workers_quiesced=True)
    assert row.configuration_digest
    before = list(KnowledgeGapCaptureInterval.objects.values())
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    try:
        with pytest.raises(IrreversibleError, match="independent capture"):
            MigrationExecutor(connection).migrate(
                [("conversations", "0010_cohort_retention_ownership")]
            )
        assert list(KnowledgeGapCaptureInterval.objects.values()) == before
    finally:
        MigrationExecutor(connection).migrate(latest)
