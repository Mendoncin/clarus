import pytest
from apps.institutions.cohort_api import InstitutionCohortAnalyticsSerializer
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from .test_institution_analytics import REPORT_NOW
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
pytestmark = pytest.mark.django_db
URL = "/api/institution/analytics/cohorts/"


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    from django.utils import timezone

    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)


def test_disabled_v5_contract_preserves_authorized_feedback_only(institution_env):
    a, _ = institution_env
    with CaptureQueriesContext(connection) as queries:
        response = a.api.get(URL, {"month": "2026-10"})
    assert response.status_code == 200
    data = response.data
    assert data["definitions_version"] == 5
    assert data["cohort_month"] == "2026-10" and data["quarter"] == "2026-Q4"
    assert data["utilization"] == {
        "conversations_started": {"state": "withheld_by_policy"},
        "question_intensity": {"state": "withheld_by_policy"},
    }
    assert data["conversation_fallback"] == {"state": "withheld_by_policy"}
    assert data["knowledge_gaps"]["themes"] == []
    assert data["feedback_semantics"] == "current_state_by_created_at"
    assert not any(
        q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        for q in queries
    )
    assert not any(
        word in str(data)
        for word in (
            "protected_cells",
            "profile_digest",
            "sources",
            "content",
            "question_text",
            "denominator",
        )
    )
    serializer = InstitutionCohortAnalyticsSerializer(data=data)
    assert serializer.is_valid(), serializer.errors


@pytest.mark.parametrize(
    "query",
    [
        {"assistant": "1"},
        {"period": "30d"},
        {"month": "2026-10", "epsilon": "1"},
        {"month": "bad"},
        {"month": "2026-13"},
        {"month": "2026-11"},
    ],
)
def test_v5_fixed_period_query_validation(institution_env, query):
    assert institution_env[0].api.get(URL, query).status_code == 400


def test_v5_permissions_and_methods(institution_env):
    a, _ = institution_env
    assert APIClient().get(URL).status_code == 401
    assert a.member_api.get(URL).status_code == 403
    assert a.api.post(URL, {}, format="json").status_code == 405
    assert a.api.get(URL + "?month=2026-10&month=2026-09").status_code == 400


def test_v5_openapi_contract_is_separate_and_explicit(tmp_path):
    import yaml

    output = tmp_path / "schema.yaml"
    call_command(
        "spectacular", file=str(output), validate=True, fail_on_warn=True, verbosity=0
    )
    schema = yaml.safe_load(output.read_text())
    operation = schema["paths"][URL]["get"]
    assert "first-USER" in operation["description"]
    assert {"200", "400", "401", "403", "404", "429", "503"} <= set(
        operation["responses"]
    )
    components = schema["components"]["schemas"]
    fields = components["InstitutionCohortAnalytics"]["properties"]
    assert fields["definitions_version"]["maximum"] == 5
    assert "conversation_fallback" in fields
    assert "messages" not in components["CohortUtilization"]["properties"]
    assert (
        components["InstitutionAnalytics"]["properties"]["definitions_version"][
            "maximum"
        ]
        == 4
    )


def test_openapi_coverage_scope_dependency(tmp_path):
    import yaml

    output = tmp_path / "schema.yaml"
    call_command(
        "spectacular", file=str(output), validate=True, fail_on_warn=True, verbosity=0
    )
    components = yaml.safe_load(output.read_text())["components"]["schemas"]
    for name in ("CohortVolume", "CohortFallback"):
        options = components[name]["allOf"][0]["oneOf"]
        assert options == [
            {"not": {"required": ["coverage_percent"]}},
            {"required": ["coverage_percent", "coverage_scope"]},
        ]


def test_internal_invalid_coverage_is_generic_unavailable(institution_env, monkeypatch):
    from apps.institutions import cohort_api

    original = cohort_api.report

    def invalid(**kwargs):
        data = original(**kwargs)
        data["conversation_fallback"] = {
            "state": "interval",
            "lower_bp": 0,
            "upper_bp": 10000,
            "coverage_percent": 95,
        }
        return data

    monkeypatch.setattr(cohort_api, "report", invalid)
    response = institution_env[0].api.get(URL, {"month": "2026-10"})
    assert response.status_code == 503
    assert "coverage_scope" not in str(response.data)
