"""v4 documents protected states; operational BK-018 remains unchanged."""

from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema


def test_analytics_openapi_exact_scope_filters_responses_and_authentication():
    schema = SchemaGenerator().get_schema(request=None, public=True)
    validate_schema(schema)
    operation = schema["paths"]["/api/institution/analytics/"]["get"]
    assert operation["security"] == [{"tokenAuth": []}, {"cookieAuth": []}]
    assert set(operation["responses"]) == {
        "200",
        "400",
        "401",
        "403",
        "404",
        "429",
        "503",
    }
    assert [p["name"] for p in operation["parameters"]] == ["month"]
    components = schema["components"]["schemas"]
    assert set(components["InstitutionAnalytics"]["properties"]) == {
        "definitions_version",
        "policy_version",
        "month",
        "available_months",
        "publication",
        "utilization",
        "quality",
        "knowledge",
    }
    assert (
        components["InstitutionAnalytics"]["properties"]["definitions_version"][
            "maximum"
        ]
        == 4
    )
    assert set(components["AnalyticsUtilization"]["properties"]) == {
        "conversations_started",
        "messages",
    }
    assert set(components["AnalyticsFeedback"]["properties"]) == {
        "positive",
        "negative",
        "total",
        "positive_rate",
        "negative_rate",
    }
    assert set(components["InstitutionSummary"]["properties"]) == {
        "assistants",
        "documents",
        "integrations",
        "feedback_30_days",
        "attention",
        "stuck_after_minutes",
    }
    assert not {"count", "denominator", "raw", "user_id", "conversation_id"} & set(
        components["Disclosure"]["properties"]
    )
