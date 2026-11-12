from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema


def test_integration_schema_contract_and_channel_security():
    schema = SchemaGenerator().get_schema(request=None, public=True)
    validate_schema(schema)
    paths = schema["paths"]
    security = schema["components"]["securitySchemes"]
    assert set(security) == {
        "tokenAuth",
        "cookieAuth",
        "widgetAuth",
        "integrationAuth",
        "integrationSessionAuth",
    }
    assert security["integrationAuth"]["name"] == "Authorization"
    assert "Integration <key_id>.<secret>" in security["integrationAuth"]["description"]
    assert (
        "IntegrationSession <token>"
        in security["integrationSessionAuth"]["description"]
    )
    for path in (
        "/api/v2/integration/conversations/",
        "/api/v2/integration/conversations/{id}/messages/",
    ):
        assert set(paths[path]) == {"get", "post"}
        assert "Paginated" in str(paths[path]["get"]["responses"]["200"])
        for op in paths[path].values():
            assert op["security"] == [{"integrationSessionAuth": []}]
    exchange = paths["/api/v2/integration/sessions/"]["post"]
    assert exchange["security"] == [{"integrationAuth": []}]
    body = exchange["requestBody"]["content"]["application/json"]["schema"]
    assert body["additionalProperties"] is False
    assert set(body["properties"]) == {"external_user_id", "metadata"}
    assert body["properties"]["external_user_id"]["maxLength"] == 128
    assert body["properties"]["metadata"]["additionalProperties"] is False
    assert set(body["properties"]["metadata"]["properties"]) == {"unit", "department"}
    for path in (
        "/api/integrations/",
        "/api/integrations/{id}/",
        "/api/integrations/{id}/credentials/",
        "/api/integrations/{id}/credentials/{key_id}/revoke/",
    ):
        for op in paths[path].values():
            assert op["security"] == [{"tokenAuth": []}, {"cookieAuth": []}]
    assert set(paths["/api/integrations/{id}/"]) == {"get", "patch"}
    components = schema["components"]["schemas"]
    assert set(components["IntegrationSource"]["properties"]) == {"document_name"}
    assert set(components["UUIDIntegrationConversation"]["properties"]) == {
        "id",
        "created_at",
        "updated_at",
    }
    assert set(components["Credential"]["properties"]) == {
        "key_id",
        "created_at",
        "revoked_at",
    }
    assert paths["/api/conversations/"]["get"]["security"] == [
        {"tokenAuth": []},
        {"cookieAuth": []},
    ]
    assert paths["/api/widget/{public_id}/messages/"]["post"]["security"] == [
        {"widgetAuth": []}
    ]
    assert set(paths["/api/v2/integration/conversations/"]["post"]["responses"]) == {
        "201",
        "400",
        "401",
        "404",
        "429",
    }
    assert {"201", "400", "401", "404", "429", "502", "503"} == set(
        paths["/api/v2/integration/conversations/{id}/messages/"]["post"]["responses"]
    )

    create = paths["/api/integrations/"]["post"]["requestBody"]["content"][
        "application/json"
    ]["schema"]
    patch = paths["/api/integrations/{id}/"]["patch"]["requestBody"]["content"][
        "application/json"
    ]["schema"]
    assert (
        create["additionalProperties"] is False
        and patch["additionalProperties"] is False
    )
    assert set(create["properties"]) == {
        "name",
        "assistant",
        "is_active",
        "allowed_origins",
    }
    assert set(patch["properties"]) == {"name", "is_active", "allowed_origins"}

    assert (
        "integration_credential_invalid" in exchange["responses"]["401"]["description"]
    )
    assert (
        "integration_session_invalid"
        in paths["/api/v2/integration/conversations/"]["get"]["responses"]["401"][
            "description"
        ]
    )
    assert (
        "User" in paths["/api/integrations/"]["get"]["responses"]["401"]["description"]
    )

    conversation_post = paths["/api/v2/integration/conversations/"]["post"]
    message_post = paths["/api/v2/integration/conversations/{id}/messages/"]["post"]
    assert "10/hour" in conversation_post["description"]
    assert "30/day" in conversation_post["description"]
    assert "60/min" in message_post["description"]
    assert "180/min" in message_post["description"]
    assert "404 without admitted-message hits" in message_post["description"]
    assert (
        "429" in conversation_post["responses"] and "429" in message_post["responses"]
    )
