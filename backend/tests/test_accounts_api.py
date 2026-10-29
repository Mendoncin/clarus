from types import SimpleNamespace

import pytest
from apps.accounts.models import User
from apps.accounts.permissions import HasActiveInstitution, IsInstitutionAdmin
from apps.institutions.models import Institution
from django.contrib.auth.models import AnonymousUser
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


@pytest.fixture
def users():
    return [
        User.objects.create_user(
            f"{name}@example.com",
            "test-password",
            first_name=name,
            last_name="User",
            institution=Institution.objects.create(name=f"School {name}", slug=name),
            role=role,
        )
        for name, role in [("a", User.Role.ADMIN), ("b", User.Role.MEMBER)]
    ]


@pytest.fixture
def api():
    return APIClient()


def authorize(api, user):
    token, _ = Token.objects.get_or_create(user=user)
    api.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
    return token


@pytest.mark.parametrize("email", ["a@example.com", "A@EXAMPLE.COM"])
def test_login(api, users, email):
    response = api.post(
        "/api/auth/token/", {"email": email, "password": "test-password"}
    )
    assert response.status_code == 200
    assert response.json() == {"token": Token.objects.get(user=users[0]).key}
    api.credentials(HTTP_AUTHORIZATION=f"Token {response.json()['token']}")
    assert api.get("/api/me/").status_code == 200


def test_credential_failures_have_identical_generic_response(api, users):
    responses = [
        api.post("/api/auth/token/", {"email": email, "password": password})
        for email, password in [
            ("a@example.com", "wrong-password"),
            ("unknown@example.com", "test-password"),
        ]
    ]
    users[0].is_active = False
    users[0].save()
    responses.append(
        api.post(
            "/api/auth/token/", {"email": "a@example.com", "password": "test-password"}
        )
    )
    for response in responses:
        assert response.status_code == 400
        assert response.json() == {"non_field_errors": ["Invalid email or password."]}
    assert not Token.objects.exists()


@pytest.mark.parametrize("url", ["/api/me/", "/api/auth/logout/"])
@pytest.mark.parametrize("token", [None, "invalid-token"])
def test_missing_or_invalid_token(api, url, token):
    if token:
        api.credentials(HTTP_AUTHORIZATION=f"Token {token}")
    response = api.get(url) if url == "/api/me/" else api.post(url)
    assert response.status_code == 401


def test_session_authenticates_product_api(api, users):
    api.force_login(users[0])
    response = api.get("/api/me/")
    assert response.status_code == 200
    assert response.json()["id"] == users[0].pk


def test_invalid_token_does_not_fall_back_to_valid_session(api, users):
    api.force_login(users[0])
    api.credentials(HTTP_AUTHORIZATION="Token invalid-token")
    response = api.get("/api/me/")
    assert response.status_code == 401
    assert response["WWW-Authenticate"] == "Token"


def test_valid_token_takes_precedence_over_different_users_session(api, users):
    api.force_login(users[0])
    authorize(api, users[1])
    response = api.get("/api/me/")
    assert response.status_code == 200
    assert response.json()["id"] == users[1].pk
    assert response.json()["institution"]["id"] == users[1].institution_id


def test_inactive_user_cannot_use_existing_token(api, users):
    token = authorize(api, users[0])
    User.objects.filter(pk=users[0].pk).update(is_active=False)
    assert api.get("/api/me/").status_code == 401
    assert Token.objects.filter(pk=token.pk).exists()


def test_logout_invalidates_token(api, users):
    token = authorize(api, users[0])
    response = api.post("/api/auth/logout/")
    assert response.status_code == 204 and response.content == b""
    assert not Token.objects.filter(pk=token.pk).exists()
    assert api.get("/api/me/").status_code == 401
    assert api.post("/api/auth/logout/").status_code == 401


def test_me_returns_only_explicit_user_and_own_institution_fields(api, users):
    for user in users:
        authorize(api, user)
        response = api.get("/api/me/")
        assert response.status_code == 200
        assert response.json() == {
            "id": user.pk,
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "role": user.role,
            "institution": {
                "id": user.institution_id,
                "name": user.institution.name,
                "slug": user.institution.slug,
            },
        }


def test_client_identifiers_cannot_change_institution_context(api, users):
    authorize(api, users[0])
    other = users[1].institution_id
    for response in [
        api.get("/api/me/", {"institution": other, "institution_id": other}),
        api.get(
            "/api/me/", HTTP_X_INSTITUTION_ID=str(other), HTTP_X_INSTITUTION=str(other)
        ),
    ]:
        assert response.status_code == 200
        assert response.json()["institution"]["id"] == users[0].institution_id


@pytest.mark.parametrize("method", ["put", "patch", "post", "delete"])
def test_me_write_methods_cannot_reassign_or_escalate(api, users, method):
    member = users[1]
    authorize(api, member)
    before = User.objects.values().get(pk=member.pk)
    response = getattr(api, method)(
        "/api/me/",
        {"institution": users[0].institution_id, "role": "admin"},
        format="json",
    )
    assert response.status_code == 405
    assert User.objects.values().get(pk=member.pk) == before


def test_missing_institution_is_forbidden_but_logout_works(api):
    user = User.objects.create_superuser("operator@example.com", "test-password")
    authorize(api, user)
    assert api.get("/api/me/").status_code == 403
    assert api.post("/api/auth/logout/").status_code == 204


def test_deactivated_institution_is_forbidden_but_logout_works(api, users):
    authorize(api, users[0])
    assert api.get("/api/me/").status_code == 200
    Institution.objects.filter(pk=users[0].institution_id).update(is_active=False)
    assert api.get("/api/me/").status_code == 403
    assert api.post("/api/auth/logout/").status_code == 204


def test_role_permission_is_separate_from_institution_context(users):
    active = HasActiveInstitution()
    admin = IsInstitutionAdmin()
    for user, expected in [(users[0], True), (users[1], False)]:
        request = SimpleNamespace(user=user)
        assert active.has_permission(request, None)
        assert admin.has_permission(request, None) is expected
    users[0].institution.is_active = False
    request = SimpleNamespace(user=users[0])
    assert not active.has_permission(request, None)
    assert admin.has_permission(request, None)


@pytest.mark.parametrize("kind", ["staff", "superuser", "anonymous"])
def test_django_privilege_does_not_grant_institutional_permissions(kind):
    if kind == "anonymous":
        user = AnonymousUser()
    elif kind == "superuser":
        user = User.objects.create_superuser("operator@example.com")
    else:
        user = User.objects.create_user("operator@example.com", is_staff=True)
    request = SimpleNamespace(user=user)
    assert not HasActiveInstitution().has_permission(request, None)
    assert not IsInstitutionAdmin().has_permission(request, None)
