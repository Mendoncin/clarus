"""Provisional F07 scenarios from the binding briefing; original §22 unavailable."""

import json
from datetime import UTC, date, datetime, timedelta
from io import StringIO
from threading import Barrier
from unittest.mock import Mock

import pytest
from apps.conversations.models import KnowledgeGapRetentionScope
from apps.institutions.models import (
    AnalyticsCohortRelease,
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
    Institution,
)
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import Client, override_settings
from django.test.utils import CaptureQueriesContext
from drf_spectacular.generators import SchemaGenerator

from .test_document_processing_concurrency import _join, _start
from .test_f05_retention import add_mark
from .test_f05_retention import enabled as enabled
from .test_f05_retention import institution_env as institution_env
from .test_f05_retention import pilot as pilot

pytestmark = pytest.mark.django_db(transaction=True)
COHORT = date(2029, 1, 1)


def run_prepare(**options):
    output = StringIO()
    call_command("prepare_thematic_retention", stdout=output, **options)
    return output.getvalue()


def retention_state():
    from .test_f05_rr_preparation import preparation_history

    return preparation_history()


def test_retired_namespace_methods_aliases_schema_and_no_queries(
    django_assert_num_queries,
):
    paths = [
        "sessions/",
        "conversations/",
        "conversations/1/",
        "conversations/1/messages/",
        "conversations/1/messages/2/feedback/",
        "conversations/malformed/messages/",
    ]
    bodies = []
    with override_settings(DEBUG=False):
        for suffix in paths:
            for trailing in (True, False):
                path = "/api/integration/" + (
                    suffix if trailing else suffix.rstrip("/")
                )
                for method in (
                    "GET",
                    "HEAD",
                    "POST",
                    "PUT",
                    "PATCH",
                    "DELETE",
                    "OPTIONS",
                    "TRACE",
                ):
                    with django_assert_num_queries(0):
                        response = Client().generic(
                            method,
                            path,
                            HTTP_AUTHORIZATION="IntegrationSession invalid",
                        )
                    assert response.status_code == 404
                    assert "Location" not in response
                    if method != "HEAD":
                        bodies.append(response.content)
    assert len(set(bodies)) == 1
    paths = SchemaGenerator().get_schema(request=None, public=True)["paths"]
    assert not any(p.startswith("/api/integration/") for p in paths)
    assert "/api/v2/integration/sessions/" in paths


def test_all_institutions_including_inactive_idempotent_and_verify_read_only(
    pilot, institution_env
):
    _, clock = pilot
    clock[0] = datetime(2028, 12, 22, tzinfo=UTC)
    Institution.objects.filter(pk=institution_env[1].institution.pk).update(
        is_active=False
    )
    run_prepare(all_institutions=True, next_cohort=True)
    prepared = retention_state()
    assert (
        KnowledgeGapRetentionScope.objects.filter(cohort_month=COHORT).count()
        == Institution.objects.count() * 2
    )
    run_prepare(all_institutions=True, next_cohort=True)
    assert retention_state() == prepared
    with CaptureQueriesContext(connection) as queries:
        run_prepare(all_institutions=True, next_cohort=True, verify=True)
    assert retention_state() == prepared
    assert not any(
        q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        for q in queries
    )
    assert not AnalyticsCohortRelease.objects.exists()


def test_verify_missing_does_not_prepare(pilot):
    tenant, clock = pilot
    clock[0] = datetime(2028, 12, 22, tzinfo=UTC)
    before = retention_state()
    with pytest.raises(CommandError):
        run_prepare(institution=tenant.institution.pk, next_cohort=True, verify=True)
    assert retention_state() == before


def test_preparation_partial_failure_continues_and_sanitizes(
    pilot, institution_env, monkeypatch
):
    from apps.conversations.management.commands import (
        prepare_thematic_retention as command,
    )

    original = command.prepare_cohort_retention
    failed = institution_env[0].institution.pk
    pilot[1][0] = datetime(2028, 12, 22, tzinfo=UTC)

    def prepare(**kwargs):
        if kwargs["institution_id"] == failed:
            raise ValueError("private QUESTION token=SECRET")
        return original(**kwargs)

    monkeypatch.setattr(command, "prepare_cohort_retention", prepare)
    output = StringIO()
    with pytest.raises(CommandError) as error:
        call_command(
            "prepare_thematic_retention",
            all_institutions=True,
            next_cohort=True,
            stdout=output,
        )
    assert "SECRET" not in output.getvalue() + str(error.value)
    assert (
        KnowledgeGapRetentionScope.objects.filter(
            institution=institution_env[1].institution, cohort_month=COHORT
        ).count()
        == 2
    )
    events = [
        json.loads(line)
        for line in output.getvalue().splitlines()
        if line.startswith("{")
    ]
    assert events[0]["state"] == "started"
    assert events[-1]["state"] == "partial"
    assert events[-1]["failures"] == 1
    assert events[-1]["succeeded"] == 1
    assert events[-1]["timestamp"].endswith("Z")
    assert events[0]["run_id"] == events[-1]["run_id"]


def test_preparation_concurrent_preserves_deadlines(pilot):
    tenant, clock = pilot
    clock[0] = datetime(2028, 12, 22, tzinfo=UTC)
    barrier = Barrier(2, timeout=10)

    def prepare():
        barrier.wait()
        return run_prepare(institution=tenant.institution.pk, cohort="2029-01")

    workers = [_start(prepare), _start(prepare)]
    for worker in workers:
        _join(worker)
    scopes = KnowledgeGapRetentionScope.objects.filter(
        institution=tenant.institution, cohort_month=COHORT
    )
    assert scopes.count() == 2
    before = list(scopes.order_by("pk").values())
    run_prepare(institution=tenant.institution.pk, cohort="2029-01")
    assert list(scopes.order_by("pk").values()) == before


@pytest.mark.parametrize("days", [10, 5, 2])
def test_utc_milestones_and_missed_deadline(pilot, days):
    tenant, clock = pilot
    deadline = datetime(2029, 1, 1, tzinfo=UTC)
    clock[0] = deadline - timedelta(days=days)
    run_prepare(institution=tenant.institution.pk, next_cohort=True)
    clock[0] = deadline
    before = retention_state()
    with pytest.raises(CommandError):
        run_prepare(institution=tenant.institution.pk, cohort="2029-01")
    assert retention_state() == before
    # A missed/current cohort never prevents preparing the following valid one.
    run_prepare(institution=tenant.institution.pk, next_cohort=True)
    assert (
        KnowledgeGapRetentionScope.objects.filter(
            institution=tenant.institution, cohort_month=date(2029, 2, 1)
        ).count()
        == 2
    )


@pytest.mark.parametrize(
    "options",
    [
        dict(all_institutions=True, institution=1, next_cohort=True),
        dict(institution=1, next_cohort=True, cohort="2029-01"),
        dict(all_institutions=True),
        dict(next_cohort=True),
    ],
)
def test_preparation_ambiguous_arguments_rejected(options):
    with pytest.raises((CommandError, TypeError)):
        run_prepare(**options)


def test_cleanup_partial_failure_continues_without_publication(
    pilot, institution_env, monkeypatch
):
    from apps.institutions import monthly

    tenant, clock = pilot
    mark = add_mark(
        tenant,
        clock,
        datetime(2026, 10, 1, tzinfo=UTC),
        datetime(2026, 10, 2, tzinfo=UTC),
    )
    # A second tenant with a separate expired mark is created by the same trusted capture fixture.
    other = institution_env[1]
    from apps.conversations.models import KnowledgeGapMark

    from .analytics_db_owner import owner_maintenance
    from .test_cohort_inputs import conversation

    with owner_maintenance(trigger="kg_prepared_owner_guard"):
        other_mark = KnowledgeGapMark.objects.create(
            institution=other.institution,
            conversation=conversation(other),
            month=date(2026, 10, 1),
            category="deadlines",
            taxonomy_version=2,
        )
    clock[0] = datetime(2027, 3, 1, tzinfo=UTC)
    original = monthly.mark_deadline

    def deadline(**kwargs):
        if kwargs["institution_id"] == tenant.institution.pk:
            raise ValueError("PRIVATE token=SECRET")
        return original(**kwargs)

    monkeypatch.setattr(monthly, "mark_deadline", deadline)
    monkeypatch.setattr(
        monthly, "publish_month", Mock(side_effect=AssertionError("published v4"))
    )
    output, errors = StringIO(), StringIO()
    with pytest.raises(CommandError):
        call_command(
            "analytics_monthly", cleanup_only=True, stdout=output, stderr=errors
        )
    assert KnowledgeGapMark.objects.filter(pk=mark.pk).exists()
    assert not KnowledgeGapMark.objects.filter(pk=other_mark.pk).exists()
    assert not AnalyticsMonthlyPublication.objects.exists()
    assert not AnalyticsPrivacyRelease.objects.exists()
    assert "SECRET" not in output.getvalue() + errors.getvalue()
    assert "status=success" not in output.getvalue()


def test_verify_is_enforced_read_only_by_postgresql(pilot, monkeypatch):
    from apps.conversations.management.commands.prepare_thematic_retention import (
        Command,
    )

    tenant, clock = pilot
    clock[0] = datetime(2028, 12, 22, tzinfo=UTC)
    before = retention_state()

    def forbidden_write(*args):
        Institution.objects.create(name="must rollback", slug="verify-must-not-write")

    monkeypatch.setattr(Command, "verify", staticmethod(forbidden_write))
    with pytest.raises(CommandError):
        run_prepare(institution=tenant.institution.pk, next_cohort=True, verify=True)
    assert not Institution.objects.filter(slug="verify-must-not-write").exists()
    assert retention_state() == before


def test_cleanup_incompatible_configuration_never_publishes(settings, monkeypatch):
    from apps.institutions.management.commands import analytics_monthly

    settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = 46
    publish = Mock(side_effect=AssertionError("v4 must never publish"))
    monkeypatch.setattr(analytics_monthly, "publish_month", publish)
    out = StringIO()
    with pytest.raises(CommandError):
        call_command(
            "analytics_monthly", cleanup_only=True, stdout=out, stderr=StringIO()
        )
    publish.assert_not_called()
    assert not AnalyticsPrivacyRelease.objects.exists()
    assert not AnalyticsMonthlyPublication.objects.exists()
