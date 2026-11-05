"""Real PostgreSQL races for D8; no simulated locks or deletion of source data."""

from threading import Barrier
from time import monotonic

import pytest
from apps.conversations import knowledge_gaps
from apps.conversations.models import KnowledgeGapCoverageFailure, KnowledgeGapMark
from apps.institutions import monthly
from apps.institutions.models import Institution
from django.db import connection, transaction
from django.utils import timezone

from .analytics_fixtures import institution_history as institution_history
from .knowledge_gap_fixtures import approved_themes as approved_themes_fixture
from .knowledge_gap_fixtures import capture_enabled as capture_enabled_fixture
from .knowledge_gap_fixtures import knowledge_domain as knowledge_domain_fixture
from .test_analytics_v4 import enabled as enabled_fixture
from .test_document_processing_concurrency import _join, _start
from .test_institution_activity_analytics import conversation, message
from .test_institution_users_api import institution_env as institution_fixture
from .test_knowledge_gap_retention import DEADLINE, MONTH, QUESTION, seed

institution_env = institution_fixture
capture_enabled = capture_enabled_fixture
knowledge_domain = knowledge_domain_fixture
approved_themes = approved_themes_fixture
enabled = enabled_fixture
pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: DEADLINE)


def assert_parent_select_is_blocked(worker):
    assert worker.ready.wait(timeout=3)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        owner = cursor.fetchone()[0]
        until = monotonic() + 4
        while monotonic() < until:
            if worker.result.done():
                worker.result.result()
            cursor.execute("SELECT pg_blocking_pids(%s)", [worker.pid])
            if owner in cursor.fetchone()[0]:
                cursor.execute("SELECT pg_stat_clear_snapshot()")
                cursor.execute(
                    "SELECT query FROM pg_stat_activity WHERE pid=%s", [worker.pid]
                )
                sql = cursor.fetchone()[0].upper()
                assert sql.startswith("SELECT") and "FOR UPDATE" in sql
                assert '"INSTITUTIONS_INSTITUTION"' in sql
                return
            if worker.done.wait(timeout=0.01):
                break
    pytest.fail("Expected capture/cleanup to wait on the shared Institution row lock")


def test_two_cleaners_delete_each_mark_once(institution_env):
    a, _ = institution_env
    for _ in range(20):
        seed(a)
    barrier = Barrier(2, timeout=5)

    def clean():
        barrier.wait()
        return monthly.cleanup_marks(now=DEADLINE)

    workers = [_start(clean), _start(clean)]
    results = [_join(w) for w in workers]
    assert sorted(results) == [0, 20]
    assert not KnowledgeGapMark.objects.exists()
    assert (
        KnowledgeGapCoverageFailure.objects.filter(
            institution=a.institution, month=MONTH, taxonomy_version=2
        ).count()
        == 1
    )


@pytest.mark.parametrize("operation", ["capture", "cleanup"])
def test_capture_and_cleanup_use_the_shared_parent_lock(
    institution_env, capture_enabled, knowledge_domain, operation
):
    a, _ = institution_env
    seed(a)
    response = message(conversation(a), "assistant", when=DEADLINE)
    response.refresh_from_db()
    worker = None
    try:
        with transaction.atomic():
            Institution.objects.select_for_update().get(pk=a.institution.pk)
            if operation == "cleanup":
                worker = _start(lambda: monthly.cleanup_marks(now=DEADLINE))
            else:
                worker = _start(
                    lambda: knowledge_gaps.capture(
                        conversation=response.conversation,
                        question=QUESTION,
                        response=response,
                    )
                )
            assert_parent_select_is_blocked(worker)
    finally:
        if worker is not None:
            result = _join(worker)
    if operation == "cleanup":
        assert result == 1
    else:
        assert (
            KnowledgeGapMark.objects.filter(
                month=DEADLINE.date().replace(day=1)
            ).count()
            == 1
        )
        assert monthly.cleanup_marks(now=DEADLINE) == 1
        assert KnowledgeGapMark.objects.count() == 1


def test_expired_capture_cannot_recreate_records_during_cleanup(
    institution_env, capture_enabled, knowledge_domain
):
    a, _ = institution_env
    seed(a)
    response = message(conversation(a), "assistant")
    response.refresh_from_db()
    barrier = Barrier(2, timeout=5)

    def clean():
        barrier.wait()
        return monthly.cleanup_marks(now=DEADLINE)

    def late_capture():
        barrier.wait()
        knowledge_gaps.capture(
            conversation=response.conversation, question=QUESTION, response=response
        )

    workers = [_start(clean), _start(late_capture)]
    results = [_join(w) for w in workers]
    assert results[0] == 1
    assert not KnowledgeGapMark.objects.exists()
    assert KnowledgeGapCoverageFailure.objects.filter(
        institution=a.institution, month=MONTH
    ).exists()


def test_first_publication_and_cleanup_never_publish_expired_coverage(
    institution_env, approved_themes
):
    a, _ = institution_env
    for _ in range(20):
        seed(a)
    barrier = Barrier(2, timeout=5)

    def clean():
        barrier.wait()
        return monthly.cleanup_marks(now=DEADLINE)

    def publish():
        barrier.wait()
        return monthly.publish_month(
            institution_id=a.institution.pk, month=MONTH, now=DEADLINE
        ).pk

    workers = [_start(clean), _start(publish)]
    results = [_join(w) for w in workers]
    assert results[0] == 20
    from apps.institutions.models import AnalyticsMonthlyPublication

    snapshot = AnalyticsMonthlyPublication.objects.get(pk=results[1])
    assert snapshot.payload["knowledge"]["state"] == "not_classified"
    assert not KnowledgeGapMark.objects.exists()


def test_persisted_short_limit_survives_increase_during_publish_cleanup_race(
    institution_env, approved_themes, settings, monkeypatch
):
    from datetime import UTC, datetime

    from apps.conversations.knowledge_gap_retention import mark_deadline
    from apps.conversations.models import KnowledgeGapRetentionScope
    from apps.institutions.models import AnalyticsMonthlyPublication

    assert connection.vendor == "postgresql"
    a, _ = institution_env
    for _ in range(20):
        seed(a)
    settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = 10
    from apps.conversations.knowledge_gap_coverage import record_transition

    monkeypatch.setattr(
        timezone,
        "now",
        lambda: datetime(2026, 11, 10, tzinfo=UTC),
    )
    record_transition(workers_quiesced=True, certify_previous=True)
    cutoff = datetime(2026, 11, 11, tzinfo=UTC)
    assert mark_deadline(institution_id=a.institution.pk, month=MONTH) == cutoff
    settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = 45
    monkeypatch.setattr(timezone, "now", lambda: cutoff)
    record_transition(workers_quiesced=True, certify_previous=True)
    barrier = Barrier(3, timeout=5)

    def clean():
        barrier.wait()
        return monthly.cleanup_marks(now=cutoff)

    def publish():
        barrier.wait()
        return monthly.publish_month(
            institution_id=a.institution.pk, month=MONTH, now=cutoff
        ).pk

    workers = [_start(clean), _start(publish), _start(publish)]
    results = [_join(worker) for worker in workers]
    assert results[0] == 20
    assert results[1] == results[2]
    assert (
        AnalyticsMonthlyPublication.objects.get(pk=results[1]).payload["knowledge"][
            "state"
        ]
        == "not_classified"
    )
    assert KnowledgeGapRetentionScope.objects.get().deadline == cutoff
    assert not KnowledgeGapMark.objects.exists()


def test_fresh_connection_and_late_capture_cannot_restore_short_expired_scope(
    institution_env, capture_enabled, knowledge_domain, settings, monkeypatch
):
    from datetime import UTC, datetime

    from apps.conversations.knowledge_gap_retention import mark_deadline

    a, _ = institution_env
    seed(a)
    response = message(conversation(a), "assistant")
    response.refresh_from_db()
    settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = 10
    from apps.conversations.knowledge_gap_coverage import record_transition

    monkeypatch.setattr(
        timezone,
        "now",
        lambda: datetime(2026, 11, 10, tzinfo=UTC),
    )
    record_transition(workers_quiesced=True, certify_previous=True)
    cutoff = datetime(2026, 11, 11, tzinfo=UTC)
    mark_deadline(institution_id=a.institution.pk, month=MONTH)
    settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = 45
    monkeypatch.setattr(timezone, "now", lambda: cutoff)
    record_transition(workers_quiesced=True, certify_previous=True)
    monkeypatch.setattr(
        knowledge_gaps,
        "classify",
        lambda *a, **k: pytest.fail("Expired classification"),
    )
    worker = _start(
        lambda: knowledge_gaps.capture(
            conversation=response.conversation, question=QUESTION, response=response
        )
    )
    _join(worker)
    assert KnowledgeGapMark.objects.count() == 1
    assert KnowledgeGapCoverageFailure.objects.filter(
        institution=a.institution, month=MONTH
    ).exists()
    assert (
        _join(
            _start(lambda: mark_deadline(institution_id=a.institution.pk, month=MONTH))
        )
        == cutoff
    )
