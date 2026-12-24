"""Backfill and guarded rollback must not erase established retention limits."""

from datetime import UTC, date, datetime, timedelta
from importlib import import_module

import pytest
from apps.conversations.models import (
    KnowledgeGapCoverageFailure,
    KnowledgeGapRetentionScope,
    Message,
)
from apps.institutions.models import AnalyticsMonthlyPublication
from django.db import connection
from django.db.migrations.exceptions import IrreversibleError
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from .f06_migration_fixtures import pre_uuid_values
from .test_institution_activity_analytics import conversation, message
from .test_institution_users_api import institution_env as institution_fixture
from .test_knowledge_gap_retention import MONTH, publication

institution_env = institution_fixture
pytestmark = pytest.mark.django_db(transaction=True)
BEFORE = [("conversations", "0006_knowledge_gap_policy_v2_epoch")]
# Before the unpublished deadline of the November scope (2026-12-11), so only the
# recorded coverage failure can expire that scope at the migration instant.
NOW = datetime(2026, 11, 20, 12, tzinfo=UTC)


def test_backfill_existing_versions_and_failure_then_guard_populated_reverse(
    institution_env, settings, monkeypatch
):
    monkeypatch.setattr(timezone, "now", lambda: NOW)
    a, b = institution_env
    conv = conversation(a)
    message(conv, "user")
    targets = ((a, conv, 1), (a, conversation(a), 2), (b, conversation(b), 2))
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    try:
        executor = MigrationExecutor(connection)
        executor.migrate(BEFORE)
        Mark = executor.loader.project_state(BEFORE).apps.get_model(
            "conversations", "KnowledgeGapMark"
        )
        settings.CLARUS_KNOWLEDGE_RETENTION_DAYS = 1
        settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = 10
        for tenant, target, version in targets:
            Mark.objects.create(
                institution_id=tenant.institution.pk,
                conversation_id=target.pk,
                month=MONTH,
                category="deadlines",
                taxonomy_version=version,
            )
        early = datetime(2026, 11, 8, tzinfo=UTC)
        publication(a, early, version=3)
        publication(a, early + timedelta(days=1), version=4)
        # A previous loss has no reason code: it must conservatively invalidate
        # the whole scope, including future taxonomy versions.
        recent = date(2026, 11, 1)
        KnowledgeGapCoverageFailure.objects.create(
            institution=a.institution, month=recent, taxonomy_version=1
        )
        # This scope expired before the migration instant (NOW). Its coverage
        # failure must not move the deadline forward to that instant (E5RV-01).
        expired = date(2026, 9, 1)
        KnowledgeGapCoverageFailure.objects.create(
            institution=b.institution, month=expired, taxonomy_version=1
        )
        models = (
            Mark,
            Message,
            AnalyticsMonthlyPublication,
            KnowledgeGapCoverageFailure,
        )
        before = [pre_uuid_values(model.objects.order_by("pk")) for model in models]
        executor = MigrationExecutor(connection)
        executor.migrate(latest)
        assert KnowledgeGapRetentionScope.objects.get(
            institution=a.institution, month=MONTH
        ).deadline == early + timedelta(days=1)
        assert KnowledgeGapRetentionScope.objects.get(
            institution=b.institution, month=MONTH
        ).deadline == datetime(2026, 11, 11, tzinfo=UTC)
        assert (
            KnowledgeGapRetentionScope.objects.get(
                institution=a.institution, month=recent
            ).deadline
            == NOW
        )
        assert KnowledgeGapRetentionScope.objects.get(
            institution=b.institution, month=expired
        ).deadline == datetime(2026, 10, 11, tzinfo=UTC)
        assert [
            pre_uuid_values(model.objects.order_by("pk")) for model in models
        ] == before
        deadlines = list(KnowledgeGapRetentionScope.objects.order_by("pk").values())
        # Neither longer limits nor a later run may extend established deadlines.
        monkeypatch.setattr(timezone, "now", lambda: NOW + timedelta(days=60))
        settings.CLARUS_KNOWLEDGE_RETENTION_DAYS = 30
        settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = 45
        module = import_module(
            "apps.conversations.migrations.0007_knowledge_gap_retention_scope"
        )
        with connection.schema_editor() as editor:
            module.seed_deadlines(executor.loader.project_state(latest).apps, editor)
        assert (
            list(KnowledgeGapRetentionScope.objects.order_by("pk").values())
            == deadlines
        )
        with pytest.raises(IrreversibleError, match="retention deadlines"):
            MigrationExecutor(connection).migrate(BEFORE)
        # Earlier additive migrations may have reversed before the older guard.
        MigrationExecutor(connection).migrate(latest)
        assert (
            list(KnowledgeGapRetentionScope.objects.order_by("pk").values())
            == deadlines
        )
        assert [
            pre_uuid_values(model.objects.order_by("pk")) for model in models
        ] == before
    finally:
        MigrationExecutor(connection).migrate(latest)


def test_empty_retention_metadata_can_reverse_and_reapply_preserving_source(
    institution_env,
):
    a, _ = institution_env
    conv = conversation(a)
    message(conv, "user")
    source = pre_uuid_values(Message.objects)
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    try:
        assert not KnowledgeGapRetentionScope.objects.exists()
        MigrationExecutor(connection).migrate(BEFORE)
        assert pre_uuid_values(Message.objects) == source
        MigrationExecutor(connection).migrate(latest)
        assert pre_uuid_values(Message.objects) == source
        assert not KnowledgeGapRetentionScope.objects.exists()
    finally:
        MigrationExecutor(connection).migrate(latest)
