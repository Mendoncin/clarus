"""Real PostgreSQL advisory/parent locks and N1 recovery/publication races."""

from datetime import UTC, date, datetime
from threading import Barrier

import pytest
from apps.conversations import knowledge_gaps
from apps.conversations.knowledge_gap_coverage import month_covered, record_transition
from apps.conversations.models import (
    KnowledgeGapCaptureInterval,
    KnowledgeGapCoverageFailure,
    KnowledgeGapMark,
)
from apps.institutions import monthly
from apps.institutions.models import (
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
    Institution,
)
from django.db import connection, transaction
from django.utils import timezone

from .analytics_fixtures import institution_history as institution_history
from .knowledge_gap_fixtures import approved_themes as approved_themes_fixture
from .knowledge_gap_fixtures import capture_enabled as capture_enabled_fixture
from .knowledge_gap_fixtures import knowledge_domain as knowledge_domain_fixture
from .test_analytics_v4 import enabled as enabled_fixture
from .test_document_processing_concurrency import _join, _start
from .test_institution_activity_analytics import conversation, message
from .test_institution_analytics import REPORT_NOW
from .test_institution_users_api import institution_env as institution_fixture
from .test_knowledge_gap_retention import seed

institution_env = institution_fixture
enabled = enabled_fixture
knowledge_domain = knowledge_domain_fixture
approved_themes = approved_themes_fixture
capture_enabled = capture_enabled_fixture
pytestmark = pytest.mark.django_db(transaction=True)
MONTH = date(2026, 10, 1)


def test_concurrent_transitions_serialize_and_keep_one_open_interval(
    settings, monkeypatch
):
    assert connection.vendor == "postgresql"
    settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION = "synthetic-concurrent-deployment"
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = True
    clock = [datetime(2026, 10, 1, tzinfo=UTC)]
    monkeypatch.setattr(timezone, "now", lambda: clock[0])
    record_transition(workers_quiesced=True)
    clock[0] = datetime(2026, 11, 1, tzinfo=UTC)
    barrier = Barrier(2, timeout=5)

    def transition():
        barrier.wait()
        try:
            record_transition(workers_quiesced=True, certify_previous=True)
            return "committed"
        except ValueError:
            return "rejected"

    workers = [_start(transition), _start(transition)]
    assert sorted(_join(worker) for worker in workers) == ["committed", "rejected"]
    assert KnowledgeGapCaptureInterval.objects.count() == 2
    assert (
        KnowledgeGapCaptureInterval.objects.filter(ended_at__isnull=True).count() == 1
    )
    assert _join(_start(lambda: month_covered(month=MONTH, now=clock[0])))


def test_n1_g_failure_recovery_and_first_publication_share_parent_lock(
    institution_env, approved_themes, capture_enabled, monkeypatch
):
    a, _ = institution_env
    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)
    for _ in range(20):
        seed(a)
    response = message(conversation(a), "assistant")
    response.refresh_from_db()

    def fail(*args, **kwargs):
        raise RuntimeError("Synthetic fault under parent lock")

    monkeypatch.setattr(knowledge_gaps, "classify", fail)
    barrier = Barrier(2, timeout=5)

    def capture():
        barrier.wait()
        knowledge_gaps.capture(
            conversation=response.conversation,
            question="Synthetic fault",
            response=response,
        )

    def publish():
        barrier.wait()
        return monthly.publish_month(
            institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
        ).pk

    with transaction.atomic():
        Institution.objects.select_for_update().get(pk=a.institution.pk)
        workers = [_start(capture), _start(publish)]
        assert all(worker.ready.wait(timeout=3) for worker in workers)
    _join(workers[0])
    snapshot = AnalyticsMonthlyPublication.objects.get(pk=_join(workers[1]))
    assert snapshot.payload["knowledge"]["state"] == "classified"
    assert KnowledgeGapCoverageFailure.objects.filter(
        institution=a.institution, month=MONTH
    ).exists()
    assert KnowledgeGapMark.objects.count() == 20
    assert AnalyticsPrivacyRelease.objects.count() == 1


def test_operational_transition_waits_until_publication_transaction_commits(
    institution_env, approved_themes, monkeypatch
):
    from time import monotonic

    a, _ = institution_env
    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)
    worker = None
    try:
        with transaction.atomic():
            snapshot = monthly.publish_month(
                institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
            )
            worker = _start(
                lambda: (
                    record_transition(workers_quiesced=True, certify_previous=True).pk
                )
            )
            assert worker.ready.wait(timeout=3)
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                owner = cursor.fetchone()[0]
                until = monotonic() + 4
                blocked = False
                while monotonic() < until:
                    if worker.result.done():
                        worker.result.result()
                    cursor.execute("SELECT pg_blocking_pids(%s)", [worker.pid])
                    if owner in cursor.fetchone()[0]:
                        blocked = True
                        break
                    if worker.done.wait(timeout=0.01):
                        break
                assert blocked, (
                    "Transition did not wait on the publication advisory lock"
                )
    finally:
        if worker is not None:
            _join(worker)
    assert (
        AnalyticsMonthlyPublication.objects.get(pk=snapshot.pk).payload
        == snapshot.payload
    )
    assert AnalyticsPrivacyRelease.objects.count() == 1
