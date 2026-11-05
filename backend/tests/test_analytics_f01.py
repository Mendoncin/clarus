"""F01 read/publication separation and institutional admission regressions."""

from datetime import UTC, date, datetime, timedelta
from io import StringIO
from unittest.mock import Mock

import pytest
from apps.conversations.models import (
    KnowledgeGapCaptureInterval,
    KnowledgeGapRetentionScope,
)
from apps.institutions import monthly, privacy
from apps.institutions.models import (
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
    Institution,
)
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from .test_analytics_v4 import enabled as enabled_fixture
from .test_institution_analytics import REPORT_NOW
from .test_institution_users_api import institution_env as institution_fixture

enabled = enabled_fixture
institution_env = institution_fixture
pytestmark = pytest.mark.django_db
MONTH = date(2026, 10, 1)
URL = "/api/institution/analytics/"


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)


@pytest.mark.parametrize(
    "created,allowed",
    [
        (datetime(2026, 9, 1, tzinfo=UTC), True),
        (datetime(2026, 10, 1, tzinfo=UTC), True),
        (datetime(2026, 10, 20, tzinfo=UTC), True),
        (datetime(2026, 11, 1, tzinfo=UTC) - timedelta(microseconds=1), True),
        (datetime(2026, 11, 1, tzinfo=UTC), False),
        (REPORT_NOW, False),
    ],
)
def test_new_publication_respects_institution_creation(
    institution_env, enabled, monkeypatch, created, allowed
):
    a, _ = institution_env
    Institution.objects.filter(pk=a.institution.pk).update(created_at=created)
    sample = Mock(wraps=privacy.discrete_laplace)
    monkeypatch.setattr(privacy, "discrete_laplace", sample)
    result = monthly.publish_month(
        institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
    )
    assert (result is not None) is allowed
    assert AnalyticsPrivacyRelease.objects.count() == int(allowed)
    assert AnalyticsMonthlyPublication.objects.count() == int(allowed)
    if not allowed:
        sample.assert_not_called()
        assert not KnowledgeGapRetentionScope.objects.exists()


@pytest.mark.parametrize(
    "operation", ["success", "before_insert", "after_insert", "retry"]
)
def test_creation_never_initializes_analytics(enabled, monkeypatch, operation):
    if operation == "success":
        Institution.objects.create(name="Created", slug="created")
    elif operation == "before_insert":
        with monkeypatch.context() as rejected:
            rejected.setattr(
                Institution,
                "save",
                Mock(side_effect=ValueError("Rejected before INSERT")),
            )
            with (
                pytest.raises(ValueError),
                CaptureQueriesContext(connection) as queries,
            ):
                Institution.objects.create(name="Invalid", slug="invalid")
            assert not [
                query
                for query in queries
                if query["sql"].lstrip().upper().startswith("INSERT")
            ]
    else:
        with pytest.raises(RuntimeError), transaction.atomic():
            Institution.objects.create(name="Aborted", slug="aborted")
            raise RuntimeError("Abort creation before commit")
        assert not Institution.objects.filter(slug="aborted").exists()
        if operation == "retry":
            Institution.objects.create(name="Retried", slug="aborted")
    assert not AnalyticsPrivacyRelease.objects.exists()
    assert not AnalyticsMonthlyPublication.objects.exists()
    assert not KnowledgeGapRetentionScope.objects.exists()


@pytest.mark.parametrize("method", ["get", "head"])
@pytest.mark.parametrize("published", [False, True])
@pytest.mark.parametrize("closed", [False, True])
def test_http_read_has_no_business_writes(
    institution_env, enabled, settings, monkeypatch, method, published, closed
):
    a, _ = institution_env
    Institution.objects.filter(pk=a.institution.pk).update(
        created_at=datetime(2026, 10, 1, tzinfo=UTC)
    )
    if published:
        assert monthly.publish_month(
            institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
        )
    models = (
        AnalyticsMonthlyPublication,
        AnalyticsPrivacyRelease,
        KnowledgeGapRetentionScope,
        KnowledgeGapCaptureInterval,
    )
    before = [list(model.objects.order_by("pk").values()) for model in models]
    if closed:
        settings.CLARUS_ANALYTICS_ACTIVITY_ENABLED = False
        settings.CLARUS_ANALYTICS_THEMES_ENABLED = False

    def forbidden(*args, **kwargs):
        pytest.fail("A report reader invoked publication or sampling")

    monkeypatch.setattr(monthly, "publish_month", forbidden)
    monkeypatch.setattr(monthly, "mark_deadline", forbidden)
    monkeypatch.setattr(monthly, "observe_operational_time", forbidden)
    monkeypatch.setattr(privacy, "discrete_laplace", forbidden)
    with CaptureQueriesContext(connection) as queries:
        response = getattr(a.api, method)(URL, {"month": "2026-10"})
    assert response.status_code == 200
    assert response["Cache-Control"] == "private, no-store"
    if method == "get":
        data = response.json()
        assert data["publication"]["state"] == (
            "withheld_by_policy"
            if closed
            else "published"
            if published
            else "not_published"
        )
        if not published:
            assert data["utilization"]["messages"] == {"state": "withheld_by_policy"}
            assert data["knowledge"]["themes"] == []
    assert [list(model.objects.order_by("pk").values()) for model in models] == before
    assert not [
        query["sql"]
        for query in queries
        if query["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
    ]


def test_command_skips_months_before_new_institutions(institution_env, enabled):
    call_command("analytics_monthly", month="2026-10", stdout=StringIO())
    assert not AnalyticsPrivacyRelease.objects.exists()
    assert not AnalyticsMonthlyPublication.objects.exists()
    assert not KnowledgeGapRetentionScope.objects.exists()


@pytest.mark.parametrize(
    "month", [date(2026, 10, 2), datetime(2026, 10, 1, tzinfo=UTC), "2026-10", None]
)
def test_internal_month_is_canonical(institution_env, enabled, monkeypatch, month):
    a, _ = institution_env
    sampler = Mock(side_effect=AssertionError("Invalid period sampled"))
    monkeypatch.setattr(privacy, "discrete_laplace", sampler)
    with pytest.raises(ValueError, match="canonical"):
        monthly.publish_month(
            institution_id=a.institution.pk, month=month, now=REPORT_NOW
        )
    assert not AnalyticsPrivacyRelease.objects.exists()
    assert not KnowledgeGapRetentionScope.objects.exists()
    sampler.assert_not_called()


def test_inactive_or_nonexistent_institution_cannot_publish(
    institution_env, enabled, monkeypatch
):
    a, _ = institution_env
    Institution.objects.filter(pk=a.institution.pk).update(is_active=False)
    sampler = Mock(side_effect=AssertionError("Inactive Institution sampled"))
    monkeypatch.setattr(privacy, "discrete_laplace", sampler)
    assert (
        monthly.publish_month(
            institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
        )
        is None
    )
    with pytest.raises(Institution.DoesNotExist):
        monthly.publish_month(institution_id=-1, month=MONTH, now=REPORT_NOW)
    assert not AnalyticsPrivacyRelease.objects.exists()
    assert not KnowledgeGapRetentionScope.objects.exists()
    sampler.assert_not_called()


@pytest.mark.parametrize("method", ["get", "head"])
@pytest.mark.parametrize(
    "evidence",
    [
        "missing",
        "fake_legacy",
        "wrong_charge",
        "wrong_digest",
        "wrong_profile",
        "zero_denominator",
    ],
)
def test_modern_snapshot_requires_verifiable_accounting(
    institution_env, enabled, monkeypatch, method, evidence
):
    from apps.institutions import disclosure

    a, _ = institution_env
    Institution.objects.filter(pk=a.institution.pk).update(
        created_at=datetime(2026, 9, 1, tzinfo=UTC)
    )
    if evidence in (
        "wrong_charge",
        "wrong_digest",
        "wrong_profile",
        "zero_denominator",
    ):
        assert monthly.publish_month(
            institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
        )
        release = AnalyticsPrivacyRelease.objects.get()
        field, value = {
            "wrong_charge": ("charge_ratio", "1"),
            "wrong_digest": ("profile_digest", "bad"),
            "wrong_profile": ("profile", {}),
            "zero_denominator": ("charge_ratio", "1/0"),
        }[evidence]
        # Corruption now requires schema-owner privileges; the reader must still
        # fail closed if an administrator bypasses the database trigger.
        from .analytics_db_owner import owner_maintenance

        with owner_maintenance(trigger="analytics_release_immutable"):
            AnalyticsPrivacyRelease.objects.filter(pk=release.pk).update(
                **{field: value}
            )
    else:
        AnalyticsMonthlyPublication.objects.create(
            institution=a.institution,
            month=MONTH,
            definitions_version=4,
            policy_version=disclosure.publication_policy_version(),
            payload=monthly.withheld_payload(),
        )
        if evidence == "fake_legacy":
            AnalyticsPrivacyRelease.objects.create(
                institution=a.institution, month=MONTH, legacy=True
            )
    before = list(AnalyticsPrivacyRelease.objects.values())
    sampler = Mock(side_effect=AssertionError("Inconsistent snapshot sampled"))
    monkeypatch.setattr(privacy, "discrete_laplace", sampler)
    with CaptureQueriesContext(connection) as queries:
        response = getattr(a.api, method)(URL, {"month": "2026-10"})
    assert response.status_code == 503
    assert response["Cache-Control"] == "private, no-store"
    assert list(AnalyticsPrivacyRelease.objects.values()) == before
    assert not [
        q
        for q in queries
        if q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
    ]
    sampler.assert_not_called()


def test_consumed_month_without_snapshot_is_withheld_and_never_redrawn(
    institution_env, enabled, monkeypatch
):
    a, _ = institution_env
    Institution.objects.filter(pk=a.institution.pk).update(
        created_at=datetime(2026, 9, 1, tzinfo=UTC)
    )
    snapshot = monthly.publish_month(
        institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
    )
    snapshot.delete()
    before = list(AnalyticsPrivacyRelease.objects.values())
    sampler = Mock(side_effect=AssertionError("Consumed month redrawn"))
    monkeypatch.setattr(privacy, "discrete_laplace", sampler)
    assert a.api.get(URL, {"month": "2026-10"}).json()["publication"] == {
        "state": "withheld_by_policy"
    }
    assert a.api.head(URL, {"month": "2026-10"}).status_code == 200
    assert (
        monthly.publish_month(
            institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
        )
        is None
    )
    assert list(AnalyticsPrivacyRelease.objects.values()) == before
    assert not AnalyticsMonthlyPublication.objects.exists()
    sampler.assert_not_called()


def test_snapshot_insert_failure_rolls_back_reservation_and_retention(
    institution_env, enabled, monkeypatch
):
    a, _ = institution_env
    Institution.objects.filter(pk=a.institution.pk).update(
        created_at=datetime(2026, 9, 1, tzinfo=UTC)
    )
    original = AnalyticsMonthlyPublication.objects.create

    def fail(**kwargs):
        assert AnalyticsPrivacyRelease.objects.filter(
            institution=a.institution, month=MONTH
        ).exists()
        # Real PostgreSQL NOT NULL violation, after reservation and sampling.
        return original(**{**kwargs, "policy_version": None})

    monkeypatch.setattr(AnalyticsMonthlyPublication.objects, "create", fail)
    with pytest.raises(IntegrityError):
        monthly.publish_month(
            institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
        )
    assert not AnalyticsPrivacyRelease.objects.exists()
    assert not AnalyticsMonthlyPublication.objects.exists()
    assert not KnowledgeGapRetentionScope.objects.exists()


@pytest.mark.parametrize("method", ["get", "head"])
def test_historical_snapshot_masks_themes_without_mutating_any_state(
    institution_env, enabled, method
):
    from copy import deepcopy

    from apps.institutions import disclosure

    from .test_institution_analytics import feedback

    a, _ = institution_env
    payload = monthly.withheld_payload()
    payload["utilization"]["messages"] = {
        "state": "band",
        "code": "100_249",
        "approximate": True,
    }
    payload["fallback"] = {
        "state": "interval",
        "lower_percent": 10,
        "upper_percent": 15,
        "upper_inclusive": False,
        "approximate": True,
    }
    payload["knowledge"] = {
        "state": "classified",
        "taxonomy_version": 1,
        "coverage": "partial",
        "themes": [
            {
                "category": "deadlines",
                "state": "recurring",
                "question": "PRIVATE-LEGACY",
            }
        ],
    }
    snapshot = AnalyticsMonthlyPublication.objects.create(
        institution=a.institution,
        month=MONTH,
        definitions_version=4,
        policy_version=disclosure.policy_version(),
        payload=payload,
    )
    AnalyticsPrivacyRelease.objects.create(
        institution=a.institution, month=MONTH, legacy=True
    )
    feedback(a, ["positive"])
    before = deepcopy(list(AnalyticsMonthlyPublication.objects.values()))
    ledger = list(AnalyticsPrivacyRelease.objects.values())
    response = getattr(a.api, method)(URL, {"month": "2026-10"})
    assert response.status_code == 200
    if method == "get":
        result = response.json()
        assert result["publication"]["state"] == "published"
        assert result["quality"]["feedback"]["positive"] == 1
        assert result["utilization"] == payload["utilization"]
        assert result["quality"]["fallback"] == payload["fallback"]
        assert result["knowledge"] == monthly.knowledge_state("withheld_by_policy")
        assert "PRIVATE-LEGACY" not in str(result)
    assert list(AnalyticsMonthlyPublication.objects.values()) == before
    assert list(AnalyticsPrivacyRelease.objects.values()) == ledger
    snapshot.refresh_from_db()
    assert snapshot.payload == payload
    assert not KnowledgeGapRetentionScope.objects.exists()


def test_unpublished_feedback_still_live_and_no_protected_zero(
    institution_env, enabled
):
    from .test_institution_analytics import feedback

    a, _ = institution_env
    Institution.objects.filter(pk=a.institution.pk).update(
        created_at=datetime(2026, 10, 1, tzinfo=UTC)
    )
    feedback(a, ["positive", "negative"])
    result = a.api.get(URL, {"month": "2026-10"}).json()
    assert result["publication"] == {"state": "not_published"}
    assert result["quality"]["feedback"]["total"] == 2
    assert result["quality"]["fallback"] == {"state": "withheld_by_policy"}
    assert result["knowledge"] == monthly.knowledge_state("withheld_by_policy")
    assert result["utilization"] == monthly.withheld_payload()["utilization"]
    assert not AnalyticsPrivacyRelease.objects.exists()


def test_global_admin_creation_does_not_publish(admin_client, enabled):
    response = admin_client.post(
        "/admin/institutions/institution/add/",
        {
            "name": "Admin-created Institution",
            "slug": "admin-created",
            "is_active": "on",
            "_save": "Save",
        },
    )
    assert response.status_code == 302
    assert Institution.objects.filter(slug="admin-created").exists()
    assert not AnalyticsPrivacyRelease.objects.exists()
    assert not AnalyticsMonthlyPublication.objects.exists()


def test_reader_failure_after_publication_commit_cannot_refund_or_resample(
    institution_env, enabled, monkeypatch
):
    from apps.institutions import analytics
    from django.db import OperationalError

    a, _ = institution_env
    Institution.objects.filter(pk=a.institution.pk).update(
        created_at=datetime(2026, 10, 1, tzinfo=UTC)
    )
    snapshot = monthly.publish_month(
        institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
    )
    ledger = list(AnalyticsPrivacyRelease.objects.values())
    monkeypatch.setattr(
        privacy,
        "discrete_laplace",
        Mock(side_effect=AssertionError("Reader retry resampled")),
    )
    with monkeypatch.context() as failing_reader:
        failing_reader.setattr(
            analytics,
            "feedback_analytics",
            Mock(side_effect=OperationalError("Synthetic Feedback query failure")),
        )
        assert a.api.get(URL, {"month": "2026-10"}).status_code == 503
    result = a.api.get(URL, {"month": "2026-10"}).json()
    assert result["publication"]["state"] == "published"
    assert AnalyticsMonthlyPublication.objects.get().pk == snapshot.pk
    assert list(AnalyticsPrivacyRelease.objects.values()) == ledger


def test_precreation_unpublished_month_is_withheld_but_calendar_list_remains_public(
    institution_env, enabled
):
    a, _ = institution_env
    result = a.api.get(URL, {"month": "2026-10"}).json()
    assert result["available_months"] == ["2026-10"]
    assert result["publication"] == {"state": "withheld_by_policy"}
    assert not AnalyticsPrivacyRelease.objects.exists()
