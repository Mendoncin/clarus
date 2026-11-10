"""V2 deployment metadata is activity-independent; private history is preserved."""

from datetime import UTC, date, datetime
from importlib import import_module

import pytest
from apps.conversations.models import (
    KnowledgeGapCaptureEpoch,
    KnowledgeGapMark,
    Message,
)
from apps.institutions import disclosure, monthly
from apps.institutions.models import AnalyticsMonthlyPublication
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from .f06_migration_fixtures import pre_uuid_values
from .test_institution_activity_analytics import conversation
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
pytestmark = pytest.mark.django_db(transaction=True)


def test_populated_v2_epoch_upgrade_downgrade_and_reapply(institution_env):
    a, _ = institution_env
    conv = conversation(a)
    Message.objects.create(
        conversation=conv, role="user", content="Synthetic existing source"
    )
    KnowledgeGapMark.objects.create(
        institution=a.institution,
        conversation=conv,
        month=date(2026, 10, 1),
        category="deadlines",
        taxonomy_version=1,
    )
    KnowledgeGapCaptureEpoch.objects.get_or_create(
        taxonomy_version=1, defaults={"started_at": datetime(2026, 9, 1, tzinfo=UTC)}
    )
    AnalyticsMonthlyPublication.objects.create(
        institution=a.institution,
        month=date(2026, 10, 1),
        definitions_version=4,
        policy_version=disclosure.policy_version(),
        payload=monthly.withheld_payload(),
    )
    sources = pre_uuid_values(Message.objects.order_by("pk"))
    # Compare the schema under test, without selecting later additive fields.
    mark_fields = (
        "id",
        "institution_id",
        "conversation_id",
        "month",
        "category",
        "taxonomy_version",
    )
    marks = list(KnowledgeGapMark.objects.order_by("pk").values(*mark_fields))
    snapshots = list(AnalyticsMonthlyPublication.objects.order_by("pk").values())
    old_epoch = (
        KnowledgeGapCaptureEpoch.objects.filter(pk=1)
        .values_list("started_at", flat=True)
        .get()
    )
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    v2 = [("conversations", "0006_knowledge_gap_policy_v2_epoch")]
    before = [
        (
            "conversations",
            "0005_knowledgegapcaptureepoch_knowledgegapcoveragefailure_and_more",
        )
    ]
    try:
        MigrationExecutor(connection).migrate(before)
        assert not KnowledgeGapCaptureEpoch.objects.filter(pk=2).exists()
        start = timezone.now()
        executor = MigrationExecutor(connection)
        executor.migrate(v2)
        epoch = (
            KnowledgeGapCaptureEpoch.objects.filter(pk=2)
            .values_list("started_at", flat=True)
            .get()
        )
        assert start <= epoch <= timezone.now()
        module = import_module(
            "apps.conversations.migrations.0006_knowledge_gap_policy_v2_epoch"
        )
        with connection.schema_editor() as editor:
            module.seed_v2_epoch(executor.loader.project_state(v2).apps, editor)
        assert (
            KnowledgeGapCaptureEpoch.objects.filter(pk=2)
            .values_list("started_at", flat=True)
            .get()
            == epoch
        )
        MigrationExecutor(connection).migrate(before)
        assert not KnowledgeGapCaptureEpoch.objects.filter(pk=2).exists()
        reapplied = timezone.now()
        MigrationExecutor(connection).migrate(v2)
        assert (
            KnowledgeGapCaptureEpoch.objects.filter(pk=2)
            .values_list("started_at", flat=True)
            .get()
            >= reapplied
        )
        assert (
            KnowledgeGapCaptureEpoch.objects.filter(pk=1)
            .values_list("started_at", flat=True)
            .get()
            == old_epoch
        )
        assert pre_uuid_values(Message.objects.order_by("pk")) == sources
        assert (
            list(KnowledgeGapMark.objects.order_by("pk").values(*mark_fields)) == marks
        )
        assert (
            list(AnalyticsMonthlyPublication.objects.order_by("pk").values())
            == snapshots
        )
    finally:
        MigrationExecutor(connection).migrate(latest)
