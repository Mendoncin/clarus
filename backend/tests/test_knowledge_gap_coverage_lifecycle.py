"""N1 independent global history, DB constraints and operational chronology."""

from datetime import UTC, date, datetime, timedelta
from io import StringIO

import pytest
from apps.conversations.knowledge_gap_coverage import (
    capture_configured,
    month_covered,
    policy_history,
    record_transition,
)
from apps.conversations.knowledge_gap_retention import mark_deadline
from apps.conversations.models import KnowledgeGapCaptureInterval
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.utils import timezone

from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
pytestmark = pytest.mark.django_db
MONTH = date(2026, 10, 1)
START = datetime(2026, 10, 1, tzinfo=UTC)
END = datetime(2026, 11, 1, tzinfo=UTC)


@pytest.fixture
def operational_clock(settings, monkeypatch):
    state = [START]
    monkeypatch.setattr(timezone, "now", lambda: state[0])
    settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION = "isolated-deployment-1"
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = True
    return lambda at: state.__setitem__(0, at)


def record(**kwargs):
    return record_transition(workers_quiesced=True, **kwargs)


def test_n1_f_zero_traffic_timeline_is_created_only_by_operator(operational_clock):
    assert not KnowledgeGapCaptureInterval.objects.exists()
    assert not capture_configured(event_at=START, now=START)
    assert not KnowledgeGapCaptureInterval.objects.exists()
    row = record()
    assert row.enabled and not row.certified
    assert row.started_at == START
    operational_clock(END)
    record(certify_previous=True)
    assert month_covered(month=MONTH, now=END)


@pytest.mark.parametrize("certified", [False, True])
def test_only_closed_certified_intervals_authorize_a_month(
    operational_clock, certified
):
    record()
    assert not month_covered(month=MONTH, now=END)
    operational_clock(END)
    record(certify_previous=certified)
    assert month_covered(month=MONTH, now=END) is certified


@pytest.mark.parametrize("enabled", [False, True])
def test_n1_c_d_enabled_disabled_and_partial_months(
    operational_clock, settings, enabled
):
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = enabled
    record()
    operational_clock(START + timedelta(days=15))
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = True
    record(certify_previous=True)
    operational_clock(END)
    record(certify_previous=True)
    assert month_covered(month=MONTH, now=END) is enabled


@pytest.mark.parametrize("second_half", ["enabled", "disabled", "uncertified", "open"])
def test_t1_certified_first_half_does_not_authorize_the_whole_month(
    operational_clock, settings, second_half
):
    """A certified prefix must not short-circuit validation of the month suffix."""
    first = record()
    middle = START + timedelta(days=15)
    operational_clock(middle)
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = second_half != "disabled"
    second = record(certify_previous=True)
    first.refresh_from_db()
    assert first.enabled and first.certified
    assert first.started_at == START and first.ended_at == middle

    operational_clock(END)
    if second_half != "open":
        settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = True
        record(certify_previous=second_half != "uncertified")
    second.refresh_from_db()
    assert second.started_at == middle
    assert second.ended_at == (None if second_half == "open" else END)

    # Keep the current runtime and retention history valid in every case. The
    # disabled/open suffix must fail on coverage, not on an unrelated guard.
    assert capture_configured(event_at=END, now=END)
    assert policy_history(month=MONTH, now=END) == (30, 45)
    assert month_covered(month=MONTH, now=END) is (second_half == "enabled")


def test_half_open_adjacent_intervals_compose_and_boundary_belongs_to_next(
    operational_clock,
):
    record()
    middle = START + timedelta(days=15)
    operational_clock(middle)
    record(certify_previous=True)
    operational_clock(END)
    record(certify_previous=True)
    assert month_covered(month=MONTH, now=END)
    rows = list(KnowledgeGapCaptureInterval.objects.order_by("started_at"))
    assert rows[0].ended_at == rows[1].started_at == middle
    assert capture_configured(event_at=END, now=END)


@pytest.mark.parametrize("kind", ["gap", "taxonomy", "uncertified"])
def test_unknown_or_incompatible_history_is_unavailable(operational_clock, kind):
    common = dict(
        taxonomy_version=2,
        revision="isolated-deployment-1",
        enabled=True,
        published_retention_days=30,
        unpublished_retention_days=45,
    )
    if kind == "taxonomy":
        common["taxonomy_version"] = 1
    KnowledgeGapCaptureInterval.objects.create(
        **common,
        started_at=START,
        ended_at=START + timedelta(days=10),
        certified=kind != "uncertified",
    )
    KnowledgeGapCaptureInterval.objects.create(
        **common,
        started_at=START + timedelta(days=11 if kind == "gap" else 10),
        ended_at=END,
        certified=True,
    )
    common["taxonomy_version"] = 2
    KnowledgeGapCaptureInterval.objects.create(**common, started_at=END)
    operational_clock(END)
    assert not month_covered(month=MONTH, now=END)


@pytest.mark.parametrize("change", ["revision", "flag", "retention"])
def test_runtime_mismatch_is_unavailable_without_modifying_history(
    operational_clock, settings, change
):
    record()
    operational_clock(END)
    record(certify_previous=True)
    before = list(KnowledgeGapCaptureInterval.objects.values())
    if change == "revision":
        settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION = "unrecorded-build"
    elif change == "flag":
        settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = False
    else:
        settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = 10
    assert not month_covered(month=MONTH, now=END)
    assert not capture_configured(event_at=END, now=END)
    assert list(KnowledgeGapCaptureInterval.objects.values()) == before


@pytest.mark.parametrize(
    "kind", ["duplicate_open", "overlap", "zero", "negative", "certified_open"]
)
def test_database_constraints_reject_invalid_intervals(operational_clock, kind):
    row = record()
    kwargs = dict(
        taxonomy_version=2,
        revision=row.revision,
        enabled=True,
        published_retention_days=30,
        unpublished_retention_days=45,
        started_at=START + timedelta(days=1),
        ended_at=None,
    )
    if kind == "overlap":
        kwargs["ended_at"] = START + timedelta(days=2)
    elif kind in {"zero", "negative"}:
        kwargs["ended_at"] = kwargs["started_at"] - timedelta(
            seconds=int(kind == "negative")
        )
    elif kind == "certified_open":
        kwargs["certified"] = True
    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeGapCaptureInterval.objects.create(**kwargs)
    assert KnowledgeGapCaptureInterval.objects.count() == 1


@pytest.mark.parametrize("operation", ["revision", "start", "end", "delete", "certify"])
def test_closed_history_is_immutable_even_through_queryset(
    operational_clock, operation
):
    row = record()
    operational_clock(END)
    record(certify_previous=True)
    query = KnowledgeGapCaptureInterval.objects.filter(pk=row.pk)
    with pytest.raises(IntegrityError), transaction.atomic():
        if operation == "delete":
            query.delete()
        elif operation == "revision":
            query.update(revision="forged")
        elif operation == "start":
            query.update(started_at=START - timedelta(days=1))
        elif operation == "end":
            query.update(ended_at=END + timedelta(days=1))
        else:
            query.update(certified=False)


def test_no_backdating_or_unattested_transition(operational_clock):
    with pytest.raises(ValueError, match="Drain"):
        record_transition()
    assert not KnowledgeGapCaptureInterval.objects.exists()
    record()
    operational_clock(START - timedelta(seconds=1))
    with pytest.raises(ValueError, match="backdate"):
        record()
    with pytest.raises(TypeError):
        record_transition(workers_quiesced=True, started_at=START)
    assert KnowledgeGapCaptureInterval.objects.count() == 1


def test_internal_command_checks_and_does_not_enable_or_publish(operational_clock):
    out = StringIO()
    call_command("knowledge_gap_capture", check=True, stdout=out)
    assert "configuration_matches=false" in out.getvalue()
    assert not KnowledgeGapCaptureInterval.objects.exists()
    with pytest.raises(CommandError):
        call_command("knowledge_gap_capture", stdout=StringIO())
    call_command(
        "knowledge_gap_capture", attest_workers_quiesced=True, stdout=StringIO()
    )
    assert KnowledgeGapCaptureInterval.objects.count() == 1
    from apps.institutions.models import AnalyticsMonthlyPublication

    assert not AnalyticsMonthlyPublication.objects.exists()


def test_retention_revision_does_not_depend_on_first_private_observer(
    operational_clock, institution_env, settings
):
    a, b = institution_env
    settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = 10
    record()
    early = mark_deadline(institution_id=a.institution.pk, month=MONTH)
    operational_clock(START + timedelta(days=15))
    settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = 45
    record(certify_previous=True)
    late = mark_deadline(institution_id=b.institution.pk, month=MONTH)
    assert early == late == END + timedelta(days=10)
    assert mark_deadline(institution_id=a.institution.pk, month=MONTH) == early
    assert policy_history(month=MONTH, now=timezone.now()) == (30, 10)


@pytest.mark.parametrize(
    "start,end",
    [
        (datetime(2024, 2, 1, tzinfo=UTC), datetime(2024, 3, 1, tzinfo=UTC)),
        (datetime(2026, 12, 1, tzinfo=UTC), datetime(2027, 1, 1, tzinfo=UTC)),
    ],
)
def test_utc_leap_and_year_boundaries(operational_clock, start, end):
    operational_clock(start)
    with timezone.override("America/Bahia"):
        first = record()
        operational_clock(end)
        second = record(certify_previous=True)
        assert first.started_at == start and second.started_at == end
        assert month_covered(month=start.date(), now=end)


def test_cleanup_clock_advances_without_marks_and_rejects_clock_reversal(
    operational_clock,
):
    from apps.institutions.monthly import cleanup_marks

    record()
    observed = START + timedelta(days=5)
    assert cleanup_marks(now=observed) == 0
    row = KnowledgeGapCaptureInterval.objects.get()
    assert row.retention_checked_at == observed
    operational_clock(START + timedelta(days=1))
    with pytest.raises(ValueError, match="backdate"):
        record()
    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeGapCaptureInterval.objects.filter(pk=row.pk).update(
            retention_checked_at=START
        )


def test_unknown_deployment_after_month_does_not_restore_unpublished_source_eligibility(
    operational_clock,
):
    record()
    operational_clock(END)
    record(certify_previous=True)
    assert month_covered(month=MONTH, now=END)
    operational_clock(END + timedelta(days=2))
    record(
        certify_previous=False
    )  # Deployment provenance is unknown, not a turn error.
    assert not month_covered(month=MONTH, now=timezone.now())


def test_cleanup_rejects_unrecorded_retention_revision_without_changing_history(
    operational_clock, settings, institution_env
):
    from apps.institutions.monthly import cleanup_marks

    from .test_knowledge_gap_retention import seed

    a, _ = institution_env
    record()
    seed(a)
    before = list(KnowledgeGapCaptureInterval.objects.values())
    settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = 10
    with pytest.raises(ValueError, match="recorded operational"):
        cleanup_marks(now=START + timedelta(days=50))
    assert list(KnowledgeGapCaptureInterval.objects.values()) == before
    from apps.conversations.models import KnowledgeGapMark

    assert KnowledgeGapMark.objects.count() == 1


@pytest.mark.parametrize("suffix", ["unknown", "incompatible_taxonomy"])
def test_t1_certified_prefix_cannot_cover_unknown_or_incompatible_suffix(
    operational_clock, suffix
):
    middle = START + timedelta(days=15)
    from apps.conversations.knowledge_gap_configuration import capture_digest

    common = dict(
        configuration_digest=capture_digest(),
        taxonomy_version=2,
        revision="isolated-deployment-1",
        enabled=True,
        published_retention_days=30,
        unpublished_retention_days=45,
    )
    KnowledgeGapCaptureInterval.objects.create(
        **common, started_at=START, ended_at=middle, certified=True
    )
    if suffix == "incompatible_taxonomy":
        KnowledgeGapCaptureInterval.objects.create(
            **{**common, "taxonomy_version": 1},
            started_at=middle,
            ended_at=END,
            certified=True,
        )
    KnowledgeGapCaptureInterval.objects.create(**common, started_at=END)
    operational_clock(END)
    assert capture_configured(event_at=END, now=END)
    assert not month_covered(month=MONTH, now=END)
