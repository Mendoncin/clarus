from types import SimpleNamespace

import pytest
from apps.accounts.models import User
from apps.assistants.models import Assistant
from apps.assistants.serializers import AssistantSerializer
from apps.institutions.models import Institution
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db
URL = "/api/assistants/"


def authenticated_client(user):
    client = APIClient()
    token = Token.objects.create(user=user)
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
    return client


@pytest.fixture
def tenants():
    contexts = []
    for slug in ["a", "b"]:
        institution = Institution.objects.create(name=slug.upper(), slug=slug)
        admin = User.objects.create_user(
            f"admin-{slug}@example.com", institution=institution, role="admin"
        )
        member = User.objects.create_user(
            f"member-{slug}@example.com", institution=institution, role="member"
        )
        assistants = [
            Assistant.objects.create(
                institution=institution, name=name, is_active=active
            )
            for name, active in [("Z helper", True), ("A helper", False)]
        ]
        contexts.append(
            SimpleNamespace(
                institution=institution,
                admin=admin,
                member=member,
                assistants=assistants,
                api=authenticated_client(admin),
                member_api=authenticated_client(member),
            )
        )
    return contexts


def detail(assistant):
    return f"{URL}{assistant.pk}/"


@pytest.mark.parametrize("role", ["admin", "member"])
def test_scoped_lists_and_retrieval_for_both_institutions(tenants, role):
    for tenant in tenants:
        api = tenant.api if role == "admin" else tenant.member_api
        response = api.get(URL)
        assert response.status_code == 200
        assert [item["id"] for item in response.json()["results"]] == [
            item.pk for item in tenant.assistants
        ]
        for assistant in tenant.assistants:
            response = api.get(detail(assistant))
            assert response.status_code == 200
            expected = {
                "id": assistant.pk,
                "public_id": str(assistant.public_id),
                "widget_enabled": False,
                "widget_allowed_origins": [],
                "widget_primary_color": "",
                "widget_greeting": "",
                "name": assistant.name,
                "description": "",
                "is_active": assistant.is_active,
                "system_prompt": "",
                "created_at": assistant.created_at.isoformat().replace("+00:00", "Z"),
                "updated_at": assistant.updated_at.isoformat().replace("+00:00", "Z"),
            }
            if role == "member":
                for field in (
                    "system_prompt",
                    "widget_enabled",
                    "widget_allowed_origins",
                    "widget_primary_color",
                    "widget_greeting",
                ):
                    expected.pop(field)
            assert response.json() == expected


def test_create_persists_configuration_with_trusted_ownership(tenants):
    a, b = tenants
    foreign_before = list(Assistant.objects.filter(institution=b.institution).values())
    payload = {
        "name": "New helper",
        "description": "Description",
        "is_active": True,
        "system_prompt": "First line\nSecond line",
        "institution": b.institution.pk,
        "institution_id": b.institution.pk,
        "id": 999999,
        "created_at": "2000-01-01T00:00:00Z",
        "updated_at": "2000-01-01T00:00:00Z",
    }
    response = a.api.post(URL, payload, format="json")
    assert response.status_code == 201
    assistant = Assistant.objects.get(pk=response.json()["id"])
    assert assistant.institution == a.institution
    for field in ["name", "description", "is_active", "system_prompt"]:
        assert getattr(assistant, field) == payload[field]
    assert assistant.pk != payload["id"]
    assert assistant.created_at.year != 2000 and assistant.updated_at.year != 2000
    assert "institution" not in response.json()
    assert "institution" not in AssistantSerializer().fields
    assert (
        list(Assistant.objects.filter(institution=b.institution).values())
        == foreign_before
    )


def test_minimal_active_creation_allows_empty_prompt(tenants):
    response = tenants[0].api.post(URL, {"name": "Minimal"}, format="json")
    assert response.status_code == 201
    assistant = Assistant.objects.get(pk=response.json()["id"])
    assert (
        assistant.is_active and assistant.system_prompt == assistant.description == ""
    )


@pytest.mark.parametrize("method", ["post", "patch"])
def test_prompt_whitespace_round_trips_while_name_is_trimmed(tenants, method):
    a, _ = tenants
    prompt = "  Instructions:\n    Preserve indentation.  \n\n\tFinal line.  \n  "
    url = URL if method == "post" else detail(a.assistants[0])
    response = getattr(a.api, method)(
        url, {"name": "  Helper  ", "system_prompt": prompt}, format="json"
    )
    assert response.status_code == (201 if method == "post" else 200)
    assistant = Assistant.objects.get(pk=response.json()["id"])
    assert assistant.system_prompt == prompt
    assert assistant.name == "Helper"
    assert response.json()["system_prompt"] == prompt
    assert a.api.get(detail(assistant)).json()["system_prompt"] == prompt


@pytest.mark.parametrize("role", ["admin", "member"])
def test_detail_head_is_tenant_scoped(tenants, role):
    a, b = tenants
    api = a.api if role == "admin" else a.member_api
    for assistant, expected in [(a.assistants[0], 200), (b.assistants[0], 404)]:
        response = api.head(detail(assistant))
        assert response.status_code == expected
        assert response.content == b""


@pytest.mark.parametrize("role", ["admin", "member"])
def test_detail_options_exposes_only_generic_metadata(tenants, role):
    a, b = tenants
    api = a.api if role == "admin" else a.member_api
    responses = [
        api.options(url)
        for url in [detail(a.assistants[0]), detail(b.assistants[0]), f"{URL}999999/"]
    ]
    # DRF OPTIONS describes the endpoint, not an object or its existence.
    for response in responses:
        assert response.status_code == 200
        assert set(response.json()) == {"name", "description", "renders", "parses"}
        assert response.json() == responses[0].json()


@pytest.mark.parametrize("method", ["head", "options"])
def test_detail_metadata_methods_require_authentication_and_active_context(
    tenants, method
):
    a, b = tenants
    anonymous = APIClient()
    for assistant in [a.assistants[0], b.assistants[0]]:
        assert getattr(anonymous, method)(detail(assistant)).status_code == 401
    Institution.objects.filter(pk=a.institution.pk).update(is_active=False)
    for assistant in [a.assistants[0], b.assistants[0]]:
        assert getattr(a.api, method)(detail(assistant)).status_code == 403


@pytest.mark.parametrize("payload", [{}, {"name": ""}, {"name": "x" * 256}])
def test_create_requires_valid_name(tenants, payload):
    before = Assistant.objects.count()
    assert tenants[0].api.post(URL, payload, format="json").status_code == 400
    assert Assistant.objects.count() == before


def test_patch_configuration_and_reactivation_without_transfer(tenants):
    a, b = tenants
    assistant = a.assistants[0]
    created_at, updated_at = assistant.created_at, assistant.updated_at
    payload = {
        "name": "Renamed",
        "description": "Updated description",
        "system_prompt": "Updated\nInstructions",
        "is_active": False,
        "institution": b.institution.pk,
        "institution_id": b.institution.pk,
        "id": b.assistants[0].pk,
        "created_at": "2000-01-01T00:00:00Z",
        "updated_at": "2000-01-01T00:00:00Z",
    }
    assert a.api.patch(detail(assistant), payload, format="json").status_code == 200
    assistant.refresh_from_db()
    for field in ["name", "description", "system_prompt", "is_active"]:
        assert getattr(assistant, field) == payload[field]
    assert assistant.institution == a.institution
    assert assistant.created_at == created_at and assistant.updated_at > updated_at
    assert a.api.get(detail(assistant)).status_code == 200
    assert (
        a.api.patch(
            detail(assistant), {"is_active": True, "system_prompt": ""}, format="json"
        ).status_code
        == 200
    )
    assistant.refresh_from_db()
    assert assistant.is_active and assistant.system_prompt == ""


def test_admin_delete_physically_removes_only_target(tenants):
    a, _ = tenants
    target = a.assistants[0]
    others = list(Assistant.objects.exclude(pk=target.pk).order_by("id").values())
    response = a.api.delete(detail(target))
    assert response.status_code == 204 and response.content == b""
    assert not Assistant.objects.filter(pk=target.pk).exists()
    assert list(Assistant.objects.order_by("id").values()) == others


@pytest.mark.parametrize("method", ["get", "patch", "delete"])
@pytest.mark.parametrize("role", ["admin", "member"])
def test_foreign_access_is_scoped_and_preserves_all_fields(tenants, method, role):
    a, b = tenants
    api = a.api if role == "admin" else a.member_api
    before = list(Assistant.objects.order_by("id").values())
    response = getattr(api, method)(
        detail(b.assistants[0]), {"name": "Attack"}, format="json"
    )
    assert response.status_code == (
        403 if role == "member" and method != "get" else 404
    )
    assert list(Assistant.objects.order_by("id").values()) == before


@pytest.mark.parametrize("method", ["get", "patch", "delete"])
def test_nonexistent_object_is_404_for_admin(tenants, method):
    response = getattr(tenants[0].api, method)(
        f"{URL}999999/", {"name": "Missing"}, format="json"
    )
    assert response.status_code == 404


@pytest.mark.parametrize("method", ["patch", "delete"])
@pytest.mark.parametrize("target", ["own", "foreign", "missing"])
def test_member_write_denied_before_object_lookup(tenants, method, target):
    a, b = tenants
    url = {
        "own": detail(a.assistants[0]),
        "foreign": detail(b.assistants[0]),
        "missing": f"{URL}999999/",
    }[target]
    before = list(Assistant.objects.order_by("id").values())
    assert (
        getattr(a.member_api, method)(
            url, {"name": "Attack"}, format="json"
        ).status_code
        == 403
    )
    assert list(Assistant.objects.order_by("id").values()) == before


def test_member_cannot_create(tenants):
    before = Assistant.objects.count()
    assert tenants[0].member_api.post(URL, {"name": "Denied"}).status_code == 403
    assert Assistant.objects.count() == before


def test_put_is_unsupported(tenants):
    a, _ = tenants
    before = list(Assistant.objects.values())
    assert (
        a.api.put(
            detail(a.assistants[0]), {"name": "Replacement"}, format="json"
        ).status_code
        == 405
    )
    assert list(Assistant.objects.values()) == before


@pytest.mark.parametrize("token", [None, "invalid"])
def test_missing_or_invalid_token(token):
    api = APIClient()
    if token:
        api.credentials(HTTP_AUTHORIZATION=f"Token {token}")
    assert api.get(URL).status_code == 401


def test_inactive_user_cannot_use_existing_token(tenants):
    a, _ = tenants
    User.objects.filter(pk=a.admin.pk).update(is_active=False)
    assert a.api.get(URL).status_code == 401


@pytest.mark.parametrize("kind", ["staff", "superuser"])
def test_internal_user_has_no_institutional_access(kind):
    user = User.objects.create_user(
        "operator@example.com", is_staff=True, is_superuser=kind == "superuser"
    )
    api = authenticated_client(user)
    for method, url in [
        ("get", URL),
        ("get", f"{URL}999999/"),
        ("post", URL),
        ("patch", f"{URL}999999/"),
        ("delete", f"{URL}999999/"),
    ]:
        assert (
            getattr(api, method)(url, {"name": "Denied"}, format="json").status_code
            == 403
        )


def test_deactivated_institution_blocks_all_crud_with_existing_token(tenants):
    a, _ = tenants
    assert a.api.get(URL).status_code == 200
    Institution.objects.filter(pk=a.institution.pk).update(is_active=False)
    before = list(Assistant.objects.order_by("id").values())
    for method, url in [
        ("get", URL),
        ("get", detail(a.assistants[0])),
        ("post", URL),
        ("patch", detail(a.assistants[0])),
        ("delete", detail(a.assistants[0])),
    ]:
        assert (
            getattr(a.api, method)(url, {"name": "Denied"}, format="json").status_code
            == 403
        )
    assert list(Assistant.objects.order_by("id").values()) == before


def test_query_and_header_cannot_change_list_scope(tenants):
    a, b = tenants
    response = a.api.get(
        URL,
        {"institution": b.institution.pk},
        HTTP_X_INSTITUTION_ID=str(b.institution.pk),
    )
    assert response.status_code == 200
    assert [item["id"] for item in response.json()["results"]] == [
        item.pk for item in a.assistants
    ]
