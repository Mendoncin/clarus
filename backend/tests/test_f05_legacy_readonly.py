"""Classifier availability versioning cannot remove valid H/F or relax accounting."""

from unittest.mock import Mock

import pytest
from apps.institutions import disclosure, monthly, privacy
from apps.institutions.models import (
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
)
from django.db import connection
from django.test.utils import CaptureQueriesContext

from .analytics_fixtures import institution_history as institution_history
from .test_analytics_f01 import enabled as enabled_fixture
from .test_analytics_f01 import institution_env as institution_fixture
from .test_institution_analytics import REPORT_NOW

institution_env = institution_fixture
enabled = enabled_fixture
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    from django.utils import timezone

    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)


@pytest.mark.parametrize("method", ["get", "head"])
def test_old_op1_snapshot_keeps_numeric_output_and_masks_only_themes(
    institution_env, enabled, monkeypatch, method
):
    tenant = institution_env[0]
    snapshot = monthly.publish_month(
        institution_id=tenant.institution.pk,
        month=monthly.first_month(),
        now=REPORT_NOW,
    )
    assert snapshot
    snapshot.policy_version = disclosure.policy_version() + ":kg-op1"
    snapshot.save(update_fields=["policy_version"])
    before = [
        list(m.objects.order_by("pk").values())
        for m in (AnalyticsPrivacyRelease, AnalyticsMonthlyPublication)
    ]
    sampler = Mock(side_effect=AssertionError("read resampled"))
    writer = Mock(side_effect=AssertionError("read published"))
    monkeypatch.setattr(privacy, "discrete_laplace", sampler)
    monkeypatch.setattr(monthly, "publish_month", writer)
    with CaptureQueriesContext(connection) as queries:
        response = getattr(tenant.api, method)(
            "/api/institution/analytics/", {"month": "2026-10"}
        )
    assert response.status_code == 200
    assert response.data["publication"]["state"] == "published"
    assert response.data["utilization"] == snapshot.payload["utilization"]
    assert response.data["quality"]["fallback"] == snapshot.payload["fallback"]
    assert response.data["knowledge"]["state"] == "withheld_by_policy"
    assert [
        list(m.objects.order_by("pk").values())
        for m in (AnalyticsPrivacyRelease, AnalyticsMonthlyPublication)
    ] == before
    sampler.assert_not_called()
    writer.assert_not_called()
    assert not any(
        q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        for q in queries
    )


def test_old_op1_still_requires_measured_accounting(institution_env, enabled):
    tenant = institution_env[0]
    from types import SimpleNamespace

    release = AnalyticsPrivacyRelease.objects.create(
        institution=tenant.institution, month=monthly.first_month(), legacy=True
    )
    snapshot = SimpleNamespace(policy_version=disclosure.policy_version() + ":kg-op1")
    with pytest.raises(ValueError, match="measured"):
        monthly.validate_snapshot_accounting(snapshot, release)
