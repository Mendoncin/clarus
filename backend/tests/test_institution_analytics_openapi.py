"""Only approved exact aggregates, never record-level data, appear in API v2."""

from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema


def test_analytics_openapi_exact_scope_filters_responses_and_authentication():
    schema = SchemaGenerator().get_schema(request=None, public=True)
    validate_schema(schema)
    path = schema["paths"]["/api/institution/analytics/"]
    assert set(path) == {"get"}
    operation = path["get"]
    assert operation["security"] == [{"tokenAuth": []}, {"cookieAuth": []}]
    assert set(operation["responses"]) == {"200", "400", "401", "403", "404", "429"}
    params = {param["name"]: param for param in operation["parameters"]}
    assert set(params) == {"period", "start", "end", "assistant"}
    assert set(params["period"]["schema"]["enum"]) == {"7d", "30d", "90d"}
    assert (
        params["start"]["schema"]["format"]
        == params["end"]["schema"]["format"]
        == "date"
    )
    components = schema["components"]["schemas"]
    expected = {
        "InstitutionAnalytics": {
            "definitions_version",
            "window",
            "scope",
            "conversations",
            "messages",
            "feedback",
            "knowledge",
        },
        "AnalyticsWindow": {"start", "end_exclusive", "timezone"},
        "AnalyticsScope": {"assistant_id"},
        "AnalyticsConversations": {"started"},
        "AnalyticsMessages": {"total", "user", "assistant"},
        "AnalyticsKnowledge": {
            "fallback_count",
            "fallback_rate",
            "insufficient_context_count",
        },
        "AnalyticsFeedback": {
            "positive",
            "negative",
            "total",
            "positive_rate",
            "negative_rate",
        },
    }
    for name, fields in expected.items():
        assert set(components[name]["properties"]) == fields
    for name in ("positive_rate", "negative_rate"):
        field = components["AnalyticsFeedback"]["properties"][name]
        assert field["type"] == "number" and field["nullable"]
        assert field["minimum"] == 0 and field["maximum"] == 1
    assert (
        components["InstitutionAnalytics"]["properties"]["definitions_version"][
            "minimum"
        ]
        == 2
    )
    assert (
        components["InstitutionAnalytics"]["properties"]["definitions_version"][
            "maximum"
        ]
        == 2
    )
    assert components["AnalyticsKnowledge"]["properties"]["fallback_rate"]["nullable"]
    assert components["AnalyticsScope"]["properties"]["assistant_id"]["nullable"]
    # The independently approved operational summary contract stays untouched.
    assert set(components["InstitutionSummary"]["properties"]) == {
        "assistants",
        "documents",
        "integrations",
        "feedback_30_days",
        "attention",
        "stuck_after_minutes",
    }
