"""D38 startup and HTTP checks using synthetic configuration and real middleware."""

import runpy
from urllib.parse import urlsplit

import pytest
from apps.accounts.invitations import invitation_url
from apps.accounts.models import User
from apps.integrations.credentials import create_credential
from apps.integrations.models import Integration
from django.conf import settings
from django.contrib.auth import SESSION_KEY
from django.test import Client, override_settings

from .test_deploy_runtime import RUNTIME_ENV, run_python

HOST = "clarus.example"
PUBLIC = "https://clarus.example"
FOREIGN = "https://portal.example"


@pytest.mark.parametrize(
    "name,value",
    [
        ("DJANGO_ALLOWED_HOSTS", None),
        ("DJANGO_ALLOWED_HOSTS", ""),
        ("DJANGO_ALLOWED_HOSTS", " "),
        ("DJANGO_ALLOWED_HOSTS", "*"),
        ("DJANGO_ALLOWED_HOSTS", ".clarus.example"),
        ("DJANGO_ALLOWED_HOSTS", "*.clarus.example"),
        ("DJANGO_ALLOWED_HOSTS", "clarus.example,"),
        ("DJANGO_ALLOWED_HOSTS", "clarus.example, ,other.example"),
        ("DJANGO_ALLOWED_HOSTS", "https://clarus.example"),
        ("DJANGO_ALLOWED_HOSTS", "clarus.example/path"),
        ("DJANGO_ALLOWED_HOSTS", "clarus.example:443"),
        ("DJANGO_ALLOWED_HOSTS", "clar_us.example"),
        ("DJANGO_ALLOWED_HOSTS", "clarus.example."),
        ("DJANGO_ALLOWED_HOSTS", "clarus.example\n"),
        ("DJANGO_ALLOWED_HOSTS", "clarus.éxample"),
        ("DJANGO_ALLOWED_HOSTS", "127.000.0.1"),
        ("DJANGO_ALLOWED_HOSTS", "0x7f000001"),
        ("DJANGO_ALLOWED_HOSTS", "::1"),
        ("DJANGO_ALLOWED_HOSTS", "[::1]suffix"),
        ("DJANGO_ALLOWED_HOSTS", "[fe80::1%eth0]"),
        ("CLARUS_PUBLIC_BASE_URL", None),
        ("CLARUS_PUBLIC_BASE_URL", "http://clarus.example"),
        ("CLARUS_PUBLIC_BASE_URL", "https://outside.example"),
        ("CLARUS_PUBLIC_BASE_URL", "https://user:pw@clarus.example"),
        ("CLARUS_PUBLIC_BASE_URL", "https://clarus.example?"),
        ("CLARUS_PUBLIC_BASE_URL", "https://clarus.example#"),
        ("CLARUS_PUBLIC_BASE_URL", "https://clarus.example/chat/"),
        ("CLARUS_PUBLIC_BASE_URL", "https://clarus.example:"),
        ("CLARUS_PUBLIC_BASE_URL", "https://clarus.example:00443"),
        ("CLARUS_PUBLIC_BASE_URL", "https://clarus.example:65536"),
        ("CLARUS_PUBLIC_BASE_URL", "https://clarus.examp\tle"),
        ("DJANGO_CSRF_TRUSTED_ORIGINS", "http://clarus.example"),
        ("DJANGO_CSRF_TRUSTED_ORIGINS", "https://*.clarus.example"),
        ("DJANGO_CSRF_TRUSTED_ORIGINS", FOREIGN),
        ("DJANGO_CSRF_TRUSTED_ORIGINS", PUBLIC + "/"),
        ("DJANGO_CSRF_TRUSTED_ORIGINS", PUBLIC + "?"),
        ("DJANGO_CSRF_TRUSTED_ORIGINS", PUBLIC + "#"),
        ("DJANGO_CSRF_TRUSTED_ORIGINS", "https://user@clarus.example"),
        ("DJANGO_CSRF_TRUSTED_ORIGINS", PUBLIC + ":8443"),
        ("DJANGO_CSRF_TRUSTED_ORIGINS", PUBLIC + ","),
        ("CLARUS_TRUST_PROXY_SSL_HEADER", "true"),
        ("CLARUS_NUM_PROXIES", "1"),
        ("CLARUS_NUM_PROXIES", "-1"),
        ("DJANGO_USE_X_FORWARDED_HOST", "true"),
        ("USE_X_FORWARDED_HOST", "1"),
        ("DJANGO_USE_X_FORWARDED_PORT", "true"),
        ("USE_X_FORWARDED_PORT", "1"),
    ],
)
def test_invalid_production_http_settings_fail_at_wsgi_startup(name, value):
    env = {**RUNTIME_ENV, "DJANGO_ALLOWED_HOSTS": f"{HOST},portal.example"}
    result = run_python(
        "-c",
        "import config.wsgi; print('STARTED')",
        **(env | {name: value}),
    )
    assert result.returncode == 1
    assert "STARTED" not in result.stdout
    assert (
        result.stderr.strip()
        .splitlines()[-1]
        .startswith("django.core.exceptions.ImproperlyConfigured:")
    ), result.stderr
    assert name in result.stderr.strip().splitlines()[-1]


@pytest.mark.parametrize(
    "hosts,base,csrf,canonical_hosts,canonical",
    [
        (
            "CLARUS.example, localhost",
            "HTTPS://CLARUS.example:443/",
            "",
            ["clarus.example", "localhost"],
            PUBLIC,
        ),
        (
            "127.0.0.1",
            "https://127.0.0.1:8443",
            "https://127.0.0.1:8443",
            ["127.0.0.1"],
            "https://127.0.0.1:8443",
        ),
        (
            "[2001:0DB8:0::1]",
            "https://[2001:db8::1]/",
            "https://[2001:DB8::1]:443",
            ["[2001:db8::1]"],
            "https://[2001:db8::1]",
        ),
        (
            "xn--bcher-kva.example",
            "https://xn--bcher-kva.example",
            "",
            ["xn--bcher-kva.example"],
            "https://xn--bcher-kva.example",
        ),
    ],
)
def test_production_canonicalizes_supported_origins(
    hosts, base, csrf, canonical_hosts, canonical
):
    env = RUNTIME_ENV | {
        "DJANGO_ALLOWED_HOSTS": hosts,
        "CLARUS_PUBLIC_BASE_URL": base,
        "DJANGO_CSRF_TRUSTED_ORIGINS": csrf,
    }
    result = run_python(
        "-c",
        "import config.wsgi; from django.conf import settings; "
        f"assert settings.ALLOWED_HOSTS == {canonical_hosts!r}; "
        f"assert settings.CLARUS_PUBLIC_BASE_URL == {canonical!r}; "
        f"assert settings.CSRF_TRUSTED_ORIGINS == {([canonical] if csrf else [])!r}; "
        "assert not settings.USE_X_FORWARDED_HOST and not settings.USE_X_FORWARDED_PORT",
        **env,
    )
    assert result.returncode == 0, result.stderr


def test_production_trusted_proxy_controls_scheme_and_never_host():
    result = run_python(
        "-c",
        """
import config.wsgi
from django.test import Client

site = Client(HTTP_HOST="clarus.example")
assert site.get("/login/").status_code == 301
assert site.get("/login/", HTTP_X_FORWARDED_PROTO="http").status_code == 301
assert site.get("/login/", HTTP_X_FORWARDED_PROTO="https",
                HTTP_X_FORWARDED_HOST="foreign.invalid").status_code == 200
assert site.get("/admin/", HTTP_HOST="foreign.invalid", HTTP_X_FORWARDED_PROTO="https",
                HTTP_X_FORWARDED_HOST="clarus.example").status_code == 400
assert site.get("/api/docs/", HTTP_X_FORWARDED_PROTO="https").status_code == 404
assert site.get("/health/", HTTP_HOST="probe.invalid").status_code == 200
""",
        **RUNTIME_ENV,
        CLARUS_NUM_PROXIES="1",
        CLARUS_TRUST_PROXY_SSL_HEADER="true",
        DJANGO_SECURE_SSL_REDIRECT="true",
    )
    assert result.returncode == 0, result.stderr


@pytest.fixture
def production_client(monkeypatch):
    values = RUNTIME_ENV | {
        "DJANGO_SECRET_KEY": "synthetic-p3-configuration-secret-" * 3,
        "DJANGO_SECURE_SSL_REDIRECT": "true",
        "DJANGO_ALLOWED_HOSTS": f"{HOST},portal.example",
        "CLARUS_TRUST_PROXY_SSL_HEADER": "false",
        "DJANGO_CSRF_TRUSTED_ORIGINS": PUBLIC,
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    config = runpy.run_module("config.settings.production")
    names = (
        "DEBUG",
        "MIDDLEWARE",
        "ALLOWED_HOSTS",
        "CLARUS_PUBLIC_BASE_URL",
        "CSRF_TRUSTED_ORIGINS",
        "SECURE_SSL_REDIRECT",
        "SECURE_PROXY_SSL_HEADER",
        "USE_X_FORWARDED_HOST",
        "USE_X_FORWARDED_PORT",
        "SESSION_COOKIE_SECURE",
        "SESSION_COOKIE_HTTPONLY",
        "CSRF_COOKIE_SECURE",
    )
    # Keep the pytest database, cache, fake provider and URLconf feature flags.
    with override_settings(**{name: config[name] for name in names}):
        yield Client(HTTP_HOST=HOST, enforce_csrf_checks=True)


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/chat/",
        "/api/me/",
        "/widget/00000000-0000-0000-0000-000000000001/",
        "/admin/",
        "/health",
        "/health/extra",
        "//health/",
    ],
)
def test_unlisted_host_is_rejected_even_with_allowed_forwarded_host(
    production_client, path
):
    assert (
        production_client.get(
            path, secure=True, HTTP_HOST="foreign.invalid", HTTP_X_FORWARDED_HOST=HOST
        ).status_code
        == 400
    )


def test_production_d29_and_direct_scheme(production_client):
    for method in ("get", "head"):
        response = getattr(production_client, method)(
            "/health/", HTTP_HOST="probe.invalid:8000"
        )
        assert response.status_code == 200
        assert "Location" not in response
        assert b"probe.invalid" not in response.content
        assert all("probe.invalid" not in value for value in response.headers.values())
        if method == "head":
            assert response.content == b""
        else:
            assert response.json() == {"status": "ok"}
    for method in ("post", "put", "options"):
        assert (
            getattr(production_client, method)(
                "/health/", HTTP_HOST="probe.invalid"
            ).status_code
            == 400
        )
        assert getattr(production_client, method)("/health/").status_code == 405
    redirect = production_client.get(
        "/login/",
        HTTP_X_FORWARDED_HOST="foreign.invalid",
        HTTP_X_FORWARDED_PROTO="https",
    )
    assert redirect.status_code == 301 and redirect.url == PUBLIC + "/login/"
    assert (
        production_client.get(
            "/login/", secure=True, HTTP_X_FORWARDED_HOST="foreign.invalid"
        ).status_code
        == 200
    )


@pytest.mark.django_db
def test_authenticated_session_csrf_reasons_and_same_origin_control(
    production_client, setup_widget
):
    client = production_client
    client.force_login(setup_widget.user)
    assert SESSION_KEY in client.session
    assert client.get("/chat/", secure=True).status_code == 200
    token = client.cookies["csrftoken"].value
    data = {"assistant": setup_widget.assistant.pk}
    for header, value, reason in (
        ("HTTP_ORIGIN", FOREIGN, "Origin checking failed"),
        ("HTTP_REFERER", FOREIGN + "/chat/", "Referer checking failed"),
    ):
        result = client.post(
            "/api/conversations/",
            data,
            content_type="application/json",
            secure=True,
            HTTP_X_CSRFTOKEN=token,
            **{header: value},
        )
        assert result.status_code == 403 and reason in result.json()["detail"]
    for headers in ({"HTTP_ORIGIN": PUBLIC}, {"HTTP_REFERER": PUBLIC + "/chat/"}):
        result = client.post(
            "/api/conversations/",
            data,
            content_type="application/json",
            secure=True,
            HTTP_X_CSRFTOKEN=token,
            **headers,
        )
        assert result.status_code == 201


@pytest.mark.django_db
def test_production_admin_login_and_invitation(
    production_client, admin_user, setup_widget
):
    client = production_client
    password = "Synthetic-P3-Form-Password-749!"
    admin_user.set_password(password)
    admin_user.save()
    assert client.get("/admin/login/", secure=True).status_code == 200
    data = {
        "username": admin_user.email,
        "password": password,
        "csrfmiddlewaretoken": client.cookies["csrftoken"].value,
    }
    assert (
        client.post("/admin/login/", data, secure=True, HTTP_ORIGIN=FOREIGN).status_code
        == 403
    )
    assert (
        client.post("/admin/login/", data, secure=True, HTTP_ORIGIN=PUBLIC).status_code
        == 302
    )
    assert client.get("/admin/", secure=True).status_code == 200
    assert client.cookies[settings.SESSION_COOKIE_NAME]["secure"]

    visitor = Client(HTTP_HOST=HOST, enforce_csrf_checks=True)
    user = User.objects.create_user(
        "p3-invite@example.invalid", institution=setup_widget.institution, role="member"
    )
    link = urlsplit(invitation_url(user))
    assert (link.scheme, link.netloc) == ("https", HOST)
    redirect = visitor.get(link.path, secure=True)
    assert redirect.status_code == 302
    assert visitor.get(redirect.url, secure=True).status_code == 200
    form = {
        "new_password1": password,
        "new_password2": password,
        "csrfmiddlewaretoken": visitor.cookies["csrftoken"].value,
    }
    assert (
        visitor.post(redirect.url, form, secure=True, HTTP_ORIGIN=FOREIGN).status_code
        == 403
    )
    accepted = visitor.post(redirect.url, form, secure=True, HTTP_ORIGIN=PUBLIC)
    assert accepted.status_code == 302 and accepted.url == "/login/"
    user.refresh_from_db()
    assert user.check_password(password) and SESSION_KEY not in visitor.session
    assert visitor.get("/login/", secure=True).status_code == 200
    login = {
        "username": user.email,
        "password": password,
        "csrfmiddlewaretoken": visitor.cookies["csrftoken"].value,
    }
    assert (
        visitor.post("/login/", login, secure=True, HTTP_ORIGIN=PUBLIC).status_code
        == 302
    )
    assert visitor.get("/chat/", secure=True).status_code == 200


@pytest.mark.django_db
def test_widget_chat_and_integration_keep_csp_and_cors_boundaries(
    production_client, setup_widget
):
    client = production_client
    env = setup_widget
    env.assistant.widget_allowed_origins = ["https://embed.example"]
    env.assistant.save()
    responses = [
        client.get(
            f"/widget/{env.assistant.public_id}/", secure=True, HTTP_ORIGIN=origin
        )
        for origin in ("https://embed.example", FOREIGN)
    ]
    for frame in responses:
        assert frame.status_code == 200
        csp = frame["Content-Security-Policy"].split("; ")
        assert "frame-ancestors https://embed.example" in csp
        assert "connect-src 'self'" in csp and "X-Frame-Options" not in frame
    session_path = f"/api/widget/{env.assistant.public_id}/sessions/"
    preflight = client.options(
        session_path,
        secure=True,
        HTTP_ORIGIN=FOREIGN,
        HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
    )
    assert preflight.status_code == 200
    widget = client.post(session_path, secure=True, HTTP_ORIGIN=PUBLIC)
    assert widget.status_code == 201
    history = client.get(
        f"/api/widget/{env.assistant.public_id}/messages/",
        secure=True,
        HTTP_AUTHORIZATION="Widget " + widget.json()["token"],
    )
    assert history.status_code == 200 and history.json()["results"] == []

    integration = Integration.objects.create(
        name="P3 portal",
        assistant=env.assistant,
        institution=env.institution,
        is_active=True,
        allowed_origins=[FOREIGN],
    )
    _, credential = create_credential(integration)
    exchange_path = "/api/v2/integration/sessions/"
    integration_preflight = client.options(
        exchange_path,
        secure=True,
        HTTP_ORIGIN=FOREIGN,
        HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
        HTTP_ACCESS_CONTROL_REQUEST_HEADERS="authorization",
    )
    assert integration_preflight.status_code < 500
    exchanged = client.post(
        exchange_path,
        {"external_user_id": "p3-employee"},
        content_type="application/json",
        secure=True,
        HTTP_AUTHORIZATION="Integration " + credential,
    )
    assert exchanged.status_code == 201
    conversations = client.get(
        "/api/v2/integration/conversations/",
        secure=True,
        HTTP_AUTHORIZATION="IntegrationSession " + exchanged.json()["token"],
    )
    assert conversations.status_code == 200
    client.force_login(env.user)
    chat = client.get("/chat/", secure=True, HTTP_ORIGIN="https://embed.example")
    assert (
        chat.status_code == 200
        and "frame-ancestors 'none'" in chat["Content-Security-Policy"]
    )
    assert chat["X-Frame-Options"] == "DENY"
    for response in (
        *responses,
        preflight,
        widget,
        history,
        integration_preflight,
        exchanged,
        conversations,
        chat,
    ):
        assert not any(
            name.lower().startswith("access-control-allow-")
            for name in response.headers
        )
