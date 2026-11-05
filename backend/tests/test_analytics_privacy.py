"""Bounded contribution, protected decisions, tenant isolation and durable budgets."""

from copy import deepcopy
from datetime import UTC, date, datetime
from fractions import Fraction
from importlib import reload
from io import StringIO

import pytest
from apps.conversations.models import (
    KnowledgeGapCaptureEpoch,
    KnowledgeGapMark,
    Message,
)
from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER
from apps.institutions import disclosure, monthly, privacy
from apps.institutions.analytics_contributions import bounded_inputs
from apps.institutions.models import (
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
)
from django.core.management import call_command
from django.db import OperationalError
from django.utils import timezone

from .analytics_fixtures import institution_history as institution_history
from .analytics_fixtures import publish
from .knowledge_gap_fixtures import approved_themes as approved_themes_fixture
from .knowledge_gap_fixtures import knowledge_domain as knowledge_domain_fixture
from .privacy_fixtures import test_profile as synthetic_profile
from .test_analytics_v4 import enabled as enabled_fixture
from .test_institution_activity_analytics import conversation, message
from .test_institution_analytics import REPORT_NOW, metrics
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
enabled = enabled_fixture
knowledge_domain = knowledge_domain_fixture
approved_themes = approved_themes_fixture
MONTH = date(2026, 10, 1)
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)


def test_ten_thousand_messages_bounded_stably_with_consistent_fallback_subset(
    institution_env, enabled, django_assert_num_queries
):
    a, b = institution_env
    conv = conversation(a)
    rows = [
        Message(
            conversation=conv,
            role="user" if index % 2 == 0 else "assistant",
            content=INSUFFICIENT_CONTEXT_ANSWER
            if index % 4 == 1
            else "Synthetic bounded input",
        )
        for index in range(10000)
    ]
    Message.objects.bulk_create(rows)
    Message.objects.filter(conversation=conv).update(
        created_at=datetime(2026, 10, 10, tzinfo=UTC)
    )
    message(conversation(b), "assistant", content=INSUFFICIENT_CONTEXT_ANSWER)
    profile = privacy.privacy_profile()
    with django_assert_num_queries(1):
        counts = bounded_inputs(
            institution_id=a.institution.pk, month=MONTH, profile=profile
        )
    assert counts == {
        "conversations": 1,
        "total": 20,
        "assistant": 10,
        "fallback": 5,
        "topics": dict.fromkeys(monthly.CATEGORIES, 0),
    }
    assert monthly.activity_counts(institution_id=a.institution.pk, month=MONTH) == {
        key: value for key, value in counts.items() if key != "topics"
    }
    assert Message.objects.filter(conversation=conv).count() == 10000
    # Tie timestamps are broken by PK, never unspecified database iteration order.
    assert (
        bounded_inputs(institution_id=a.institution.pk, month=MONTH, profile=profile)
        == counts
    )
    other = bounded_inputs(
        institution_id=b.institution.pk, month=MONTH, profile=profile
    )
    assert other["total"] == other["assistant"] == other["fallback"] == 1


def test_assistant_cap_is_independent_and_fallback_uses_selected_answers(
    institution_env, enabled, settings
):
    a, _ = institution_env
    settings.CLARUS_ANALYTICS_PRIVACY_PROFILE = deepcopy(synthetic_profile())
    settings.CLARUS_ANALYTICS_PRIVACY_PROFILE["c_assistant"] = 2
    conv = conversation(a)
    for index in range(30):
        message(
            conv,
            "assistant",
            content="Synthetic answer" if index < 2 else INSUFFICIENT_CONTEXT_ANSWER,
        )
    counts = monthly.activity_counts(institution_id=a.institution.pk, month=MONTH)
    assert counts == {"conversations": 0, "total": 20, "assistant": 2, "fallback": 0}


def test_one_fixed_topic_per_conversation_month_and_zero_bins_are_protected(
    institution_env, approved_themes, monkeypatch
):
    a, b = institution_env
    conv = conversation(a)
    for category in ["requirements", "unknown", "deadlines", "procedures"]:
        KnowledgeGapMark.objects.create(
            institution=a.institution,
            conversation=conv,
            month=MONTH,
            taxonomy_version=2,
            category=category,
        )
    KnowledgeGapMark.objects.create(
        institution=b.institution,
        conversation=conversation(b),
        month=MONTH,
        taxonomy_version=2,
        category="requirements",
    )
    domains = monthly.publishable_policies(
        a.institution.pk, start=monthly.bounds(MONTH)[0]
    )
    inputs = bounded_inputs(
        institution_id=a.institution.pk,
        month=MONTH,
        profile=privacy.privacy_profile(),
        domains=domains,
    )
    assert inputs["topics"] == {
        "deadlines": 1,
        "required_documents": 0,
        "procedures": 0,
        "requirements": 0,
        "service_channels": 0,
    }
    KnowledgeGapCaptureEpoch.objects.update_or_create(
        taxonomy_version=2, defaults={"started_at": datetime(2026, 9, 1, tzinfo=UTC)}
    )
    seen = []

    def draw(q):
        seen.append(q)
        return 100

    monkeypatch.setattr(privacy, "discrete_laplace", draw)
    result = monthly.protected_knowledge(institution_id=a.institution.pk, month=MONTH)
    assert len(seen) == len(monthly.CATEGORIES) == len(result["themes"]) == 5
    assert "unknown" not in str(result)


@pytest.mark.parametrize(
    "raw", [29, 30, 99, 100, 249, 250, 499, 500, 999, 1000, 4999, 5000]
)
def test_no_raw_eligibility_gate_at_count_boundaries(enabled, monkeypatch, raw):
    monkeypatch.setattr(privacy, "discrete_laplace", lambda q: 10000)
    assert disclosure.count_band(raw)["code"] == "5000_plus"
    monkeypatch.setattr(privacy, "discrete_laplace", lambda q: -10000)
    assert disclosure.count_band(raw) == {"state": "insufficient_data"}


@pytest.mark.parametrize("raw_denominator", [0, 99, 100])
def test_fallback_protected_denominator_eligibility_not_raw_threshold(
    enabled, monkeypatch, raw_denominator
):
    values = iter([0, 100000])  # Independent numerator and denominator samples.
    monkeypatch.setattr(privacy, "discrete_laplace", lambda q: next(values))
    assert disclosure.fallback_interval(0, raw_denominator)["state"] == "interval"
    values = iter([0, -100000])
    assert (
        disclosure.fallback_interval(0, raw_denominator)["state"] == "insufficient_data"
    )


@pytest.mark.parametrize("denominator", [-1000, -1, 0, 1, 99])
def test_undefined_noisy_ratios_are_unavailable_without_raw_fallback(denominator):
    assert disclosure.interval_from_protected(
        50, denominator, numerator_radius=1, denominator_radius=1
    ) == {"state": "insufficient_data"}


@pytest.mark.parametrize(
    "numerator", [0, 4999, 5000, 9999, 10000, 94999, 95000, 100000]
)
def test_protected_percentage_boundaries_are_deterministic_postprocessing(numerator):
    output = disclosure.interval_from_protected(
        numerator, 100000, numerator_radius=1, denominator_radius=1
    )
    expected = min(95, (numerator * 10000 // 100000) // 500 * 5)
    assert output["lower_percent"] == expected
    assert output["upper_percent"] == expected + 5


@pytest.mark.parametrize("change", ["definition", "policy", "key", "delete"])
def test_spent_month_cannot_resample_after_changes_or_snapshot_deletion(
    enabled, institution_env, settings, monkeypatch, change
):
    a, _ = institution_env
    assert publish(a) is not None
    first = metrics(a.api)
    snapshot = AnalyticsMonthlyPublication.objects.get()
    release = AnalyticsPrivacyRelease.objects.get()

    def forbidden(q):
        pytest.fail("A spent month was independently resampled")

    monkeypatch.setattr(privacy, "discrete_laplace", forbidden)
    if change == "definition":
        monkeypatch.setattr(disclosure, "DEFINITIONS_VERSION", 5)
    elif change == "policy":
        settings.CLARUS_ANALYTICS_PRIVACY_PROFILE["reporting_version"] = (
            "changed-profile"
        )
    elif change == "key":
        settings.CLARUS_ANALYTICS_KEY_ID = "rotated-id"
    else:
        snapshot.delete()
    response = a.api.get("/api/institution/analytics/")
    assert response.status_code == 200
    report = response.json()
    assert report["publication"]["state"] == "withheld_by_policy"
    assert report["utilization"]["messages"]["state"] == "withheld_by_policy"
    assert AnalyticsPrivacyRelease.objects.get().pk == release.pk
    assert len(first["policy_version"]) > 0


def test_restart_reuses_persisted_snapshot_without_sampling(
    enabled, institution_env, monkeypatch
):
    a, _ = institution_env
    assert publish(a) is not None
    first = metrics(a.api)
    reload(disclosure)
    monkeypatch.setattr(
        privacy, "discrete_laplace", lambda q: pytest.fail("Restart resampled")
    )
    assert metrics(a.api) == first
    assert AnalyticsPrivacyRelease.objects.count() == 1


def test_lifetime_composition_caps_releases_across_months_without_profile_reset(
    enabled, institution_env, settings
):
    a, _ = institution_env
    settings.CLARUS_ANALYTICS_FIRST_MONTH = "2026-09"
    # One release is affordable, two are not. All comparisons are exact Fractions.
    profile = deepcopy(synthetic_profile())
    profile["cumulative_limit_ratio"] = [2, 1]
    settings.CLARUS_ANALYTICS_PRIVACY_PROFILE = profile
    first = monthly.publish_month(
        institution_id=a.institution.pk, month=date(2026, 9, 1), now=REPORT_NOW
    )
    assert first is not None
    assert (
        monthly.publish_month(
            institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
        )
        is None
    )
    assert AnalyticsPrivacyRelease.objects.count() == 1
    release = AnalyticsPrivacyRelease.objects.get()
    assert Fraction(release.charge_ratio) == privacy.privacy_profile().release_ratio
    # Increasing/relabeling a profile cannot silently reset the durable cap.
    settings.CLARUS_ANALYTICS_PRIVACY_PROFILE = synthetic_profile()
    assert (
        monthly.publish_month(
            institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
        )
        is None
    )
    assert set(release.profile) == set(profile)
    assert "seed" not in str(release.profile) and "offset" not in str(release.profile)


def test_failed_publication_rolls_back_budget_and_snapshot(
    enabled, institution_env, monkeypatch
):
    a, _ = institution_env

    def fail(**kwargs):
        raise OperationalError("Synthetic failure after budget reservation")

    monkeypatch.setattr(monthly, "protected_knowledge", fail)
    with pytest.raises(OperationalError):
        publish(a)
    assert not AnalyticsPrivacyRelease.objects.exists()
    assert not AnalyticsMonthlyPublication.objects.exists()
    assert metrics(a.api)["publication"]["state"] == "not_published"


def test_missing_profile_and_closed_code_gates_block_api_and_command(
    institution_env, settings, monkeypatch
):
    a, _ = institution_env
    settings.CLARUS_ANALYTICS_ACTIVITY_ENABLED = True
    settings.CLARUS_ANALYTICS_THEMES_ENABLED = True
    settings.CLARUS_ANALYTICS_PRIVACY_PROFILE = synthetic_profile()
    assert (
        not disclosure.ACTIVITY_RELEASE_APPROVED
        and not disclosure.THEMES_RELEASE_APPROVED
    )
    monkeypatch.setattr(
        monthly,
        "bounded_inputs",
        lambda **kwargs: pytest.fail("Closed gate aggregated private data"),
    )
    report = metrics(a.api)
    assert report["utilization"]["messages"]["state"] == "withheld_by_policy"
    assert report["knowledge"]["state"] == "withheld_by_policy"
    call_command("analytics_monthly", month="2026-10", stdout=StringIO())
    assert (
        not AnalyticsMonthlyPublication.objects.exists()
        and not AnalyticsPrivacyRelease.objects.exists()
    )
    assert (
        a.api.get("/api/institution/analytics/", {"epsilon": "99"}).status_code == 400
    )


def test_themes_only_never_select_activity_messages(
    institution_env, approved_themes, settings
):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    a, _ = institution_env
    settings.CLARUS_ANALYTICS_ACTIVITY_ENABLED = False
    KnowledgeGapCaptureEpoch.objects.update_or_create(
        taxonomy_version=2, defaults={"started_at": datetime(2026, 9, 1, tzinfo=UTC)}
    )
    with CaptureQueriesContext(connection) as queries:
        assert publish(a) is not None
        report = metrics(a.api)
    assert report["utilization"]["messages"]["state"] == "withheld_by_policy"
    # Feedback live reporting has its approved Message join; the bounded input
    # statement itself must not SELECT Messages when activity is unauthorized.
    bounded = [q["sql"] for q in queries if 'AS "bounded_topic"' in q["sql"]]
    assert len(bounded) == 1
    assert '"conversations_message"' not in bounded[0]


def test_malformed_profile_is_withheld_without_serialization_failure(
    institution_env, enabled, settings
):
    a, _ = institution_env
    settings.CLARUS_ANALYTICS_PRIVACY_PROFILE = {"not_serializable": object()}
    report = metrics(a.api)
    assert report["utilization"]["messages"]["state"] == "withheld_by_policy"
    assert not AnalyticsPrivacyRelease.objects.exists()


def test_noise_cannot_authorize_an_unapproved_domain_category(
    institution_env, approved_themes, monkeypatch
):
    from dataclasses import replace

    from apps.conversations import knowledge_gap_domains

    a, _ = institution_env
    domain = replace(approved_themes, categories=("deadlines",))
    monkeypatch.setattr(knowledge_gap_domains, "DOMAIN_POLICIES", (domain,))
    KnowledgeGapCaptureEpoch.objects.update_or_create(
        taxonomy_version=2, defaults={"started_at": datetime(2026, 9, 1, tzinfo=UTC)}
    )
    calls = []

    def noise(q):
        calls.append(q)
        return 100

    monkeypatch.setattr(privacy, "discrete_laplace", noise)
    report = monthly.protected_knowledge(institution_id=a.institution.pk, month=MONTH)
    assert report["themes"] == [{"category": "deadlines", "state": "recurring"}]
    assert len(calls) == len(monthly.CATEGORIES)


@pytest.mark.parametrize("revoked", ["ACTIVITY", "THEMES"])
def test_revoking_one_gate_during_sampling_rolls_back_even_if_other_stays_authorized(
    institution_env, approved_themes, monkeypatch, settings, revoked
):
    a, _ = institution_env
    KnowledgeGapCaptureEpoch.objects.update_or_create(
        taxonomy_version=2, defaults={"started_at": datetime(2026, 9, 1, tzinfo=UTC)}
    )

    def revoke(q):
        setattr(settings, f"CLARUS_ANALYTICS_{revoked}_ENABLED", False)
        return 0

    monkeypatch.setattr(privacy, "discrete_laplace", revoke)
    assert (
        monthly.publish_month(
            institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
        )
        is None
    )
    assert not AnalyticsPrivacyRelease.objects.exists()
    assert not AnalyticsMonthlyPublication.objects.exists()
