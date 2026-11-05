"""Additive migrations on populated history, no historical metadata guesses."""

from datetime import date

import pytest
from apps.conversations.models import KnowledgeGapMark
from apps.institutions.models import (
    AnalyticsCohortRelease,
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
)
from django.db import connection
from django.db.migrations.exceptions import IrreversibleError
from django.db.migrations.executor import MigrationExecutor

from .analytics_db_owner import owner_maintenance
from .cohort_privacy_fixtures import candidate
from .test_cohort_accounting import release
from .test_cohort_inputs import conversation
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
pytestmark = pytest.mark.django_db(transaction=True)


def test_populated_v1_history_and_marks_unchanged(institution_env):
    a, _ = institution_env
    month = date(2026, 10, 1)
    conv = conversation(a)
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    before = [
        ("institutions", "0003_analytics_privacy_release"),
        ("conversations", "0008_knowledge_gap_capture_interval"),
    ]
    try:
        executor = MigrationExecutor(connection)
        executor.migrate(before)
        apps = executor.loader.project_state(before).apps
        apps.get_model("conversations", "KnowledgeGapMark").objects.create(
            institution_id=a.institution.pk,
            conversation_id=conv.pk,
            month=month,
            category="unknown",
            taxonomy_version=2,
        )
        AnalyticsPrivacyRelease.objects.create(
            institution=a.institution, month=month, legacy=True
        )
        AnalyticsMonthlyPublication.objects.create(
            institution=a.institution,
            month=month,
            definitions_version=3,
            policy_version="unaltered",
            payload={"legacy": "unchanged"},
        )
        old_release = list(AnalyticsPrivacyRelease.objects.values())
        old_snapshot = list(AnalyticsMonthlyPublication.objects.values())
        MigrationExecutor(connection).migrate(latest)
        assert list(AnalyticsPrivacyRelease.objects.values()) == old_release
        assert list(AnalyticsMonthlyPublication.objects.values()) == old_snapshot
        mark = KnowledgeGapMark.objects.get()
        assert mark.cohort_month is None and mark.observation_days is None
        assert not AnalyticsCohortRelease.objects.exists()
    finally:
        MigrationExecutor(connection).migrate(latest)


def test_schema_reversal_cannot_erase_consumed_v2(institution_env):
    from apps.institutions.cohort_privacy import profile_from_dict

    a, _ = institution_env
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    AnalyticsCohortRelease.objects.create(
        institution=a.institution, **vars(release(profile_from_dict(candidate())))
    )
    try:
        with pytest.raises(IrreversibleError, match="consumed cohort"):
            MigrationExecutor(connection).migrate(
                [("institutions", "0003_analytics_privacy_release")]
            )
        assert AnalyticsCohortRelease.objects.count() == 1
    finally:
        # Explicit schema-owner fixture cleanup permits restoring migration
        # state after exercising the irreversible-operation guard.
        with owner_maintenance(trigger="analytics_release_immutable"):
            AnalyticsCohortRelease.objects.all().delete()
        MigrationExecutor(connection).migrate(latest)
