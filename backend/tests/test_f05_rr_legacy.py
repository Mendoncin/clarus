"""RR-2 approved retirement. Synthetic scenarios, no historical fleet claims."""

import copy
from datetime import UTC, date, datetime, timedelta, timezone
from unittest.mock import Mock

import pytest
from apps.conversations import knowledge_gap_domains as domains
from apps.conversations.knowledge_gap_coverage import record_transition
from apps.conversations.knowledge_gaps import capture
from apps.conversations.models import (
    KnowledgeGapCaptureEpoch,
    KnowledgeGapCaptureInterval,
    KnowledgeGapMark,
    KnowledgeGapRetentionScope,
)
from apps.institutions import legacy_thematic_policy as retirement
from apps.institutions import monthly, privacy
from apps.institutions.analytics_contributions import bounded_inputs
from apps.institutions.models import (
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
    Institution,
)
from django.db import connection
from django.test.utils import CaptureQueriesContext

from .privacy_fixtures import test_profile as synthetic_profile
from .test_cohort_inputs import conversation, message
from .test_f05_retention import QUESTION
from .test_f05_retention import enabled as enabled
from .test_f05_retention import institution_env as institution_env
from .test_f05_retention import pilot as pilot

pytestmark = pytest.mark.django_db(transaction=True)
MONTH = date(2026, 10, 1)
NOW = datetime(2026, 11, 9, tzinfo=UTC)
MODELS = (
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
    KnowledgeGapCaptureEpoch,
    KnowledgeGapCaptureInterval,
    KnowledgeGapRetentionScope,
)


def records():
    return [list(m.objects.order_by("pk").values()) for m in MODELS]


@pytest.fixture
def v4(pilot, settings):
    tenant, clock = pilot
    settings.CLARUS_ANALYTICS_PRIVACY_PROFILE = synthetic_profile()
    settings.CLARUS_ANALYTICS_KEY_ID = "rr-synthetic"
    Institution.objects.all().update(created_at=datetime(2026, 9, 1, tzinfo=UTC))
    return tenant, clock


def report(tenant):
    return monthly.monthly_report(
        institution_id=tenant.institution.pk, month=MONTH, now=NOW
    )


def test_rr2_three_formal_fallbacks_one_w_eligible_theme_is_retired(v4, monkeypatch):
    tenant, clock = v4
    # Reconstruct the scenario (old implementation unavailable): three event-month
    # fallback Conversations; two began more than W before their fallback.
    for day, age in ((10, 1), (11, 8), (12, 9)):
        conv = conversation(tenant)
        event = datetime(2026, 10, day, tzinfo=UTC)
        message(conv, event - timedelta(days=age))
        clock[0] = event
        response = message(conv, event, role="assistant", fallback=True)
        capture(conversation=conv, question=QUESTION, response=response)
    assert KnowledgeGapMark.objects.count() == 1
    counts = bounded_inputs(
        institution_id=tenant.institution.pk,
        month=MONTH,
        profile=privacy.privacy_profile(),
        domains=domains.DOMAIN_POLICIES,
    )
    assert counts["conversations"] == 3
    assert counts["total"] == 6
    assert counts["assistant"] == counts["fallback"] == 3
    assert sum(counts["topics"].values()) == 1
    clock[0] = NOW - timedelta(days=1)
    record_transition(workers_quiesced=True, certify_previous=True)
    clock[0] = NOW
    theme_noise = Mock(side_effect=AssertionError("Retired v4 theme was sampled"))
    monkeypatch.setattr(monthly.policy, "theme_recurs", theme_noise)
    snapshot = monthly.publish_month(
        institution_id=tenant.institution.pk, month=MONTH, now=NOW
    )
    assert snapshot.payload["knowledge"] == monthly.knowledge_state(
        "withheld_by_policy"
    )
    data = report(tenant)
    assert data["knowledge"] == monthly.knowledge_state("withheld_by_policy")
    # Existing protected representations, never new exact API counts.
    assert data["utilization"] == {
        "conversations_started": monthly.policy.count_band(3),
        "messages": monthly.policy.count_band(6),
    }
    assert data["quality"]["fallback"] == monthly.policy.fallback_interval(3, 3)
    theme_noise.assert_not_called()


@pytest.mark.parametrize(
    "created",
    [
        datetime(2026, 9, 1, tzinfo=UTC),
        datetime(2026, 10, 15, tzinfo=UTC),
        datetime(2026, 11, 1, tzinfo=UTC),
    ],
)
@pytest.mark.parametrize("traffic", [0, 1, 20])
def test_rr2_unknown_history_uniform_across_traffic_and_tenant_chronology(
    v4, created, traffic
):
    tenant, clock = v4
    Institution.objects.filter(pk=tenant.institution.pk).update(created_at=created)
    for _ in range(traffic):
        conv = conversation(tenant)
        message(
            conv, datetime(2026, 10, 2, tzinfo=UTC), role="assistant", fallback=True
        )
    clock[0] = NOW
    before = records()
    with CaptureQueriesContext(connection) as queries:
        assert report(tenant)["knowledge"] == monthly.knowledge_state(
            "withheld_by_policy"
        )
    assert records() == before
    assert not any(
        "knowledgegapmark" in q["sql"] or "knowledgegapcoveragefailure" in q["sql"]
        for q in queries
    )
    assert monthly.knowledge_context(
        institution_id=tenant.institution.pk, month=MONTH
    ) == ((), "withheld_by_policy")


@pytest.mark.parametrize(
    "cutoff,month,withheld",
    [
        (datetime(2026, 10, 1, tzinfo=UTC), date(2026, 9, 1), False),
        (datetime(2026, 10, 1, tzinfo=UTC), MONTH, True),
        (datetime(2026, 10, 15, tzinfo=UTC), MONTH, True),
        (datetime(2026, 10, 15, tzinfo=UTC), date(2026, 11, 1), True),
        (
            datetime(2026, 10, 31, 21, tzinfo=timezone(timedelta(hours=-3))),
            MONTH,
            False,
        ),
        (None, MONTH, True),
    ],
)
def test_rr2_half_open_utc_month_policy(monkeypatch, cutoff, month, withheld):
    # Hypothetical independently verified boundary, not an actual rollout record.
    monkeypatch.setattr(retirement, "VERIFIED_LEGACY_SAFE_BEFORE", cutoff)
    assert retirement.legacy_themes_withheld(month) is withheld


@pytest.mark.parametrize("method", ["get", "head"])
@pytest.mark.parametrize(
    "cutoff,readable",
    [
        (None, False),
        (datetime(2026, 10, 15, tzinfo=UTC), False),
        (datetime(2026, 11, 1, tzinfo=UTC), True),
    ],
)
def test_rr2_existing_snapshot_masking_or_compatible_historical_read_never_writes(
    v4, monkeypatch, cutoff, readable, method
):
    tenant, clock = v4
    clock[0] = NOW
    snapshot = monthly.publish_month(
        institution_id=tenant.institution.pk, month=MONTH, now=NOW
    )
    # Model an already released compatible historic result; never reconstruct it
    # from surviving marks. Its stored bytes, timestamp and cost must stay fixed.
    original = copy.deepcopy(snapshot.payload)
    original["knowledge"] = {
        **monthly.knowledge_state("classified"),
        "themes": [{"category": "deadlines", "state": "recurring"}],
    }
    snapshot.payload = original
    snapshot.save(update_fields=["payload"])
    monkeypatch.setattr(retirement, "VERIFIED_LEGACY_SAFE_BEFORE", cutoff)
    before = records()
    noise = Mock(side_effect=AssertionError("Reader sampled"))
    writer = Mock(side_effect=AssertionError("Reader published"))
    monkeypatch.setattr(privacy, "discrete_laplace", noise)
    monkeypatch.setattr(monthly, "publish_month", writer)
    with CaptureQueriesContext(connection) as queries:
        response = getattr(tenant.api, method)(
            "/api/institution/analytics/", {"month": "2026-10"}
        )
    assert response.status_code == 200
    data = response.data
    assert data["knowledge"] == (
        original["knowledge"]
        if readable
        else monthly.knowledge_state("withheld_by_policy")
    )
    assert data["utilization"] == original["utilization"]
    assert data["quality"]["fallback"] == original["fallback"]
    assert records() == before
    noise.assert_not_called()
    writer.assert_not_called()
    assert not any(
        q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        for q in queries
    )
    # Another Institution cannot inherit the release.
    foreign = Institution.objects.exclude(pk=tenant.institution.pk).first()
    assert (
        monthly.monthly_report(institution_id=foreign.pk, month=MONTH, now=NOW)[
            "knowledge"
        ]["themes"]
        == []
    )


def test_rr2_cutoff_never_inferred_from_migration_epoch_or_capture_interval(v4):
    tenant, clock = v4
    # All these independent records exist; none attests complete fleet rollout.
    assert KnowledgeGapCaptureEpoch.objects.exists()
    assert KnowledgeGapCaptureInterval.objects.exists()
    assert retirement.VERIFIED_LEGACY_SAFE_BEFORE is None
    for month in (date(2026, 9, 1), MONTH, date(2027, 1, 1)):
        assert retirement.legacy_themes_withheld(month)
    # Even a supplied "available" context must not bypass retirement.
    assert monthly.protected_knowledge(
        institution_id=tenant.institution.pk,
        month=MONTH,
        context=(domains.DOMAIN_POLICIES, None),
    ) == monthly.knowledge_state("withheld_by_policy")


def test_rr2_original_review_v4_scope_probe_now_withheld(v4):
    # Exact three (first USER, fallback) pairs from Claude test_rr_v4_scope.py,
    # conversation 081aad6c. Keep its intermediate 3-vs-1 evidence; enforce the
    # approved disclosure policy rather than accepting a reduced histogram.
    tenant, clock = v4
    for first, event in (
        (datetime(2026, 11, 3, tzinfo=UTC), datetime(2026, 11, 4, tzinfo=UTC)),
        (datetime(2026, 10, 2, tzinfo=UTC), datetime(2026, 11, 20, tzinfo=UTC)),
        (datetime(2026, 11, 1, tzinfo=UTC), datetime(2026, 11, 25, tzinfo=UTC)),
    ):
        clock[0] = first
        conv = conversation(tenant)
        message(conv, first)
        clock[0] = event
        response = message(conv, event, role="assistant", fallback=True)
        capture(conversation=conv, question=QUESTION, response=response)
    clock[0] = datetime(2026, 12, 8, tzinfo=UTC)
    record_transition(workers_quiesced=True, certify_previous=True)
    clock[0] = datetime(2026, 12, 9, tzinfo=UTC)
    month = date(2026, 11, 1)
    counts = bounded_inputs(
        institution_id=tenant.institution.pk,
        month=month,
        profile=privacy.privacy_profile(),
        domains=domains.DOMAIN_POLICIES,
    )
    assert KnowledgeGapMark.objects.count() == 1
    assert counts["fallback"] == 3 and counts["topics"]["deadlines"] == 1
    assert monthly.knowledge_context(
        institution_id=tenant.institution.pk, month=month, now=clock[0]
    ) == ((), "withheld_by_policy")
    snapshot = monthly.publish_month(
        institution_id=tenant.institution.pk, month=month, now=clock[0]
    )
    assert snapshot.payload["knowledge"] == monthly.knowledge_state(
        "withheld_by_policy"
    )
    assert snapshot.payload["fallback"] == monthly.policy.fallback_interval(3, 3)


def test_rr2_retired_themes_alone_cannot_create_empty_release(
    v4, settings, monkeypatch
):
    tenant, clock = v4
    clock[0] = NOW
    settings.CLARUS_ANALYTICS_ACTIVITY_ENABLED = False
    before = records()
    noise = Mock(side_effect=AssertionError("Withheld-only publication sampled"))
    monkeypatch.setattr(privacy, "discrete_laplace", noise)
    assert (
        monthly.publish_month(
            institution_id=tenant.institution.pk, month=MONTH, now=NOW
        )
        is None
    )
    assert records() == before
    noise.assert_not_called()
