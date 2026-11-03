"""Legacy snapshots reserve their month; accounting loss cannot authorize redraws."""

from datetime import date
from importlib import import_module

import pytest
from apps.institutions.models import (
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
)
from django.db import connection
from django.db.migrations.exceptions import IrreversibleError
from django.db.migrations.executor import MigrationExecutor

from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
pytestmark = pytest.mark.django_db(transaction=True)
BEFORE = [("institutions", "0002_analyticsmonthlypublication")]


def test_existing_multiple_version_snapshots_preserved_and_month_reserved(
    institution_env,
):
    a, _ = institution_env
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    try:
        MigrationExecutor(connection).migrate(BEFORE)
        for version in [3, 4]:
            AnalyticsMonthlyPublication.objects.create(
                institution=a.institution,
                month=date(2026, 10, 1),
                definitions_version=version,
                policy_version="existing-legacy",
                payload={"legacy": "preserved"},
            )
        before = list(AnalyticsMonthlyPublication.objects.order_by("pk").values())
        executor = MigrationExecutor(connection)
        executor.migrate(latest)
        release = AnalyticsPrivacyRelease.objects.get()
        assert (
            release.legacy
            and release.charge_ratio == "unknown"
            and release.profile == {}
        )
        assert (
            list(AnalyticsMonthlyPublication.objects.order_by("pk").values()) == before
        )
        module = import_module(
            "apps.institutions.migrations.0003_analytics_privacy_release"
        )
        with connection.schema_editor() as editor:
            module.reserve_legacy_months(
                executor.loader.project_state(latest).apps, editor
            )
        assert AnalyticsPrivacyRelease.objects.get().pk == release.pk
        with pytest.raises(
            IrreversibleError, match="consumed Analytics privacy budgets"
        ):
            MigrationExecutor(connection).migrate(BEFORE)
        assert (
            list(AnalyticsMonthlyPublication.objects.order_by("pk").values()) == before
        )
        # A snapshot deletion does not delete its accounting tombstone.
        AnalyticsMonthlyPublication.objects.all().delete()
        assert AnalyticsPrivacyRelease.objects.get().pk == release.pk
    finally:
        MigrationExecutor(connection).migrate(latest)


def test_empty_budget_table_can_reverse_and_reapply(institution_env):
    a, _ = institution_env
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    try:
        assert not AnalyticsPrivacyRelease.objects.exists()
        MigrationExecutor(connection).migrate(BEFORE)
        MigrationExecutor(connection).migrate(latest)
        assert not AnalyticsPrivacyRelease.objects.exists()
        a.institution.refresh_from_db()
    finally:
        MigrationExecutor(connection).migrate(latest)
