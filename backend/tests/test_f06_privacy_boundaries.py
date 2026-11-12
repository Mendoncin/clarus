"""C/D/H/I/J/K: integrated regressions using the existing F04 test mechanism."""

from datetime import UTC, datetime
from unittest.mock import Mock

import pytest
from apps.accounts.models import User
from apps.conversations.models import Conversation, Feedback, Message
from apps.institutions import privacy
from apps.institutions.models import AnalyticsCohortRelease, AnalyticsCohortSnapshot
from django.contrib import admin
from django.utils import timezone
from rest_framework import serializers
from rest_framework.test import APIClient

from .test_cohort_closure import seed
from .test_cohort_publication import MONTH
from .test_cohort_publication import enabled as enabled_fixture
from .test_institution_analytics import feedback
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
enabled = enabled_fixture
pytestmark = pytest.mark.django_db


def test_C01_C05_D01_feedback_changes_cannot_resample_v5(
    institution_env, enabled, monkeypatch
):
    a, _ = institution_env
    seed(a, MONTH, "H", [1000, 200, 300])
    seed(a, MONTH, "F", [100, 900])
    row = feedback(a, ["positive"], when=datetime(2026, 10, 20, tzinfo=UTC))[0]
    snapshots = list(AnalyticsCohortSnapshot.objects.order_by("pk").values())
    releases = list(AnalyticsCohortRelease.objects.order_by("pk").values())
    monkeypatch.setattr(
        privacy, "discrete_laplace", Mock(side_effect=AssertionError("F06 redraw"))
    )
    url = "/api/institution/analytics/cohorts/?month=2026-10"
    first = a.api.get(url).json()
    assert first["feedback"]["positive"] == 1
    for rating, comment in [
        ("negative", "exact"),
        ("positive", "new comment"),
        ("negative", ""),
    ]:
        response = a.member_api.put(
            f"/api/conversations/{row.message.conversation.public_id}/messages/{row.message.public_id}/feedback/",
            {"rating": rating, "comment": comment},
            format="json",
        )
        assert response.status_code == 200
        current = a.api.get(url).json()
        assert current["feedback"][rating] == 1
        assert {key: value for key, value in current.items() if key != "feedback"} == {
            key: value for key, value in first.items() if key != "feedback"
        }
        assert a.api.get(url).json() == current
        assert a.api.head(url).status_code == 200
        assert (
            list(AnalyticsCohortSnapshot.objects.order_by("pk").values()) == snapshots
        )
        assert list(AnalyticsCohortRelease.objects.order_by("pk").values()) == releases
    report = a.api.get("/api/feedback/").json()["results"][0]
    assert "message" not in report and report["comment"] == ""


def test_D07_last_login_is_exact_authorized_and_history_owner_only(institution_env):
    a, b = institution_env
    value = timezone.now().replace(microsecond=123456)
    User.objects.filter(pk=a.member.pk).update(last_login=value)
    response = a.api.get(f"/api/institution/users/{a.member.pk}/")
    assert response.status_code == 200
    assert response.json()[
        "last_login"
    ] == serializers.DateTimeField().to_representation(value)
    a.member.refresh_from_db()
    assert a.member.last_login == value
    assert a.member_api.get("/api/institution/users/").status_code == 403
    assert b.api.get(f"/api/institution/users/{a.member.pk}/").status_code == 404
    conv = Conversation.objects.create(
        institution=a.institution, assistant=a.assistant, user=a.member
    )
    assert a.api.get(f"/api/conversations/{conv.public_id}/").status_code == 404
    assert a.member_api.get(f"/api/conversations/{conv.public_id}/").status_code == 200


def test_J01_J03_internal_admin_does_not_inherit_institution_role(institution_env):
    a, _ = institution_env
    browser = APIClient()
    browser.force_login(a.admin)
    assert browser.get("/admin/").status_code == 302
    staff = User.objects.create_user("f06-staff@example.com", is_staff=True)
    browser.force_login(staff)
    assert browser.get("/admin/accounts/user/").status_code == 403
    assert not {Conversation, Message, Feedback} & set(admin.site._registry)


def test_K01_unmocked_default_gates_remain_closed():
    from config.settings import base

    for name in (
        "CLARUS_ANALYTICS_ACTIVITY_ENABLED",
        "CLARUS_ANALYTICS_THEMES_ENABLED",
        "CLARUS_ANALYTICS_COHORT_ENABLED",
        "CLARUS_ANALYTICS_ISOLATED_TEST_MODE",
        "CLARUS_KNOWLEDGE_CAPTURE_ENABLED",
    ):
        assert getattr(base, name) is False
    assert base.CLARUS_ANALYTICS_PRIVACY_PROFILE is None
    assert base.CLARUS_ANALYTICS_COHORT_PROFILE is None
    assert base.CLARUS_ANALYTICS_COHORT_OBSERVATION_DAYS == 7
