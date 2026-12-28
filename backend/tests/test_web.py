import re
from pathlib import Path
from unittest.mock import Mock

import pytest
from apps.accounts.models import User
from apps.conversations.models import Conversation
from django.conf import settings
from django.contrib.staticfiles import finders
from django.test import Client
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from .test_conversations import conversation as conversation_fixture
from .test_conversations import people as people_fixture
from .test_deploy_runtime import RUNTIME_ENV

conversation = conversation_fixture
people = people_fixture


def csrf(client, path="/login/"):
    response = client.get(path)
    assert response.status_code == 200
    return client.cookies["csrftoken"].value


def test_public_pages_csp_static_and_csrf(client):
    response = client.get("/chat/")
    assert response.status_code == 302
    assert response.url == "/login/?next=/chat/"
    response = client.get("/login/")
    assert response.status_code == 200
    html = response.content.decode()
    assert 'lang="pt-BR"' in html
    assert 'name="csrf-token"' in html
    assert 'name="csrfmiddlewaretoken"' in html
    assert 'type="password"' in html
    assert "/static/web/chat.css" in html
    policy = response["Content-Security-Policy"]
    for directive in [
        "script-src 'self'",
        "style-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "frame-ancestors 'none'",
        "form-action 'self'",
        "base-uri 'none'",
    ]:
        assert directive in policy
    assert "unsafe-inline" not in policy and "unsafe-eval" not in policy
    for asset in [
        "web/chat.css",
        "web/js/api.js",
        "web/js/state.js",
        "web/js/render.js",
        "web/js/main.js",
    ]:
        assert finders.find(asset)


def test_admin_and_docs_do_not_inherit_chat_csp(client):
    for path in ["/admin/login/", "/api/docs/"]:
        response = client.get(path)
        assert response.status_code == 200
        assert "Content-Security-Policy" not in response


def test_login_requires_csrf():
    client = Client(enforce_csrf_checks=True)
    assert (
        client.post(
            "/login/", {"username": "user@example.com", "password": "private"}
        ).status_code
        == 403
    )


def test_login_throttle_shared_ip_scope_before_authentication(monkeypatch, settings):
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "NUM_PROXIES": 0}
    monkeypatch.setattr(SimpleRateThrottle, "timer", lambda self: 1000)
    authenticate = Mock(return_value=None)
    monkeypatch.setattr("django.contrib.auth.forms.authenticate", authenticate)
    client = Client(enforce_csrf_checks=True)
    token = csrf(client)
    # Token login and browser login share the same auth/IP bucket.
    assert (
        client.post(
            "/api/auth/token/",
            {},
            content_type="application/json",
            REMOTE_ADDR="192.0.2.1",
        ).status_code
        == 400
    )
    for index in range(5):
        response = client.post(
            "/login/",
            {
                "username": "member@example.com",
                "password": "private",
                "csrfmiddlewaretoken": token,
            },
            REMOTE_ADDR="192.0.2.1",
            HTTP_X_FORWARDED_FOR=f"198.51.100.{index}",
        )
        assert response.status_code == (200 if index < 4 else 429)
    assert response["Retry-After"] == "60"
    assert "Muitas solicitações" in response.content.decode()
    assert authenticate.call_count == 4
    assert "_auth_user_id" not in response.wsgi_request.session
    authenticate.return_value = User(pk=123, is_active=True)
    rejected = client.post(
        "/login/",
        {
            "username": "member@example.com",
            "password": "valid-but-rejected",
            "csrfmiddlewaretoken": token,
        },
        REMOTE_ADDR="192.0.2.1",
    )
    assert rejected.status_code == 429
    assert authenticate.call_count == 4
    authenticate.return_value = None
    assert (
        client.post(
            "/login/",
            {
                "username": "member@example.com",
                "password": "private",
                "csrfmiddlewaretoken": token,
            },
            REMOTE_ADDR="192.0.2.2",
        ).status_code
        == 200
    )


def test_dom_security_guard():
    directory = Path(settings.BASE_DIR) / "apps/web/static/web/js"
    for path in directory.glob("*.js"):
        source = path.read_text(encoding="utf-8")
        assert not re.search(
            r"innerHTML|outerHTML|insertAdjacentHTML|\beval\s*\(|\bFunction\s*\(|localStorage|sessionStorage|indexedDB",
            source,
        ), path.name
    templates = Path(settings.BASE_DIR) / "apps/web/templates/web"
    for path in templates.glob("*.html"):
        for script in re.findall(
            r"<script\b[^>]*>(.*?)</script>", path.read_text(), re.S
        ):
            assert not script.strip()


@pytest.mark.django_db
def test_login_valid_invalid_and_safe_redirects(people):
    user = people.users[0]
    user.set_password("test-password")
    user.save()
    client = Client(enforce_csrf_checks=True)
    token = csrf(client)
    invalid = client.post(
        "/login/",
        {"username": user.email, "password": "wrong", "csrfmiddlewaretoken": token},
    )
    assert invalid.status_code == 200
    assert "E-mail ou senha inválidos." in invalid.content.decode()
    assert "_auth_user_id" not in client.session
    response = client.post(
        "/login/",
        {
            "username": user.email,
            "password": "test-password",
            "csrfmiddlewaretoken": token,
            "next": "/chat/?conversation=12",
        },
    )
    assert response.status_code == 302 and response.url == "/chat/?conversation=12"
    assert client.session["_auth_user_id"] == str(user.pk)
    assert client.get("/login/").url == "/chat/"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "destination",
    [
        "https://evil.invalid/",
        "//evil.invalid/",
        "http://testserver/chat/",
        "/login/",
        "/logout/",
    ],
)
def test_login_rejects_nonrelative_and_loop_destinations(people, destination):
    client = Client()
    client.force_login(people.users[0])
    assert client.get("/login/", {"next": destination}).url == "/chat/"


@pytest.mark.django_db
def test_chat_privacy_and_logout(conversation):
    assistant = conversation.assistant
    assistant.system_prompt = "system-prompt-private-marker"
    assistant.save()
    token = Token.objects.create(user=conversation.user)
    client = Client(enforce_csrf_checks=True)
    client.force_login(conversation.user)
    page = client.get("/chat/")
    assert page.status_code == 200
    html = page.content.decode()
    assert token.key not in html
    assert conversation.assistant.system_prompt not in html
    assert 'type="module" src="/static/web/js/main.js?v=f06"' in html
    assert 'name="csrf-token"' in html
    assert "script-src 'self'" in page["Content-Security-Policy"]
    assert client.get("/logout/").status_code == 405
    assert client.get("/api/me/").status_code == 200
    assert client.post("/logout/").status_code == 403
    response = client.post(
        "/logout/", {"csrfmiddlewaretoken": client.cookies["csrftoken"].value}
    )
    assert response.status_code == 302 and response.url == "/login/"
    assert client.get("/chat/").status_code == 302
    assert Token.objects.filter(pk=token.pk).exists()


@pytest.mark.django_db
def test_session_api_csrf_and_token_priority(conversation):
    client = APIClient(enforce_csrf_checks=True)
    client.force_login(conversation.user)
    assert client.get("/api/me/").status_code == 200
    listing = client.get("/api/conversations/")
    assert [row["id"] for row in listing.data["results"]] == [
        str(conversation.public_id)
    ]
    body = {"assistant": conversation.assistant_id}
    assert client.post("/api/conversations/", body, format="json").status_code == 403
    client.get("/chat/")
    csrf_token = client.cookies["csrftoken"].value
    assert (
        client.post(
            "/api/conversations/", body, format="json", HTTP_X_CSRFTOKEN=csrf_token
        ).status_code
        == 201
    )
    token = Token.objects.create(user=conversation.user)
    token_client = APIClient(enforce_csrf_checks=True)
    token_client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
    assert (
        token_client.post("/api/conversations/", body, format="json").status_code == 201
    )
    response = APIClient().get("/api/me/")
    assert response.status_code == 401 and response["WWW-Authenticate"] == "Token"


@pytest.mark.django_db
def test_session_api_logout_preserves_token(conversation):
    token = Token.objects.create(user=conversation.user)
    client = APIClient(enforce_csrf_checks=True)
    client.force_login(conversation.user)
    client.get("/chat/")
    assert client.post("/api/auth/logout/").status_code == 403
    response = client.post(
        "/api/auth/logout/", HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value
    )
    assert response.status_code == 204
    assert client.get("/api/me/").status_code == 401
    assert Token.objects.filter(pk=token.pk).exists()
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
    assert client.post("/api/auth/logout/").status_code == 204
    assert not Token.objects.filter(pk=token.pk).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("owner", [0, 1, 2])
def test_session_isolation_including_admin(people, owner):
    rows = [
        Conversation.objects.create(
            user=user,
            institution=user.institution,
            assistant=people.assistants[index == 2],
        )
        for index, user in enumerate(people.users)
    ]
    client = APIClient(enforce_csrf_checks=True)
    client.force_login(people.users[owner])
    client.get("/chat/")
    csrf_token = client.cookies["csrftoken"].value
    assert [row["id"] for row in client.get("/api/conversations/").data["results"]] == [
        str(rows[owner].public_id)
    ]
    for index, row in enumerate(rows):
        expected = 200 if index == owner else 404
        assert (
            client.get(f"/api/conversations/{row.public_id}/").status_code == expected
        )
        assert (
            client.get(f"/api/conversations/{row.public_id}/messages/").status_code
            == expected
        )
        if index != owner:
            assert (
                client.post(
                    f"/api/conversations/{row.public_id}/messages/",
                    {"content": "question"},
                    format="json",
                    HTTP_X_CSRFTOKEN=csrf_token,
                ).status_code
                == 404
            )


@pytest.mark.django_db
@pytest.mark.parametrize("inactive", [False, True])
def test_no_institution_redirect_loop(people, inactive):
    if inactive:
        user = people.users[0]
        institution = user.institution
        institution.is_active = False
        institution.save()
    else:
        user = User.objects.create_user("internal-web@example.com")
    client = Client()
    client.force_login(user)
    assert client.get("/login/").url == "/chat/"
    assert client.get("/chat/").status_code == 200
    assert client.get("/api/me/").status_code == 403


def test_production_browser_security(monkeypatch, production_http_env):
    monkeypatch.setenv("CLARUS_INSTITUTION_AI_RATE", "100/hour")
    monkeypatch.delenv("CLARUS_TRUST_PROXY_SSL_HEADER", raising=False)
    import runpy

    monkeypatch.setenv("DJANGO_SECRET_KEY", "test-only")
    monkeypatch.setenv("MEDIA_ROOT", "/private/media")
    monkeypatch.setenv("CELERY_BROKER_URL", RUNTIME_ENV["CELERY_BROKER_URL"])
    monkeypatch.setenv("CLARUS_REDIS_CA_FILE", RUNTIME_ENV["CLARUS_REDIS_CA_FILE"])
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    monkeypatch.setenv("CACHE_URL", RUNTIME_ENV["CACHE_URL"])
    config = runpy.run_module("config.settings.production")
    for name in [
        "SESSION_COOKIE_SECURE",
        "CSRF_COOKIE_SECURE",
        "SESSION_COOKIE_HTTPONLY",
    ]:
        assert config[name] is True
    assert config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert config["CSRF_COOKIE_SAMESITE"] == "Lax"
    assert config["SESSION_COOKIE_AGE"] == 43200
    assert config["STATIC_ROOT"]
    assert config["SECURE_PROXY_SSL_HEADER"] is None


def test_anonymous_api_keeps_token_challenge_and_authentication_order():
    assert settings.REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"] == [
        "rest_framework.authentication.TokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ]
    response = APIClient().get("/api/me/")
    assert response.status_code == 401
    assert response["WWW-Authenticate"] == "Token"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "destination",
    [
        "https://evil.example/",
        "//evil.example/",
        r"/\evil.example",
        r"/\\evil.example",
        "///evil.example/",
        r"//\evil.example/",
        "javascript:alert(1)",
        "https:///evil.example/",
        "/%5Cevil.example",
        "%2F%2Fevil.example/",
        "/%2F%2Fevil.example/",
        "%2F%5Cevil.example",
        r"/%2f\evil.example",
    ],
)
def test_login_next_uses_django_safe_redirect_validation(people, destination):
    from urllib.parse import urlsplit

    from django.utils.http import url_has_allowed_host_and_scheme

    client = Client()
    client.force_login(people.users[0])
    response = client.get("/login/", {"next": destination})
    assert response.status_code == 302
    target = response.url
    # Redirect headers percent-encode backslashes; that must not hide a bypass
    # of Django's validation of the original attacker-controlled destination.
    if not url_has_allowed_host_and_scheme(destination, allowed_hosts={"testserver"}):
        assert target == "/chat/"
    assert url_has_allowed_host_and_scheme(target, allowed_hosts={"testserver"})
    parsed = urlsplit(target)
    assert not parsed.scheme and not parsed.netloc
    assert target.startswith("/") and not target.startswith("//")


@pytest.mark.django_db
def test_login_next_keeps_safe_relative_conversation(people):
    client = Client()
    client.force_login(people.users[0])
    response = client.get("/login/", {"next": "/chat/?conversation=123"})
    assert response.status_code == 302
    assert response.url == "/chat/?conversation=123"
