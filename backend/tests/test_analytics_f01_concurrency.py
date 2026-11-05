"""F01 actual PostgreSQL commit visibility, failures and institutional races."""

from copy import deepcopy
from datetime import date
from io import StringIO
from threading import Barrier, Event
from time import monotonic
from unittest.mock import Mock

import pytest
from apps.institutions import monthly, privacy
from apps.institutions.management.commands import analytics_monthly as command
from apps.institutions.models import (
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
    Institution,
)
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from .analytics_fixtures import institution_history as institution_history
from .privacy_fixtures import test_profile as synthetic_profile
from .test_analytics_v4 import enabled as enabled_fixture
from .test_document_processing_concurrency import _join, _start
from .test_institution_analytics import REPORT_NOW
from .test_institution_users_api import institution_env as institution_fixture

enabled = enabled_fixture
institution_env = institution_fixture
pytestmark = pytest.mark.django_db(transaction=True)
MONTH = date(2026, 10, 1)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)


def counts():
    assert connection.vendor == "postgresql"
    return (
        AnalyticsPrivacyRelease.objects.count(),
        AnalyticsMonthlyPublication.objects.count(),
    )


def waiting_for_parent(worker):
    assert worker.ready.wait(3)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        holder = cursor.fetchone()[0]
        until = monotonic() + 4
        while monotonic() < until:
            if worker.result.done():
                worker.result.result()
                pytest.fail("Publisher completed without waiting on Institution")
            cursor.execute("SELECT pg_blocking_pids(%s)", [worker.pid])
            if holder in cursor.fetchone()[0]:
                return
            worker.done.wait(0.01)
    pytest.fail("Publisher did not wait on the held Institution lock")


def test_separate_connection_observes_only_committed_publication(
    institution_env, enabled
):
    a, _ = institution_env
    with transaction.atomic():
        result = monthly.publish_month(
            institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
        )
        assert counts() == (1, 1)
        assert _join(_start(counts)) == (0, 0)
    assert _join(_start(counts)) == (1, 1)
    assert AnalyticsMonthlyPublication.objects.get().pk == result.pk


def test_actual_deferred_fk_failure_at_commit_rolls_back_both_objects(
    institution_env, enabled
):
    a, _ = institution_env
    inserted = False
    with pytest.raises(IntegrityError) as error:
        with transaction.atomic(durable=True):
            assert monthly.publish_month(
                institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
            )
            # Django's PostgreSQL FK is DEFERRABLE INITIALLY DEFERRED. This INSERT
            # succeeds; PostgreSQL rejects the real outer COMMIT, not a mock.
            AnalyticsPrivacyRelease.objects.create(
                institution_id=-987654321, month=MONTH, legacy=True
            )
            inserted = True
            assert _join(_start(counts)) == (0, 0)
    assert inserted
    assert error.value.__cause__.sqlstate == "23503"
    assert _join(_start(counts)) == (0, 0)
    assert monthly.publish_month(
        institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
    )
    assert _join(_start(counts)) == (1, 1)


def test_post_commit_output_failure_and_command_retry_reuse_snapshot(
    institution_env, enabled, monkeypatch
):
    a, b = institution_env
    Institution.objects.filter(pk=b.institution.pk).update(is_active=False)
    samples = Mock(wraps=privacy.discrete_laplace)
    monkeypatch.setattr(privacy, "discrete_laplace", samples)

    class BrokenOutput(StringIO):
        def write(self, message):
            if "Analytics publication results:" in message:
                assert _join(_start(counts)) == (1, 1)
                raise OSError("Synthetic caller failure AFTER durable commit")
            return super().write(message)

    with pytest.raises(OSError, match="AFTER durable commit"):
        call_command("analytics_monthly", month="2026-10", stdout=BrokenOutput())
    before = list(AnalyticsMonthlyPublication.objects.values())
    ledger = list(AnalyticsPrivacyRelease.objects.values())
    assert samples.call_count == 4
    call_command("analytics_monthly", month="2026-10", stdout=StringIO())
    assert list(AnalyticsMonthlyPublication.objects.values()) == before
    assert list(AnalyticsPrivacyRelease.objects.values()) == ledger
    assert samples.call_count == 4
    assert (
        a.api.get("/api/institution/analytics/").json()["publication"]["state"]
        == "published"
    )


def test_operational_command_rejects_enclosing_application_transaction(
    institution_env, enabled
):
    with transaction.atomic():
        with pytest.raises(RuntimeError, match="durable"):
            call_command("analytics_monthly", month="2026-10", stdout=StringIO())
        assert counts() == (0, 0)
    assert _join(_start(counts)) == (0, 0)


def test_two_months_compete_for_one_remaining_release(
    institution_env, enabled, settings, monkeypatch
):
    a, _ = institution_env
    settings.CLARUS_ANALYTICS_FIRST_MONTH = "2026-09"
    profile = deepcopy(synthetic_profile())
    profile["cumulative_limit_ratio"] = [2, 1]
    settings.CLARUS_ANALYTICS_PRIVACY_PROFILE = profile
    barrier = Barrier(2, timeout=5)
    samples = Mock(wraps=privacy.discrete_laplace)
    monkeypatch.setattr(privacy, "discrete_laplace", samples)

    def publish(month):
        barrier.wait()
        result = monthly.publish_month(
            institution_id=a.institution.pk, month=month, now=REPORT_NOW
        )
        return result.month if result else None

    workers = [
        _start(lambda: publish(date(2026, 9, 1))),
        _start(lambda: publish(MONTH)),
    ]
    results = [_join(worker) for worker in workers]
    assert sum(result is not None for result in results) == 1
    assert counts() == (1, 1)
    assert (
        AnalyticsPrivacyRelease.objects.get().month
        == AnalyticsMonthlyPublication.objects.get().month
    )
    assert samples.call_count == 4


def test_waiting_publisher_recovers_after_first_transaction_rolls_back(
    institution_env, enabled
):
    a, _ = institution_env
    worker = None
    try:
        with transaction.atomic():
            assert monthly.publish_month(
                institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
            )
            worker = _start(
                lambda: (
                    monthly.publish_month(
                        institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
                    ).pk
                )
            )
            waiting_for_parent(worker)
            transaction.set_rollback(True)
    finally:
        result = _join(worker) if worker else None
    assert result is not None
    assert counts() == (1, 1)
    assert AnalyticsMonthlyPublication.objects.get().pk == result


def test_command_enumeration_does_not_authorize_deactivated_institution(
    institution_env, enabled, monkeypatch
):
    a, b = institution_env
    Institution.objects.filter(pk=b.institution.pk).update(is_active=False)
    sample = Mock(side_effect=AssertionError("Deactivated Institution sampled"))
    monkeypatch.setattr(privacy, "discrete_laplace", sample)
    entered = Event()
    original = command.publish_month

    def enumerated(**kwargs):
        entered.set()
        return original(**kwargs)

    monkeypatch.setattr(command, "publish_month", enumerated)
    worker = None
    output = StringIO()
    try:
        with transaction.atomic():
            institution = Institution.objects.select_for_update().get(
                pk=a.institution.pk
            )
            institution.is_active = False
            institution.save(update_fields=["is_active"])
            worker = _start(
                lambda: call_command(
                    "analytics_monthly", month="2026-10", stdout=output
                )
            )
            assert entered.wait(4), (
                "Command did not enumerate the still-committed active row"
            )
            waiting_for_parent(worker)
    finally:
        if worker:
            _join(worker)
    assert counts() == (0, 0)
    assert "available_snapshots=0; skipped=1" in output.getvalue()
    sample.assert_not_called()


def test_concurrent_institution_creation_never_initializes_any_ledger(enabled):
    barrier = Barrier(2, timeout=5)

    def create(slug):
        barrier.wait()
        return Institution.objects.create(name=slug, slug=slug).pk

    workers = [_start(lambda: create("created-a")), _start(lambda: create("created-b"))]
    assert _join(workers[0]) != _join(workers[1])
    assert Institution.objects.count() == 2
    assert counts() == (0, 0)


def test_failed_tenant_does_not_affect_other_tenant(
    institution_env, enabled, monkeypatch
):
    a, b = institution_env
    original = AnalyticsMonthlyPublication.objects.create

    def persist(**kwargs):
        if kwargs["institution_id"] == a.institution.pk:
            return original(**{**kwargs, "policy_version": None})
        return original(**kwargs)

    monkeypatch.setattr(AnalyticsMonthlyPublication.objects, "create", persist)
    barrier = Barrier(2, timeout=5)

    def publish(tenant):
        barrier.wait()
        try:
            return monthly.publish_month(
                institution_id=tenant.institution.pk, month=MONTH, now=REPORT_NOW
            ).pk
        except IntegrityError:
            return None

    workers = [_start(lambda: publish(a)), _start(lambda: publish(b))]
    assert _join(workers[0]) is None
    assert _join(workers[1]) is not None
    assert counts() == (1, 1)
    assert AnalyticsPrivacyRelease.objects.get().institution_id == b.institution.pk


def test_creation_rollback_and_retry_never_charge_a_release(enabled):
    with pytest.raises(RuntimeError):
        with transaction.atomic():
            Institution.objects.create(name="Abort", slug="aborted-creation")
            assert (
                _join(
                    _start(
                        lambda: Institution.objects.filter(
                            slug="aborted-creation"
                        ).exists()
                    )
                )
                is False
            )
            raise RuntimeError("Rollback successful Institution INSERT")
    assert (
        _join(
            _start(lambda: Institution.objects.filter(slug="aborted-creation").exists())
        )
        is False
    )
    Institution.objects.create(name="Retry", slug="aborted-creation")
    assert (
        _join(
            _start(lambda: Institution.objects.filter(slug="aborted-creation").exists())
        )
        is True
    )
    assert _join(_start(counts)) == (0, 0)


def test_gate_revocation_while_waiting_for_parent_prevents_reservation(
    institution_env, enabled, settings, monkeypatch
):
    a, _ = institution_env
    sampler = Mock(side_effect=AssertionError("Revoked publication sampled"))
    monkeypatch.setattr(privacy, "discrete_laplace", sampler)
    worker = None
    try:
        with transaction.atomic():
            Institution.objects.select_for_update().get(pk=a.institution.pk)
            worker = _start(
                lambda: monthly.publish_month(
                    institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
                )
            )
            waiting_for_parent(worker)
            settings.CLARUS_ANALYTICS_ACTIVITY_ENABLED = False
            settings.CLARUS_ANALYTICS_THEMES_ENABLED = False
    finally:
        result = _join(worker) if worker else "not_started"
    assert result is None
    assert counts() == (0, 0)
    sampler.assert_not_called()
