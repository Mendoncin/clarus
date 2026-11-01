"""All three write contracts retain their exact channel security schemes."""

from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema


def test_feedback_schema_contract():
    schema = SchemaGenerator().get_schema(request=None, public=True)
    validate_schema(schema)
    paths = schema["paths"]
    for path, security, statuses in (
        (
            "/api/conversations/{id}/messages/{message_id}/feedback/",
            [{"tokenAuth": []}, {"cookieAuth": []}],
            {"200", "201", "400", "401", "403", "404", "429"},
        ),
        (
            "/api/widget/{public_id}/messages/{message_id}/feedback/",
            [{"widgetAuth": []}],
            {"200", "201", "400", "401", "404", "429"},
        ),
        (
            "/api/integration/conversations/{id}/messages/{message_id}/feedback/",
            [{"integrationSessionAuth": []}],
            {"200", "201", "400", "401", "404", "429"},
        ),
    ):
        assert set(paths[path]) == {"put"}
        operation = paths[path]["put"]
        assert operation["security"] == security
        assert set(operation["responses"]) == statuses
        request = operation["requestBody"]["content"]["application/json"]["schema"]
        assert request["additionalProperties"] is False
        assert request["required"] == ["rating"]
        assert set(request["properties"]) == {"rating", "comment"}
        assert request["properties"]["rating"]["enum"] == ["positive", "negative"]
    components = schema["components"]["schemas"]
    for name in ("Message", "WidgetMessage", "IntegrationMessage"):
        field = components[name]["properties"]["feedback"]
        assert field["readOnly"] is True
        assert field["nullable"] is True
    assert set(components["FeedbackState"]["properties"]) == {
        "rating",
        "comment",
        "updated_at",
    }
    assert set(components["Feedback"]["properties"]) == {
        "rating",
        "comment",
        "created_at",
        "updated_at",
    }
    assert set(components["FeedbackReport"]["properties"]) == {
        "id",
        "rating",
        "comment",
        "created_at",
        "updated_at",
        "assistant",
        "channel",
        "message",
    }
    for path in ("/api/feedback/", "/api/feedback/{id}/"):
        assert set(paths[path]) == {"get"}
        assert paths[path]["get"]["security"] == [{"tokenAuth": []}, {"cookieAuth": []}]
        assert {"400", "401", "403", "404", "429"} <= set(
            paths[path]["get"]["responses"]
        )
    assert {p["name"] for p in paths["/api/feedback/"]["get"]["parameters"]} == {
        "assistant",
        "rating",
        "page",
        "page_size",
    }
    assert set(paths["/api/conversations/{id}/"]) == {"get"}
    for name in ("MessageCreateRequest", "WidgetQuestionRequest"):
        assert set(components[name]["properties"]) == {"content"}


def test_administrative_feedback_404_describes_actual_resource_or_pagination():
    schema = SchemaGenerator().get_schema(request=None, public=True)
    paths = schema["paths"]
    listing = paths["/api/feedback/"]["get"]
    detail = paths["/api/feedback/{id}/"]["get"]
    assert (
        listing["responses"]["404"]["description"]
        == "Requested pagination page does not exist."
    )
    assert (
        detail["responses"]["404"]["description"]
        == "Missing or inaccessible Feedback record."
    )
    assert (
        listing["security"]
        == detail["security"]
        == [{"tokenAuth": []}, {"cookieAuth": []}]
    )
    assert {"400", "401", "403", "429"} <= set(listing["responses"])
    validate_schema(schema)
