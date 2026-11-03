"""Private calculations, publication policy and explicit residual inference risks."""

from datetime import UTC, date, datetime, timedelta
from io import StringIO

import pytest
from apps.accounts.models import User
from apps.conversations.models import Conversation
from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER
from apps.institutions import analytics, disclosure, monthly
from apps.institutions.models import AnalyticsMonthlyPublication
from django.core.management import call_command
from django.db import OperationalError

from .knowledge_gap_fixtures import approved_themes as approved_themes_fixture
from .knowledge_gap_fixtures import knowledge_domain as knowledge_domain_fixture
from .test_feedback import env as feedback_fixture
from .test_institution_activity_analytics import conversation, message
from .test_institution_analytics import NOW, REPORT_NOW, feedback, metrics
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
knowledge_domain = knowledge_domain_fixture
approved_themes = approved_themes_fixture
feedback_env = feedback_fixture
pytestmark = pytest.mark.django_db
MONTH = date(2026, 10, 1)


@pytest.fixture
def enabled(settings):
    settings.CLARUS_ANALYTICS_ACTIVITY_ENABLED = True
    settings.CLARUS_ANALYTICS_THEMES_ENABLED = True
    settings.CLARUS_ANALYTICS_ISOLATED_TEST_MODE = True
    settings.CLARUS_ANALYTICS_DISCLOSURE_KEY = (
        "test-only-disclosure-key-32-characters-minimum"
    )
    settings.CLARUS_ANALYTICS_KEY_ID = "test-1"


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(analytics.timezone, "now", lambda: REPORT_NOW)


def scope(a, metric="messages", month=MONTH):
    return dict(institution_id=a.institution.pk, month=month, metric=metric)


def test_first_user_entire_history_empty_assistant_only_and_technical_failure(
    institution_env,
):
    a, b = institution_env
    start, end = monthly.bounds(MONTH)
    conversation(a)  # empty
    message(conversation(a), "assistant")
    old = conversation(a)
    message(old, "user", start - timedelta(microseconds=1))
    message(old, "user", NOW)
    message(conversation(a), "user", start)
    message(conversation(a), "user", end - timedelta(microseconds=1))
    message(conversation(a), "user", end)
    message(conversation(b), "user", NOW)
    # Exactly persisted records, including USER without a matching ASSISTANT.
    assert monthly.activity_counts(institution_id=a.institution.pk, month=MONTH) == {
        "conversations": 2,
        "total": 4,
        "assistant": 1,
        "fallback": 0,
    }


@pytest.mark.parametrize("channel", ["chat", "widget", "integration"])
def test_counts_channels_and_formal_fallback_denominator(institution_env, channel):
    a, b = institution_env
    conv = conversation(a, channel=channel)
    for _ in range(3):
        message(conv, "user")
    message(conv, "assistant", content=INSUFFICIENT_CONTEXT_ANSWER)
    message(
        conv,
        "assistant",
        content=INSUFFICIENT_CONTEXT_ANSWER,
        sources=[{"document_id": 1}],
    )
    message(conv, "assistant", content=INSUFFICIENT_CONTEXT_ANSWER + " ")
    message(conv, "assistant", content="Não sei")
    message(conversation(b), "assistant", content=INSUFFICIENT_CONTEXT_ANSWER)
    assert monthly.activity_counts(institution_id=a.institution.pk, month=MONTH) == {
        "conversations": 1,
        "total": 7,
        "assistant": 4,
        "fallback": 1,
    }


@pytest.mark.parametrize("value", [0, 1, 19, 20, 29])
def test_hard_count_minimum(enabled, institution_env, value):
    assert disclosure.count_band(value, **scope(institution_env[0])) == {
        "state": "insufficient_data"
    }


@pytest.mark.parametrize("boundary", [30, 100, 250, 500, 1000, 5000])
def test_all_band_boundaries_are_approximate_and_deterministic(
    enabled, institution_env, boundary
):
    a, _ = institution_env
    shift = disclosure.offset(**scope(a), radius=10)
    for raw in range(boundary - 11, boundary + 12):
        expected = {"state": "insufficient_data"}
        if raw >= 30 and raw + shift >= 30:
            code = next(c for n, c in reversed(disclosure.BANDS) if raw + shift >= n)
            expected = {"state": "band", "code": code, "approximate": True}
        assert disclosure.count_band(raw, **scope(a)) == expected
        assert disclosure.count_band(raw, **scope(a)) == expected
        assert set(expected) <= {"state", "code", "approximate"}


@pytest.mark.parametrize("denominator", [0, 1, 99, 100, 101, 10000])
@pytest.mark.parametrize("fraction", [0, 0.1, 0.15, 0.99, 1])
def test_rate_minimum_intervals_and_no_denominator(
    enabled, institution_env, denominator, fraction
):
    value = disclosure.fallback_interval(
        int(denominator * fraction),
        denominator,
        **scope(institution_env[0], "fallback"),
    )
    if denominator < 100:
        assert value == {"state": "insufficient_data"}
    else:
        assert value["state"] == "interval" and value["approximate"]
        assert value["lower_percent"] % 5 == 0
        assert value["upper_percent"] == value["lower_percent"] + 5
        assert value["upper_inclusive"] == (value["upper_percent"] == 100)
        assert "denominator" not in value and "rate" not in value


def test_secret_domain_separation_no_privacy_differential_claim(
    enabled, institution_env
):
    a, b = institution_env
    # PRF domain differs for tenants, months, metrics, policy/key revisions.
    domains = [
        scope(a),
        scope(b),
        scope(a, "conversations"),
        scope(a, month=date(2026, 11, 1)),
    ]
    assert len({disclosure.offset(**d, radius=10**9) for d in domains}) == 4


@pytest.mark.parametrize(
    "change",
    ["flag", "key", "test_mode", "wrong_settings_module", "production_database"],
)
def test_gates_are_fail_closed_even_with_flags(
    enabled, institution_env, settings, monkeypatch, change
):
    a, _ = institution_env
    if change == "flag":
        settings.CLARUS_ANALYTICS_ACTIVITY_ENABLED = False
        settings.CLARUS_ANALYTICS_THEMES_ENABLED = False
    elif change == "key":
        settings.CLARUS_ANALYTICS_DISCLOSURE_KEY = ""
    elif change == "test_mode":
        settings.CLARUS_ANALYTICS_ISOLATED_TEST_MODE = False
    elif change == "wrong_settings_module":
        monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings.production")
    else:
        from django.db import connection

        monkeypatch.setitem(connection.settings_dict, "NAME", "production")
    assert not disclosure.authorized("activity")
    assert disclosure.count_band(999, **scope(a)) == {"state": "withheld_by_policy"}
    assert (
        monthly.publish_month(
            institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
        )
        is None
    )
    assert not AnalyticsMonthlyPublication.objects.exists()


def test_monthly_publication_stable_feedback_live_and_revocation(
    enabled, institution_env, settings
):
    a, b = institution_env
    for _ in range(45):
        message(conversation(a), "user")
    row = feedback(a, ["positive"])[0]
    first = metrics(a.api)
    snapshot = AnalyticsMonthlyPublication.objects.get(institution=a.institution)
    assert first["publication"]["state"] == "published"
    for _ in range(120):
        message(conversation(a), "user")
        message(conversation(b), "assistant", content=INSUFFICIENT_CONTEXT_ANSWER)
    row.rating = "negative"
    row.save(update_fields=["rating", "updated_at"])
    second = metrics(a.api)
    assert first["utilization"] == second["utilization"]
    assert second["quality"]["feedback"]["negative"] == 1
    assert metrics(b.api)["quality"]["feedback"]["total"] == 0
    assert set(snapshot.payload) == {"utilization", "fallback", "knowledge"}
    assert not any(
        key in str(snapshot.payload)
        for key in ["denominator", "assistant_count", "user_count", "PRIVATE"]
    )
    settings.CLARUS_ANALYTICS_ACTIVITY_ENABLED = False
    settings.CLARUS_ANALYTICS_THEMES_ENABLED = False
    hidden = metrics(a.api)
    assert hidden["utilization"]["messages"] == {"state": "withheld_by_policy"}
    assert hidden["publication"] == {"state": "withheld_by_policy"}
    assert (
        AnalyticsMonthlyPublication.objects.get(pk=snapshot.pk).payload
        == snapshot.payload
    )


def test_eligibility_utc_seven_complete_days_and_calendar_list(
    enabled, institution_env, monkeypatch, settings
):
    a, b = institution_env
    settings.CLARUS_ANALYTICS_FIRST_MONTH = "2026-09"
    before = datetime(2026, 11, 7, 23, 59, 59, 999999, tzinfo=UTC)
    monkeypatch.setattr(analytics.timezone, "now", lambda: before)
    data = metrics(a.api, month="2026-10")
    assert data["publication"]["state"] == "not_consolidated"
    assert not AnalyticsMonthlyPublication.objects.exists()
    assert data["available_months"] == ["2026-09"]
    assert metrics(a.api)["month"] == "2026-09"
    at = datetime(2026, 11, 8, tzinfo=UTC)
    monkeypatch.setattr(analytics.timezone, "now", lambda: at)
    data = metrics(a.api)
    assert data["month"] == "2026-10"
    assert (
        data["available_months"]
        == metrics(b.api)["available_months"]
        == ["2026-10", "2026-09"]
    )
    assert monthly.bounds(date(2024, 2, 1))[1] == datetime(2024, 3, 1, tzinfo=UTC)
    assert monthly.next_month(date(2026, 12, 1)) == date(2027, 1, 1)


def test_policy_change_requires_new_definition_no_overwrite(
    enabled, institution_env, settings
):
    a, _ = institution_env
    first = metrics(a.api)
    settings.CLARUS_ANALYTICS_COUNT_JITTER = 11
    after = metrics(a.api)
    assert after["publication"]["state"] == "withheld_by_policy"
    assert after["policy_version"] != first["policy_version"]
    assert AnalyticsMonthlyPublication.objects.count() == 1


def test_operational_failure_is_503_without_partial_payload(
    enabled, institution_env, monkeypatch
):
    a, _ = institution_env

    def fail(**kwargs):
        raise OperationalError("PRIVATE database details")

    monkeypatch.setattr(monthly, "protected_knowledge", fail)
    response = a.api.get("/api/institution/analytics/")
    assert response.status_code == 503 and "PRIVATE" not in str(response.data)
    assert not AnalyticsMonthlyPublication.objects.exists()


@pytest.mark.parametrize("place", ["root", "metric", "theme", "interval"])
def test_serializer_rejects_raw_values_and_malformed_disclosures(place):
    data = monthly.withheld_payload()
    if place == "root":
        data["raw"] = 312345
    if place == "metric":
        data["utilization"]["messages"]["count"] = 312345
    if place == "theme":
        data["knowledge"]["themes"] = [
            {"category": "deadlines", "state": "recurring", "count": 23}
        ]
    if place == "interval":
        data["fallback"] = {
            "state": "interval",
            "lower_percent": 11,
            "upper_percent": 16,
            "upper_inclusive": False,
            "approximate": True,
        }
    with pytest.raises(ValueError):
        analytics.validate_public_payload(data)


def test_command_has_no_force_switch_and_cannot_publish_with_gate_closed(
    institution_env,
):
    call_command("analytics_monthly", month="2026-10", stdout=StringIO())
    assert not AnalyticsMonthlyPublication.objects.exists()
    with pytest.raises(TypeError):
        call_command("analytics_monthly", force=True, stdout=StringIO())


def test_adversarial_controlled_accounts_bands_limit_subtraction_but_do_not_eliminate_it(
    enabled, institution_env
):
    a, _ = institution_env
    owner = User.objects.create_user(
        "controlled@example.com", institution=a.institution, role="member"
    )
    for _ in range(45):
        conv = Conversation.objects.create(
            institution=a.institution, assistant=a.assistant, user=owner
        )
        message(conv, "user")
    data = metrics(a.api)
    assert data["utilization"]["conversations_started"]["state"] == "band"
    assert "count" not in data["utilization"]["conversations_started"]
    # Residual: knowing the offset/own contributions still permits a transition
    # attack in a different, unfrozen data set. HMAC moves, never removes boundaries.
    shift = disclosure.offset(**scope(a), radius=10)
    left, right = 100 - shift - 1, 100 - shift
    assert disclosure.count_band(left, **scope(a))["code"] == "30_99"
    assert disclosure.count_band(right, **scope(a))["code"] == "100_249"
    # Hard suppression threshold leaks an eligibility predicate too.
    assert (
        disclosure.fallback_interval(0, 99, **scope(a, "fallback"))["state"]
        == "insufficient_data"
    )
    assert (
        disclosure.fallback_interval(0, 100, **scope(a, "fallback"))["state"]
        == "interval"
    )
    for _ in range(70):
        message(conv, "user")
    assert metrics(a.api) == data  # Frozen snapshots stop adaptive same-month probes.


def test_adversarial_combined_metrics_consecutive_months_and_feedback_residual(
    enabled, institution_env, settings
):
    a, _ = institution_env
    settings.CLARUS_ANALYTICS_FIRST_MONTH = "2026-09"
    for month in [date(2026, 9, 1), MONTH]:
        conv = conversation(a)
        for _ in range(100):
            message(
                conv, "user", datetime.combine(month, datetime.min.time(), tzinfo=UTC)
            )
            message(
                conv,
                "assistant",
                datetime.combine(month, datetime.min.time(), tzinfo=UTC),
                content=INSUFFICIENT_CONTEXT_ANSWER,
            )
    reports = [metrics(a.api, month=m) for m in ["2026-09", "2026-10"]]
    for report in reports:
        assert set(report["utilization"]["messages"]) == {
            "state",
            "code",
            "approximate",
        }
        assert "denominator" not in report["quality"]["fallback"]
    row = feedback(a, ["positive"])[0]
    report = a.api.get("/api/feedback/").json()
    # Verified pre-existing D10 exposure: BK-017 is authorized but sequential
    # message identifiers compose with other endpoints. This is NOT mitigated by bands.
    assert report["results"][0]["message"] == row.message_id
    assert isinstance(report["results"][0]["message"], int)


def test_corrupt_stored_payload_is_not_serialized(enabled, institution_env):
    a, _ = institution_env
    metrics(a.api)
    snapshot = AnalyticsMonthlyPublication.objects.get(institution=a.institution)
    data = snapshot.payload
    data["utilization"]["messages"]["raw"] = 987654321
    AnalyticsMonthlyPublication.objects.filter(pk=snapshot.pk).update(payload=data)
    response = a.api.get("/api/institution/analytics/")
    assert response.status_code == 503
    assert "987654321" not in str(response.data)


def test_member_cannot_create_publications_even_in_isolated_mode(
    enabled, institution_env
):
    a, _ = institution_env
    assert a.member_api.get("/api/institution/analytics/").status_code == 403
    assert not AnalyticsMonthlyPublication.objects.exists()


def test_independent_theme_gate_does_not_compute_activity(
    approved_themes, institution_env, settings, monkeypatch
):
    a, _ = institution_env
    settings.CLARUS_ANALYTICS_ACTIVITY_ENABLED = False

    def forbidden(**kwargs):
        raise AssertionError("Activity was computed with its gate closed")

    monkeypatch.setattr(monthly, "activity_counts", forbidden)
    result = metrics(a.api)
    assert result["publication"]["state"] == "published"
    assert result["utilization"]["messages"] == {"state": "withheld_by_policy"}
    assert result["quality"]["fallback"] == {"state": "withheld_by_policy"}
    assert AnalyticsMonthlyPublication.objects.count() == 1


def test_activity_publication_never_retroactively_adds_themes(
    enabled, institution_env, settings
):
    a, _ = institution_env
    settings.CLARUS_ANALYTICS_THEMES_ENABLED = False
    first = metrics(a.api)
    assert first["knowledge"]["state"] == "withheld_by_policy"
    settings.CLARUS_ANALYTICS_THEMES_ENABLED = True
    second = metrics(a.api)
    assert second["knowledge"] == first["knowledge"]
    assert second["publication"] == first["publication"]
    assert AnalyticsMonthlyPublication.objects.count() == 1


def test_valid_channel_tokens_cannot_access_analytics_even_with_test_gate_open(
    enabled, feedback_env
):
    e = feedback_env
    assert e.widget_session.expires_at > REPORT_NOW
    assert e.session.expires_at > REPORT_NOW
    for client in (e.widget_client, e.integration_client):
        response = client.get("/api/institution/analytics/", {"month": "2026-10"})
        assert response.status_code == 401
        assert response["Cache-Control"] == "private, no-store"
    assert not AnalyticsMonthlyPublication.objects.exists()
    e.rag.assert_not_called()
