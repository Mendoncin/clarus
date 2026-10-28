from importlib import reload

import pytest
from django.urls import Resolver404, clear_url_caches, resolve
from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema
from rest_framework.test import APIClient


def test_schema_contract():
    schema = SchemaGenerator().get_schema(request=None, public=True)
    validate_schema(schema)
    paths = schema["paths"]
    collection = paths["/api/conversations/"]
    assert set(collection) == {"get", "post"}
    assert set(paths["/api/conversations/{id}/"]) == {"get"}
    messages = paths["/api/conversations/{id}/messages/"]
    assert set(messages) == {"get", "post"}
    assert "MessageCreateRequest" in str(messages["post"]["requestBody"])
    assert "Turn" in str(messages["post"]["responses"]["201"])
    assert "PaginatedMessageList" in str(messages["get"]["responses"]["200"])
    assert "ConversationCreateRequest" in str(collection["post"]["requestBody"])
    components = schema["components"]["schemas"]
    assert set(components["MessageCreateRequest"]["properties"]) == {"content"}
    assert (
        components["MessageCreateRequest"]["properties"]["content"]["maxLength"] == 4000
    )
    assert "chunk_ids" not in components["Source"]["properties"]
    security = schema["components"]["securitySchemes"]["tokenAuth"]
    assert security["type"] == "apiKey" and security["name"] == "Authorization"
    assert "Token" in security["description"]
    for resource in ["assistants", "documents", "conversations"]:
        assert "Paginated" in str(paths[f"/api/{resource}/"]["get"]["responses"]["200"])
    files = paths["/api/documents/{id}/file/"]
    assert "multipart/form-data" in files["post"]["requestBody"]["content"]
    assert (
        files["get"]["responses"]["200"]["content"]["application/octet-stream"][
            "schema"
        ]["format"]
        == "binary"
    )
    assert "204" in files["delete"]["responses"]
    assert "202" in paths["/api/documents/{id}/process/"]["post"]["responses"]
    assert "/api/auth/token/" in paths and "/api/me/" in paths


def test_docs_route_gating(settings):
    import config.urls

    try:
        for enabled in [False, True]:
            settings.API_DOCS_ENABLED = enabled
            reload(config.urls)
            clear_url_caches()
            for path in ["/api/schema/", "/api/docs/"]:
                if enabled:
                    assert resolve(path)
                    assert APIClient().get(path).status_code == 200
                else:
                    with pytest.raises(Resolver404):
                        resolve(path)
    finally:
        settings.API_DOCS_ENABLED = True
        reload(config.urls)
        clear_url_caches()
