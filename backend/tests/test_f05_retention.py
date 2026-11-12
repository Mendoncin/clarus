"""D-04 / H01: real monthly publishers, capture and cleanup; synthetic data only."""

import json
from datetime import UTC, date, datetime, timedelta

import pytest
from apps.conversations import knowledge_gap_domains as domains
from apps.conversations.knowledge_gap_coverage import record_transition
from apps.conversations.knowledge_gaps import capture
from apps.conversations.models import (
    KnowledgeGapCaptureEpoch,
    KnowledgeGapMark,
    KnowledgeGapRetentionScope,
)
from apps.institutions import cohort_reporting as reporting
from apps.institutions import disclosure, privacy
from apps.institutions.models import AnalyticsCohortRelease
from apps.institutions.monthly import cleanup_marks
from django.utils import timezone

from .f05_fixtures import simulated_approved_policy
from .test_cohort_inputs import conversation, message
from .test_cohort_publication import enabled as enabled_fixture
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
enabled = enabled_fixture
pytestmark = pytest.mark.django_db(transaction=True)
SUBJECT = "a entrega de documentos administrativos"
QUESTION = "Qual é o prazo para " + SUBJECT + "?"


@pytest.fixture
def pilot(institution_env, enabled, settings, monkeypatch):
    tenant = institution_env[0]
    clock = [datetime(2026, 9, 1, tzinfo=UTC)]
    monkeypatch.setattr(timezone, "now", lambda: clock[0])
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = True
    settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION = "f05-synthetic-only"
    settings.CLARUS_ANALYTICS_THEMES_ENABLED = True
    monkeypatch.setattr(reporting, "THEMATIC_COHORT_COVERAGE_APPROVED", True)
    for name in (
        "THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED",
        "THEMES_PRODUCT_PRIVACY_APPROVED",
        "THEMES_RELEASE_APPROVED",
    ):
        monkeypatch.setattr(disclosure, name, True)
    policy = domains.DomainPolicy(
        institution_id=tenant.institution.pk,
        assistant_id=tenant.assistant.pk,
        subjects=(SUBJECT,),
        categories=tuple(domains.CATEGORIES),
        effective_from=clock[0],
        independently_validated=True,
        publication_approved=True,
        approved_from=clock[0],
    )
    monkeypatch.setattr(
        domains, "DOMAIN_POLICIES", (simulated_approved_policy(policy, monkeypatch),)
    )
    KnowledgeGapCaptureEpoch.objects.update_or_create(
        taxonomy_version=2,
        defaults={
            "started_at": clock[0],
            "retention_owned_from": clock[0],
            "retention_integrity_from": clock[0],
        },
    )
    record_transition(workers_quiesced=True)
    from .f05_fixtures import prepare_test_cohorts

    prepare_test_cohorts([tenant.institution.pk], now=clock[0])
    monkeypatch.setattr(privacy, "discrete_laplace", lambda q: 0)
    return tenant, clock


def add_mark(tenant, clock, first, event):
    clock[0] = first
    conv = conversation(tenant)
    message(conv, first)
    clock[0] = event
    response = message(conv, event, role="assistant", fallback=True)
    capture(conversation=conv, question=QUESTION, response=response)
    return KnowledgeGapMark.objects.get(conversation=conv)


def mark_scope(mark):
    if getattr(mark, "retention_scope_id", None):
        return KnowledgeGapRetentionScope.objects.get(pk=mark.retention_scope_id)
    return KnowledgeGapRetentionScope.objects.get(
        institution_id=mark.institution_id, month=mark.month
    )


def test_three_consecutive_consuming_cohorts(pilot, record_property):
    tenant, clock = pilot
    trace = []
    october = add_mark(
        tenant,
        clock,
        datetime(2026, 10, 31, 23, 59, tzinfo=UTC),
        datetime(2026, 11, 1, tzinfo=UTC),
    )
    november = add_mark(
        tenant,
        clock,
        datetime(2026, 11, 1, tzinfo=UTC),
        datetime(2026, 11, 2, tzinfo=UTC),
    )
    initial_november_deadline = mark_scope(november).deadline
    months = (date(2026, 10, 1), date(2026, 11, 1), date(2026, 12, 1))
    for index, (month, publish_at) in enumerate(
        zip(
            months,
            (
                datetime(2026, 11, 9, tzinfo=UTC),
                datetime(2026, 12, 9, tzinfo=UTC),
                datetime(2027, 1, 9, tzinfo=UTC),
            ),
            strict=True,
        )
    ):
        if index == 1:
            add_mark(
                tenant,
                clock,
                datetime(2026, 11, 30, 23, 59, tzinfo=UTC),
                datetime(2026, 12, 1, tzinfo=UTC),
            )
            december = add_mark(
                tenant,
                clock,
                datetime(2026, 12, 1, tzinfo=UTC),
                datetime(2026, 12, 2, tzinfo=UTC),
            )
        clock[0] = publish_at - timedelta(days=1)
        record_transition(workers_quiesced=True, certify_previous=True)
        assert (
            reporting.publish_family(
                institution_id=tenant.institution.pk,
                month=month,
                family="T",
                now=publish_at - timedelta(microseconds=1),
            )
            is None
        )
        clock[0] = publish_at
        cleanup_marks(now=publish_at)
        required = [october] if index == 0 else [november] if index == 1 else [december]
        trace.append(
            dict(
                cohort=str(month),
                publication_time=publish_at.isoformat(),
                marks=[
                    dict(
                        event_month=str(m.month),
                        consuming_cohort=str(m.cohort_month),
                        scope=mark_scope(m).pk,
                        deadline=mark_scope(m).deadline.isoformat(),
                        exists=KnowledgeGapMark.objects.filter(pk=m.pk).exists(),
                    )
                    for m in required
                ],
                original_november_deadline=initial_november_deadline.isoformat(),
                cleanup_time=publish_at.isoformat(),
            )
        )
        record_property("three_cohort_trace", json.dumps(trace))
        assert all(
            KnowledgeGapMark.objects.filter(pk=m.pk).exists() for m in required
        ), json.dumps(trace)
        snapshot = reporting.publish_family(
            institution_id=tenant.institution.pk,
            month=month,
            family="T",
            now=publish_at,
        )
        assert snapshot is not None, json.dumps(trace)
        assert snapshot.release.protected_cells == [
            0,
            0,
            60 if index != 1 else 120,
            0,
            0,
        ]
        trace[-1]["published"] = True
        trace[-1]["post_publication_deadlines"] = [
            mark_scope(m).deadline.isoformat() for m in required
        ]
        if index == 0:
            trace[-1]["other_cohort_deadline_after_publication"] = mark_scope(
                november
            ).deadline.isoformat()

    record_property("three_cohort_trace", json.dumps(trace))
    assert AnalyticsCohortRelease.objects.filter(family="T").count() == 3


@pytest.mark.parametrize(
    "month", [date(2027, 2, 1), date(2028, 2, 1), date(2027, 4, 1), date(2027, 1, 1)]
)
def test_calendar_boundaries_and_owned_cleanup(pilot, month):
    from apps.conversations.knowledge_gap_coverage import month_bounds
    from apps.institutions.monthly import next_month

    tenant, clock = pilot
    _, closed = month_bounds(month)
    following = next_month(month)
    earlier = add_mark(
        tenant, clock, closed - timedelta(minutes=1), closed + timedelta(hours=1)
    )
    later = add_mark(
        tenant, clock, closed + timedelta(days=1), closed + timedelta(days=2)
    )
    base = month_bounds(following)[1] + timedelta(days=45)
    assert mark_scope(earlier).deadline == mark_scope(later).deadline == base
    publish_at = closed + timedelta(days=8)
    clock[0] = publish_at - timedelta(days=1)
    record_transition(workers_quiesced=True, certify_previous=True)
    clock[0] = publish_at
    snapshot = reporting.publish_family(
        institution_id=tenant.institution.pk, month=month, family="T", now=publish_at
    )
    assert snapshot
    assert mark_scope(earlier).deadline == min(base, publish_at + timedelta(days=30))
    assert mark_scope(later).deadline == base
    next_publication = month_bounds(following)[1] + timedelta(days=8)
    clock[0] = next_publication - timedelta(days=1)
    record_transition(workers_quiesced=True, certify_previous=True)
    clock[0] = next_publication
    cleanup_marks(now=clock[0])
    assert KnowledgeGapMark.objects.filter(pk=later.pk).exists()
    assert reporting.publish_family(
        institution_id=tenant.institution.pk, month=following, family="T", now=clock[0]
    )
    assert mark_scope(later).deadline == min(base, clock[0] + timedelta(days=30))
    clock[0] = base
    cleanup_marks(now=clock[0])
    assert not KnowledgeGapMark.objects.exists()
    assert reporting.publish_family(
        institution_id=tenant.institution.pk, month=following, family="T", now=clock[0]
    ).pk
    assert AnalyticsCohortRelease.objects.filter(family="T").count() == 2


def test_owned_scope_isolates_unrelated_null_limit_and_immutable_attribution(pilot):
    from apps.conversations.knowledge_gap_retention import mark_deadline
    from django.db import IntegrityError, transaction

    tenant, clock = pilot
    event = date(2026, 11, 1)
    historical = KnowledgeGapRetentionScope.objects.create(
        institution=tenant.institution,
        month=event,
        deadline=datetime(2026, 11, 10, tzinfo=UTC),
    )
    mark = add_mark(
        tenant,
        clock,
        datetime(2026, 11, 1, tzinfo=UTC),
        datetime(2026, 11, 2, tzinfo=UTC),
    )
    own_deadline = mark_scope(mark).deadline
    assert own_deadline > historical.deadline
    for field, value in (
        ("cohort_month", date(2026, 10, 1)),
        ("retention_scope_id", None),
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            KnowledgeGapMark.objects.filter(pk=mark.pk).update(**{field: value})
    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeGapRetentionScope.objects.filter(pk=mark.retention_scope_id).update(
            deadline=own_deadline + timedelta(days=1)
        )
    clock[0] = own_deadline
    assert cleanup_marks(now=clock[0]) == 1
    assert (
        mark_deadline(
            institution_id=tenant.institution.pk,
            month=event,
            cohort_month=event,
            now=clock[0],
        )
        == own_deadline
    )
    capture(
        conversation=mark.conversation,
        question=QUESTION,
        response=mark.conversation.messages.get(role="assistant"),
    )
    assert not KnowledgeGapMark.objects.exists()


def test_owned_publication_cleanup_capture_race_and_retry(pilot):
    from threading import Barrier

    from .test_document_processing_concurrency import _join, _start

    tenant, clock = pilot
    old = add_mark(
        tenant,
        clock,
        datetime(2026, 10, 31, tzinfo=UTC),
        datetime(2026, 11, 1, tzinfo=UTC),
    )
    new = add_mark(
        tenant,
        clock,
        datetime(2026, 11, 1, tzinfo=UTC),
        datetime(2026, 11, 2, tzinfo=UTC),
    )
    clock[0] = datetime(2026, 11, 8, tzinfo=UTC)
    record_transition(workers_quiesced=True, certify_previous=True)
    clock[0] = datetime(2026, 11, 9, tzinfo=UTC)
    assert reporting.publish_family(
        institution_id=tenant.institution.pk,
        month=date(2026, 10, 1),
        family="T",
        now=clock[0],
    )
    clock[0] = datetime(2026, 12, 8, tzinfo=UTC)
    record_transition(workers_quiesced=True, certify_previous=True)
    clock[0] = datetime(2026, 12, 9, tzinfo=UTC)
    barrier = Barrier(3, timeout=10)
    response = old.conversation.messages.get(role="assistant")

    def clean():
        barrier.wait()
        return cleanup_marks(now=clock[0])

    def publish():
        barrier.wait()
        return reporting.publish_family(
            institution_id=tenant.institution.pk,
            month=date(2026, 11, 1),
            family="T",
            now=clock[0],
        ).pk

    def late_capture():
        barrier.wait()
        return capture(
            conversation=old.conversation, question=QUESTION, response=response
        )

    workers = [_start(clean), _start(publish), _start(late_capture)]
    results = [_join(w) for w in workers]
    assert results[0] == 1 and results[1]
    assert not KnowledgeGapMark.objects.filter(pk=old.pk).exists()
    assert KnowledgeGapMark.objects.filter(pk=new.pk).exists()
    snapshot = reporting.publish_family(
        institution_id=tenant.institution.pk,
        month=date(2026, 11, 1),
        family="T",
        now=clock[0],
    )
    assert snapshot.pk == results[1] and snapshot.release.protected_cells == [
        0,
        0,
        60,
        0,
        0,
    ]
    snapshot.delete()
    assert (
        reporting.publish_family(
            institution_id=tenant.institution.pk,
            month=date(2026, 11, 1),
            family="T",
            now=clock[0],
        )
        is None
    )
    assert AnalyticsCohortRelease.objects.count() == 2


@pytest.mark.parametrize(
    "delay_days,expected",
    [(44, "not_published"), (45, "withheld_by_policy"), (46, "withheld_by_policy")],
)
def test_delayed_publication_expiry_states_are_public_and_read_only(
    pilot, monkeypatch, delay_days, expected
):
    from unittest.mock import Mock

    from apps.conversations.models import KnowledgeGapCaptureInterval
    from apps.institutions.models import AnalyticsCohortSnapshot
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    tenant, clock = pilot
    mark = add_mark(
        tenant,
        clock,
        datetime(2026, 10, 1, tzinfo=UTC),
        datetime(2026, 10, 2, tzinfo=UTC),
    )
    cleanup_at = datetime(2026, 11, 1, tzinfo=UTC) + timedelta(days=delay_days)
    clock[0] = cleanup_at - timedelta(days=1)
    record_transition(workers_quiesced=True, certify_previous=True)
    clock[0] = cleanup_at
    models = (
        KnowledgeGapMark,
        KnowledgeGapRetentionScope,
        KnowledgeGapCaptureInterval,
        AnalyticsCohortRelease,
        AnalyticsCohortSnapshot,
    )
    before = [list(m.objects.order_by("pk").values()) for m in models]
    with CaptureQueriesContext(connection) as queries:
        assert (
            reporting.thematic_period_state(
                institution_id=tenant.institution.pk,
                month=date(2026, 10, 1),
                now=clock[0],
            )
            == expected
        )
    assert [list(m.objects.order_by("pk").values()) for m in models] == before
    assert not any(
        q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        for q in queries
    )
    assert not any(
        "conversations_knowledgegapmark" in q["sql"]
        or "knowledgegapcoveragefailure" in q["sql"]
        for q in queries
    )
    assert (
        reporting.missing_state(
            institution_id=tenant.institution.pk, month=date(2026, 10, 1), family="T"
        )
        == expected
    )
    snapshot = reporting.publish_family(
        institution_id=tenant.institution.pk,
        month=date(2026, 10, 1),
        family="T",
        now=clock[0],
    )
    if delay_days < 45:
        assert snapshot
        assert mark_scope(mark).deadline == datetime(2026, 12, 16, tzinfo=UTC)
        clock[0] = datetime(2026, 12, 16, tzinfo=UTC)
        cleanup_marks(now=clock[0])
        assert not KnowledgeGapMark.objects.exists()
        # Protected compatible releases remain readable after raw marks expire.
        assert reporting.read_family(
            institution_id=tenant.institution.pk, month=date(2026, 10, 1), family="T"
        )
    else:
        assert snapshot is None
        assert not AnalyticsCohortRelease.objects.exists()
        cleanup_marks(now=clock[0])
        assert not KnowledgeGapMark.objects.exists()
        classifier = Mock(side_effect=AssertionError("expired marks classified"))
        monkeypatch.setattr("apps.conversations.knowledge_gaps.classify", classifier)
        capture(
            conversation=mark.conversation,
            question=QUESTION,
            response=mark.conversation.messages.get(role="assistant"),
        )
        classifier.assert_not_called()
        assert not KnowledgeGapMark.objects.exists()


def test_before_consolidation_is_distinct_from_expiry(pilot):
    tenant, clock = pilot
    clock[0] = datetime(2026, 10, 15, tzinfo=UTC)
    assert (
        reporting.thematic_period_state(
            institution_id=tenant.institution.pk, month=date(2026, 10, 1), now=clock[0]
        )
        == "not_consolidated"
    )


def test_missing_coverage_and_private_failure_diagnostics(pilot):
    from apps.conversations.models import KnowledgeGapCoverageFailure

    tenant, clock = pilot
    clock[0] = datetime(2026, 11, 9, tzinfo=UTC)
    # Open, uncertified capture history cannot establish completed coverage.
    assert (
        reporting.thematic_period_state(
            institution_id=tenant.institution.pk, month=date(2026, 10, 1), now=clock[0]
        )
        == "withheld_by_policy"
    )
    KnowledgeGapCoverageFailure.objects.create(
        institution=tenant.institution, month=date(2026, 10, 1), taxonomy_version=2
    )
    assert (
        reporting.thematic_period_state(
            institution_id=tenant.institution.pk, month=date(2026, 10, 1), now=clock[0]
        )
        == "withheld_by_policy"
    )


def test_historical_zero_day_policy_cannot_leave_t_pending_or_draw_noise(
    pilot, settings, monkeypatch
):
    from unittest.mock import Mock

    tenant, clock = pilot
    add_mark(
        tenant,
        clock,
        datetime(2026, 10, 1, tzinfo=UTC),
        datetime(2026, 10, 2, tzinfo=UTC),
    )
    clock[0] = datetime(2026, 10, 3, tzinfo=UTC)
    settings.CLARUS_KNOWLEDGE_RETENTION_DAYS = 0
    record_transition(workers_quiesced=True, certify_previous=True)
    clock[0] = datetime(2026, 10, 4, tzinfo=UTC)
    settings.CLARUS_KNOWLEDGE_RETENTION_DAYS = 30
    record_transition(workers_quiesced=True, certify_previous=True)
    clock[0] = datetime(2026, 11, 8, tzinfo=UTC)
    record_transition(workers_quiesced=True, certify_previous=True)
    clock[0] = datetime(2026, 11, 9, tzinfo=UTC)
    assert (
        reporting.thematic_period_state(
            institution_id=tenant.institution.pk, month=date(2026, 10, 1), now=clock[0]
        )
        == "withheld_by_policy"
    )
    sampler = Mock(side_effect=AssertionError("impossible retention sampled"))
    monkeypatch.setattr(privacy, "discrete_laplace", sampler)
    assert (
        reporting.publish_family(
            institution_id=tenant.institution.pk,
            month=date(2026, 10, 1),
            family="T",
            now=clock[0],
        )
        is None
    )
    sampler.assert_not_called()
    assert not AnalyticsCohortRelease.objects.exists()
