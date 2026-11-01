from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema


def test_institution_schema_precise_inputs_outputs_and_no_manual_token_endpoint():
    schema = SchemaGenerator().get_schema(request=None, public=True)
    validate_schema(schema)
    paths, components = schema["paths"], schema["components"]["schemas"]
    assert set(paths["/api/institution/users/"]) == {"get", "post"}
    assert set(paths["/api/institution/users/{id}/"]) == {"get", "patch"}
    assert set(paths["/api/institution/users/{id}/invite/"]) == {"post"}
    assert not any("access-link" in path for path in paths)
    assert set(components["InstitutionUserCreateRequest"]["properties"]) == {
        "email",
        "first_name",
        "last_name",
        "role",
    }
    assert set(components["PatchedInstitutionUserUpdateRequest"]["properties"]) == {
        "first_name",
        "last_name",
        "role",
        "is_active",
    }
    assert set(components["InstitutionUser"]["properties"]) == {
        "id",
        "email",
        "first_name",
        "last_name",
        "role",
        "is_active",
        "last_login",
        "date_joined",
    }
    assert set(components["InvitationResult"]["properties"]) == {"status", "detail"}
    assert set(components["Activity"]["properties"]) == {
        "policy",
        "window_start",
        "window_end",
        "chat",
        "widget",
        "integration",
    }
    assert "oneOf" in components["AssistantRead"]
    assert "system_prompt" not in components["MemberAssistant"]["properties"]
    assert "system_prompt" in components["Assistant"]["properties"]
    assert paths["/api/institution/summary/"]["get"]["security"] == [
        {"tokenAuth": []},
        {"cookieAuth": []},
    ]
