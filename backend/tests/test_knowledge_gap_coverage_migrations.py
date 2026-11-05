"""Schema-only N1 migration preserves private records and invents no coverage."""

from datetime import date

import pytest
from apps.conversations.models import (
    KnowledgeGapCaptureInterval,
    KnowledgeGapCoverageFailure,
)
from apps.institutions.models import (
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
)
from django.db import connection
from django.db.migrations.exceptions import IrreversibleError
from django.db.migrations.executor import MigrationExecutor

from .test_institution_activity_analytics import conversation, message
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
pytestmark = pytest.mark.django_db(transaction=True)
BEFORE = [("conversations", "0007_knowledge_gap_retention_scope")]


def test_populated_upgrade_preserves_data_without_enabled_backfill_and_empty_reverse(
    institution_env,
):
    a, _ = institution_env
    conv = conversation(a)
    response = message(conv, "assistant")
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    try:
        executor = MigrationExecutor(connection)
        executor.migrate(BEFORE)
        Mark = executor.loader.project_state(BEFORE).apps.get_model(
            "conversations", "KnowledgeGapMark"
        )
        scope = {"institution": a.institution, "month": date(2026, 10, 1)}
        Mark.objects.create(
            institution_id=a.institution.pk,
            month=scope["month"],
            conversation_id=conv.pk,
            category="unknown",
            taxonomy_version=2,
        )
        KnowledgeGapCoverageFailure.objects.create(**scope, taxonomy_version=2)
        AnalyticsMonthlyPublication.objects.create(
            **scope,
            definitions_version=4,
            policy_version="prior",
            payload={"prior": "preserved"},
        )
        AnalyticsPrivacyRelease.objects.create(**scope, legacy=True)
        models = (
            Mark,
            KnowledgeGapCoverageFailure,
            AnalyticsMonthlyPublication,
            AnalyticsPrivacyRelease,
        )
        original = [list(model.objects.values()) for model in models]
        MigrationExecutor(connection).migrate(latest)
        assert not KnowledgeGapCaptureInterval.objects.exists()
        assert [list(model.objects.values()) for model in models] == original
        MigrationExecutor(connection).migrate(BEFORE)
        MigrationExecutor(connection).migrate(latest)
        assert not KnowledgeGapCaptureInterval.objects.exists()
        assert [list(model.objects.values()) for model in models] == original
        response.refresh_from_db()
    finally:
        MigrationExecutor(connection).migrate(latest)


def test_populated_history_cannot_be_discarded_by_reverse(settings):
    from apps.conversations.knowledge_gap_coverage import record_transition

    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION = "schema-test-off"
    record_transition(workers_quiesced=True)
    before = list(KnowledgeGapCaptureInterval.objects.values())
    try:
        with pytest.raises(IrreversibleError, match="independent capture"):
            MigrationExecutor(connection).migrate(BEFORE)
        assert list(KnowledgeGapCaptureInterval.objects.values()) == before
    finally:
        MigrationExecutor(connection).migrate(latest)
