from datetime import UTC, date, datetime, timedelta
from threading import Barrier
from unittest.mock import Mock

import pytest
from apps.institutions import cohort_reporting as reporting
from apps.institutions import privacy
from apps.institutions.models import (
    AnalyticsCohortRelease,
    AnalyticsCohortSnapshot,
    AnalyticsPrivacyRelease,
    Institution,
)
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from .cohort_privacy_fixtures import candidate
from .test_document_processing_concurrency import _join, _start
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
pytestmark = pytest.mark.django_db(transaction=True)
MONTH = date(2026, 10, 1)
NOW = datetime(2026, 11, 9, tzinfo=UTC)


@pytest.fixture
def enabled(settings, monkeypatch, institution_env, external_checkpoint):
    settings.CLARUS_ANALYTICS_COHORT_ENABLED = True
    settings.CLARUS_ANALYTICS_ISOLATED_TEST_MODE = True
    settings.CLARUS_ANALYTICS_ACTIVITY_ENABLED = True
    settings.CLARUS_ANALYTICS_COHORT_PROFILE = candidate()
    settings.CLARUS_ANALYTICS_COHORT_OBSERVATION_DAYS = 7
    Institution.objects.all().update(created_at=datetime(2026, 10, 1, tzinfo=UTC))
    monkeypatch.setattr(timezone, "now", lambda: NOW)


def publish(tenant, family="H", month=MONTH, now=NOW):
    return reporting.publish_family(
        institution_id=tenant.institution.pk, month=month, family=family, now=now
    )


def test_concurrent_same_family_one_sampling_and_charge(
    institution_env, enabled, monkeypatch
):
    assert connection.vendor == "postgresql"
    a, _ = institution_env
    draws = Mock(return_value=0)
    monkeypatch.setattr(privacy, "discrete_laplace", draws)
    barrier = Barrier(2, timeout=5)

    def operation():
        barrier.wait()
        with transaction.atomic(durable=True):
            return publish(a).pk

    workers = [_start(operation), _start(operation)]
    assert _join(workers[0]) == _join(workers[1])
    assert AnalyticsCohortRelease.objects.count() == 1
    assert draws.call_count == 3


@pytest.mark.parametrize("compete", [False, True])
def test_concurrent_families_and_competing_budget(
    institution_env, enabled, settings, compete
):
    a, _ = institution_env
    if compete:
        # Each H/F fits 1.4 but their product (~1.649) does not.
        settings.CLARUS_ANALYTICS_COHORT_PROFILE["ceiling_ratio"] = [7, 5]
        # T must individually fit too for this fixture profile to validate.
        settings.CLARUS_ANALYTICS_COHORT_PROFILE["q"]["T"] = [999, 1000]
    barrier = Barrier(2, timeout=5)

    def operation(family):
        barrier.wait()
        result = publish(a, family)
        return result.pk if result else None

    workers = [_start(lambda: operation("H")), _start(lambda: operation("F"))]
    results = [_join(w) for w in workers]
    assert sum(x is not None for x in results) == (1 if compete else 2)
    assert AnalyticsCohortRelease.objects.count() == (1 if compete else 2)


def test_atomic_rollback_postcommit_retry_deletion_versions(
    institution_env, enabled, monkeypatch, settings
):
    a, _ = institution_env
    with pytest.raises(RuntimeError):
        with transaction.atomic():
            publish(a)
            assert _join(_start(lambda: AnalyticsCohortRelease.objects.count())) == 0
            raise RuntimeError("before commit")
    assert AnalyticsCohortRelease.objects.count() == 0
    with transaction.atomic(durable=True):
        snapshot = publish(a)
    draws = Mock(side_effect=AssertionError("Redraw"))
    monkeypatch.setattr(privacy, "discrete_laplace", draws)
    assert publish(a).pk == snapshot.pk  # Caller error after commit cannot redraw.
    monkeypatch.setattr(reporting, "DEFINITIONS_VERSION", 6)
    settings.CLARUS_ANALYTICS_COHORT_PROFILE = candidate("P3")
    assert publish(a).pk == snapshot.pk
    snapshot.delete()
    assert publish(a) is None
    assert AnalyticsCohortRelease.objects.count() == 1
    draws.assert_not_called()


def test_snapshot_insert_failure_rolls_back_reservation(
    institution_env, enabled, monkeypatch
):
    a, _ = institution_env
    monkeypatch.setattr(
        AnalyticsCohortSnapshot.objects,
        "create",
        Mock(side_effect=RuntimeError("insert failure")),
    )
    with pytest.raises(RuntimeError):
        publish(a)
    assert not AnalyticsCohortRelease.objects.exists()


@pytest.mark.parametrize("v1", [False, True])
@pytest.mark.parametrize("operation", ["update", "delete", "truncate"])
def test_database_append_only(institution_env, enabled, v1, operation):
    a, _ = institution_env
    if v1:
        row = AnalyticsPrivacyRelease.objects.create(
            institution=a.institution, month=MONTH, legacy=True
        )
    else:
        publish(a)
        row = AnalyticsCohortRelease.objects.get()
    model = type(row)
    with pytest.raises(IntegrityError, match="append-only"):
        with transaction.atomic():
            if operation == "update":
                model.objects.filter(pk=row.pk).update(charge_ratio="1")
            elif operation == "delete":
                with connection.cursor() as cursor:
                    cursor.execute(
                        f"DELETE FROM {model._meta.db_table} WHERE id=%s", [row.pk]
                    )
            else:
                with connection.cursor() as cursor:
                    cursor.execute(f"TRUNCATE {model._meta.db_table} CASCADE")
    assert model.objects.filter(pk=row.pk).exists()


def test_calendar_eligibility_creation_active_and_tenant(institution_env, enabled):
    a, b = institution_env
    profile = reporting.configured_profile()
    deadline = datetime(2026, 11, 9, tzinfo=UTC)
    assert not reporting.eligible(
        MONTH, now=deadline - timedelta(microseconds=1), profile=profile
    )
    assert reporting.eligible(MONTH, now=deadline, profile=profile)
    assert publish(a, now=deadline - timedelta(microseconds=1)) is None
    Institution.objects.filter(pk=a.institution.pk).update(is_active=False)
    assert publish(a) is None
    Institution.objects.filter(pk=a.institution.pk).update(
        is_active=True, created_at=datetime(2026, 11, 1, tzinfo=UTC)
    )
    assert publish(a) is None
    assert publish(b)
    assert not AnalyticsCohortRelease.objects.filter(institution=a.institution).exists()


def test_command_commits_and_retries_no_recharge(institution_env, enabled, monkeypatch):
    from io import StringIO

    class BrokenOutput(StringIO):
        def write(self, value):
            if "available_snapshots=" in value:
                assert (
                    _join(_start(lambda: AnalyticsCohortRelease.objects.count())) == 2
                )
                raise OSError("after commit")
            return super().write(value)

    with pytest.raises(OSError):
        call_command(
            "analytics_cohorts", month="2026-10", family="H", stdout=BrokenOutput()
        )
    monkeypatch.setattr(
        privacy, "discrete_laplace", Mock(side_effect=AssertionError("retry sampled"))
    )
    call_command("analytics_cohorts", month="2026-10", family="H", stdout=StringIO())
    assert AnalyticsCohortRelease.objects.count() == 2


def test_production_gate_cannot_be_overridden_by_profile_alone(
    institution_env, settings, monkeypatch
):
    a, _ = institution_env
    settings.CLARUS_ANALYTICS_COHORT_ENABLED = True
    settings.CLARUS_ANALYTICS_ACTIVITY_ENABLED = True
    settings.CLARUS_ANALYTICS_COHORT_PROFILE = candidate()
    settings.CLARUS_ANALYTICS_COHORT_OBSERVATION_DAYS = 7
    settings.CLARUS_ANALYTICS_ISOLATED_TEST_MODE = False
    monkeypatch.setattr(
        privacy, "discrete_laplace", Mock(side_effect=AssertionError("sampled"))
    )
    assert publish(a) is None
    assert publish(a, "T") is None
    assert not reporting.COHORT_RELEASE_APPROVED


@pytest.mark.parametrize("method", ["get", "head"])
def test_v5_reader_no_business_writes_and_cross_tenant(
    institution_env, enabled, method
):
    a, b = institution_env
    publish(b)
    with CaptureQueriesContext(connection) as queries:
        response = getattr(a.api, method)(
            "/api/institution/analytics/cohorts/", {"month": "2026-10"}
        )
    assert response.status_code == 200
    assert response["Cache-Control"] == "private, no-store"
    assert not any(
        q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        for q in queries
    )
    if method == "get":
        assert response.data["definitions_version"] == 5
        assert (
            response.data["utilization"]["conversations_started"]["state"]
            == "not_published"
        )
        assert "messages" not in response.data["utilization"]
        assert response.data["knowledge_gaps"]["state"] == "withheld_by_policy"
    assert AnalyticsCohortRelease.objects.count() == 1


def test_quarter_requires_all_three_compatible_inputs_no_new_draw(
    institution_env, enabled, monkeypatch, settings
):
    a, _ = institution_env
    later = datetime(2027, 2, 10, tzinfo=UTC)
    monkeypatch.setattr(privacy, "discrete_laplace", lambda q: 1000)
    for month in [MONTH, date(2026, 11, 1)]:
        publish(a, "F", month, later)
        publish(a, "H", month, later)
    assert reporting.quarterly_payload(
        institution_id=a.institution.pk, start=MONTH, family="F"
    ) == {"state": "not_published"}
    publish(a, "F", date(2026, 12, 1), later)
    publish(a, "H", date(2026, 12, 1), later)
    monkeypatch.setattr(
        privacy, "discrete_laplace", Mock(side_effect=AssertionError("quarter drew"))
    )
    args = dict(institution_id=a.institution.pk, start=MONTH, family="F")
    result = reporting.quarterly_payload(**args)
    assert result["state"] == "interval"
    assert reporting.quarterly_payload(**args) == result
    assert AnalyticsCohortRelease.objects.count() == 6
    AnalyticsCohortSnapshot.objects.order_by("pk").first().delete()
    assert reporting.quarterly_payload(**args) == {"state": "withheld_by_policy"}


def test_quarter_incompatible_profiles_withholds_without_resampling(
    institution_env, enabled, settings, monkeypatch
):
    # A pre-existing mixed-profile quarter is preserved but cannot be combined.
    from .test_cohort_accounting import release

    a, _ = institution_env
    first = reporting.configured_profile()
    changed = candidate("P3")
    changed["effective_from"] = "2026-11-01"  # Historical evidence only.
    other = reporting.mechanism.profile_from_dict(changed, historical=True)
    for month in reporting.quarter_months(MONTH):
        profile = first if month == MONTH else other
        for family in "HF":
            row = release(profile, month, family)
            r = AnalyticsCohortRelease.objects.create(
                institution=a.institution, **vars(row)
            )
            AnalyticsCohortSnapshot.objects.create(
                release=r,
                definitions_version=5,
                payload=reporting.family_payload(family, r.protected_cells, profile),
            )
    monkeypatch.setattr(
        privacy,
        "discrete_laplace",
        Mock(side_effect=AssertionError("quarter resampled")),
    )
    assert reporting.quarterly_payload(
        institution_id=a.institution.pk, start=MONTH, family="F"
    ) == {"state": "withheld_by_policy"}


def test_t_quarter_postprocessing_from_three_compatible_months(monkeypatch):
    from types import SimpleNamespace

    from .test_cohort_accounting import release

    profile = reporting.mechanism.profile_from_dict(candidate())
    releases = {
        month: release(profile, month, "T") for month in reporting.quarter_months(MONTH)
    }
    for r in releases.values():
        r.protected_cells = [1000, 0, 0, 0, 0]
    monkeypatch.setattr(reporting, "authorized", lambda f: True)
    monkeypatch.setattr(
        reporting,
        "read_family",
        lambda **kwargs: (releases[kwargs["month"]], SimpleNamespace()),
    )
    monkeypatch.setattr(
        privacy,
        "discrete_laplace",
        Mock(side_effect=AssertionError("T quarter sampled")),
    )
    result = reporting.quarterly_payload(institution_id=1, start=MONTH, family="T")
    assert result["state"] == "classified" and len(result["themes"]) == 1
    assert result["taxonomy_version"] == 2 and result["coverage"] == "partial"
    # This is purely statistical infrastructure; the real writer stays closed.
    assert not reporting.THEMATIC_COHORT_COVERAGE_APPROVED


@pytest.mark.parametrize("revoke", ["gate", "active"])
def test_revocation_while_waiting_for_institution_lock(
    institution_env, enabled, settings, monkeypatch, revoke
):
    from .test_analytics_f01_concurrency import waiting_for_parent

    a, _ = institution_env
    draws = Mock(side_effect=AssertionError("Revoked publisher sampled"))
    monkeypatch.setattr(privacy, "discrete_laplace", draws)
    worker = None
    try:
        with transaction.atomic():
            Institution.objects.select_for_update().get(pk=a.institution.pk)
            worker = _start(lambda: publish(a))
            waiting_for_parent(worker)
            if revoke == "gate":
                settings.CLARUS_ANALYTICS_COHORT_ENABLED = False
            else:
                Institution.objects.filter(pk=a.institution.pk).update(is_active=False)
    finally:
        result = _join(worker) if worker else "not started"
    assert result is None
    assert not AnalyticsCohortRelease.objects.exists()
    draws.assert_not_called()


def test_real_deferred_commit_failure_rolls_back_release_and_snapshot(
    institution_env, enabled
):
    from .test_cohort_accounting import release

    a, _ = institution_env
    with pytest.raises(IntegrityError) as error:
        with transaction.atomic(durable=True):
            assert publish(a)
            row = release(reporting.configured_profile(), family="F")
            AnalyticsCohortRelease.objects.create(
                institution_id=-987654321, **vars(row)
            )
            assert _join(_start(lambda: AnalyticsCohortRelease.objects.count())) == 0
    assert error.value.__cause__.sqlstate == "23503"
    assert not AnalyticsCohortRelease.objects.exists()
    assert not AnalyticsCohortSnapshot.objects.exists()
    assert publish(a)


def test_concurrent_cross_tenant_failure_isolated(
    institution_env, enabled, monkeypatch
):
    a, b = institution_env
    original = AnalyticsCohortSnapshot.objects.create

    def insert(**kwargs):
        if kwargs["release"].institution_id == a.institution.pk:
            raise RuntimeError("tenant-local rollback")
        return original(**kwargs)

    monkeypatch.setattr(AnalyticsCohortSnapshot.objects, "create", insert)
    barrier = Barrier(2, timeout=5)

    def operation(tenant):
        barrier.wait()
        try:
            result = publish(tenant)
            return result.pk if result else None
        except RuntimeError:
            return None

    workers = [_start(lambda: operation(a)), _start(lambda: operation(b))]
    assert _join(workers[0]) is None
    assert _join(workers[1]) is not None
    assert AnalyticsCohortRelease.objects.get().institution_id == b.institution.pk


def test_v2_approval_does_not_bypass_existing_activity_code_gate(
    institution_env, settings, monkeypatch
):
    from apps.institutions import disclosure

    a, _ = institution_env
    settings.CLARUS_ANALYTICS_COHORT_ENABLED = True
    settings.CLARUS_ANALYTICS_ACTIVITY_ENABLED = True
    settings.CLARUS_ANALYTICS_COHORT_PROFILE = candidate()
    settings.CLARUS_ANALYTICS_COHORT_OBSERVATION_DAYS = 7
    settings.CLARUS_ANALYTICS_ISOLATED_TEST_MODE = False
    monkeypatch.setattr(reporting, "COHORT_RELEASE_APPROVED", True)
    monkeypatch.setattr(disclosure, "ACTIVITY_RELEASE_APPROVED", False)
    assert not reporting.authorized("H")
    assert not reporting.authorized("F")
    assert publish(a) is None
    assert not AnalyticsCohortRelease.objects.exists()
