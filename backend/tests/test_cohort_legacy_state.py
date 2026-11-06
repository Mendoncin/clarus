"""F1: unpublished v5 states reflect the existing v1 compatibility interlock."""

from datetime import UTC, date, datetime
from unittest.mock import Mock

import pytest
from apps.conversations.models import (
    KnowledgeGapCaptureInterval,
    KnowledgeGapRetentionScope,
)
from apps.institutions import cohort_accounting as accounting
from apps.institutions import cohort_reporting as reporting
from apps.institutions.models import (
    AnalyticsCohortRelease,
    AnalyticsCohortSnapshot,
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
)
from apps.institutions.privacy import profile_from_dict as v1_profile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from .privacy_fixtures import test_profile as old_profile
from .test_cohort_accounting import release
from .test_cohort_publication import MONTH
from .test_cohort_publication import enabled as enabled_fixture
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
enabled = enabled_fixture
pytestmark = pytest.mark.django_db
URL = "/api/institution/analytics/cohorts/"


@pytest.fixture(autouse=True)
def consolidated_quarter(enabled, monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: datetime(2027, 2, 10, tzinfo=UTC))


def legacy_history(tenant, kind, month):
    if kind == "known_charge":
        profile = v1_profile(old_profile())
        AnalyticsPrivacyRelease.objects.create(
            institution=tenant.institution,
            month=month,
            legacy=False,
            profile=profile.as_dict(),
            profile_digest=profile.fingerprint,
            charge_ratio=str(profile.release_ratio),
        )
    elif kind == "tombstone":
        AnalyticsPrivacyRelease.objects.create(
            institution=tenant.institution, month=month, legacy=True
        )
    else:
        assert kind == "orphan_snapshot"
        AnalyticsMonthlyPublication.objects.create(
            institution=tenant.institution,
            month=month,
            definitions_version=3,
            policy_version="legacy",
            payload={"historical": "unchanged"},
        )


def read_only_request(tenant, method, monkeypatch):
    models = (
        AnalyticsPrivacyRelease,
        AnalyticsMonthlyPublication,
        AnalyticsCohortRelease,
        AnalyticsCohortSnapshot,
        KnowledgeGapRetentionScope,
        KnowledgeGapCaptureInterval,
    )
    before = [list(model.objects.order_by("pk").values()) for model in models]
    forbidden = []
    for path in (
        "apps.institutions.cohort_reporting.publish_family",
        "apps.institutions.cohort_reporting.cohort_inputs",
        "apps.institutions.cohort_reporting.thematic_context",
        "apps.institutions.cohort_privacy.protect_vector",
        "apps.institutions.privacy.discrete_laplace",
        "apps.institutions.privacy_accounting.reserve_release",
        "apps.conversations.knowledge_gap_retention.mark_deadline",
        "apps.conversations.knowledge_gap_coverage.observe_operational_time",
        "apps.institutions.monthly.mark_deadline",
        "apps.institutions.monthly.observe_operational_time",
    ):
        mock = Mock(side_effect=AssertionError("Reader called a writer or sampler"))
        monkeypatch.setattr(path, mock)
        forbidden.append(mock)
    with CaptureQueriesContext(connection) as queries:
        response = getattr(tenant.api, method)(URL, {"month": "2026-10"})
    assert response.status_code == 200
    assert response["Cache-Control"] == "private, no-store"
    if method == "head":
        assert response.content == b""
    assert [list(model.objects.order_by("pk").values()) for model in models] == before
    for mock in forbidden:
        mock.assert_not_called()
    assert not any(
        q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        for q in queries
    )
    assert not any(
        (
            "conversations_message" in q["sql"]
            or "conversations_conversation" in q["sql"]
        )
        and "conversations_feedback" not in q["sql"]
        for q in queries
    )
    return response.data


@pytest.mark.parametrize("method", ["get", "head"])
@pytest.mark.parametrize("kind", ["tombstone", "known_charge", "orphan_snapshot"])
@pytest.mark.parametrize("legacy_month", [MONTH, date(2026, 11, 1)])
def test_legacy_blocked_unpublished_v5_is_policy_withheld(
    institution_env, monkeypatch, method, kind, legacy_month
):
    a, b = institution_env
    assert connection.vendor == "postgresql"
    legacy_history(a, kind, legacy_month)
    for month in reporting.quarter_months(MONTH):
        for family in "HF":
            assert not accounting.eligibility(
                institution_id=a.institution.pk,
                month=month,
                family=family,
                profile=reporting.configured_profile(),
            )
    data = read_only_request(a, method, monkeypatch)
    assert data["utilization"] == {
        "conversations_started": {"state": "withheld_by_policy"},
        "question_intensity": {"state": "withheld_by_policy"},
    }
    assert data["conversation_fallback"] == {"state": "withheld_by_policy"}
    # The other Institution remains eligible and pending, even in the same period.
    for family in "HF":
        assert accounting.eligibility(
            institution_id=b.institution.pk,
            month=MONTH,
            family=family,
            profile=reporting.configured_profile(),
        )
    other = read_only_request(b, method, monkeypatch)
    assert all(
        item == {"state": "not_published"} for item in other["utilization"].values()
    )
    assert other["conversation_fallback"] == {"state": "not_published"}
    assert data["feedback"] == other["feedback"]
    assert not AnalyticsCohortRelease.objects.exists()
    assert not AnalyticsCohortSnapshot.objects.exists()


@pytest.mark.parametrize("method", ["get", "head"])
@pytest.mark.parametrize("families", ["H", "HF"])
def test_compatible_v5_publications_survive_later_v1_blocker(
    institution_env, monkeypatch, method, families
):
    a, _ = institution_env
    profile = reporting.configured_profile()
    for month in reporting.quarter_months(MONTH):
        for family, cells in (("H", [1000, 0, 0]), ("F", [100, 900])):
            if family not in families:
                continue
            row = release(profile, month, family)
            row.protected_cells = cells
            persisted = AnalyticsCohortRelease.objects.create(
                institution=a.institution, **vars(row)
            )
            AnalyticsCohortSnapshot.objects.create(
                release=persisted,
                definitions_version=reporting.DEFINITIONS_VERSION,
                payload=reporting.family_payload(family, cells, profile),
            )
    expected = read_only_request(a, method, monkeypatch)
    assert expected["utilization"]["conversations_started"]["state"] == "interval"
    assert expected["conversation_fallback"]["state"] == (
        "interval" if "F" in families else "not_published"
    )
    legacy_history(a, "tombstone", date(2026, 11, 1))
    if "F" not in families:
        # Existing H stays visible while only the missing F becomes prohibited.
        expected["conversation_fallback"] = {"state": "withheld_by_policy"}
    assert read_only_request(a, method, monkeypatch) == expected
