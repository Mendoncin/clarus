"""BK-021 AU-04/05/06: real Admin forms and isolated deployment startup."""

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from apps.accounts.models import User
from django.contrib.auth import authenticate
from django.test import Client
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from .test_deploy_runtime import RUNTIME_ENV, STORAGE_ENV
from .test_documents_api import tenants as tenants_fixture

tenants = tenants_fixture


@pytest.mark.django_db
def test_AU04_real_admin_password_change_revokes_token(admin_client, tenants):
    member = User.objects.get(institution=tenants[0].institution, role="member")
    token = Token.objects.get(user=member)
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
    assert api.get("/api/me/").status_code == 200
    password = "Synthetic-Rotated-Password-721!"
    result = admin_client.post(
        reverse("admin:auth_user_password_change", args=[member.pk]),
        {
            "password1": password,
            "password2": password,
            "usable_password": "true",
        },
    )
    assert result.status_code == 302
    assert not Token.objects.filter(key=token.key).exists()
    assert api.get("/api/me/").status_code == 401
    assert authenticate(email=member.email, password=password).pk == member.pk


@pytest.mark.django_db
def test_AU05_admin_excessive_login(client):
    with patch("django.contrib.auth.forms.authenticate", return_value=None) as auth:
        for _ in range(5):
            assert (
                client.post(
                    "/admin/login/",
                    {"username": "synthetic@example.com", "password": "invalid"},
                ).status_code
                == 200
            )
        count = auth.call_count
        assert count == 5
        blocked = client.post(
            "/admin/login/?next=/admin/",
            {"username": "synthetic@example.com", "password": "invalid"},
        )
        assert blocked.status_code == 429
        assert int(blocked["Retry-After"]) > 0
        assert "synthetic@example.com" not in blocked.content.decode()
        assert auth.call_count == count


@pytest.mark.parametrize("entrypoint", ["wsgi", "asgi", "celery"])
def test_AU06_entrypoint_without_settings_is_never_development(entrypoint):
    env = os.environ.copy()
    env.pop("DJANGO_SETTINGS_MODULE", None)
    env.pop("DJANGO_SECRET_KEY", None)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    env["PYTHON_DOTENV_DISABLED"] = "1"
    code = f"import config.{entrypoint}; from django.conf import settings; assert settings.DEBUG is False"
    result = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode != 0
    assert "DJANGO_SECRET_KEY" in result.stderr
    assert "AssertionError" not in result.stderr


@pytest.mark.django_db
def test_admin_legitimate_login_and_csrf(admin_user):
    password = "Synthetic-Staff-Password-721!"
    admin_user.set_password(password)
    admin_user.save()
    client = Client(enforce_csrf_checks=True)
    data = {"username": admin_user.email, "password": password}
    assert client.post("/admin/login/", data).status_code == 403
    assert client.get("/admin/login/").status_code == 200
    data["csrfmiddlewaretoken"] = client.cookies["csrftoken"].value
    assert client.post("/admin/login/", data).status_code == 302
    assert client.get("/admin/").status_code == 200


@pytest.mark.django_db
def test_admin_distinct_buckets_proxy_and_window(client, monkeypatch, settings):
    now = [1000.0]
    monkeypatch.setattr(SimpleRateThrottle, "timer", staticmethod(lambda: now[0]))
    data = {"username": "same@synthetic.example", "password": "invalid"}
    for _ in range(5):
        assert client.post("/admin/login/", data).status_code == 200
    # Both the account and IP are independent constraints.
    assert (
        client.post("/admin/login/", data, REMOTE_ADDR="192.0.2.2").status_code == 429
    )
    assert (
        client.post(
            "/admin/login/", {**data, "username": "other@synthetic.example"}
        ).status_code
        == 429
    )
    assert (
        client.post(
            "/admin/login/",
            {**data, "username": "other@synthetic.example"},
            REMOTE_ADDR="192.0.2.2",
        ).status_code
        == 200
    )
    assert (
        client.post("/admin/login/", data, HTTP_X_FORWARDED_FOR="192.0.2.3").status_code
        == 429
    )
    now[0] += 61
    assert client.post("/admin/login/", data).status_code == 200
    from django.core.cache import cache

    cache.clear()
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "NUM_PROXIES": 1}
    for _ in range(5):
        assert (
            client.post(
                "/admin/login/", data, HTTP_X_FORWARDED_FOR="192.0.2.9"
            ).status_code
            == 200
        )
    assert (
        client.post(
            "/admin/login/",
            {**data, "username": "fresh@synthetic.example"},
            HTTP_X_FORWARDED_FOR="spoofed, 192.0.2.9",
        ).status_code
        == 429
    )
    assert (
        client.post(
            "/admin/login/",
            {**data, "username": "fresh@synthetic.example"},
            HTTP_X_FORWARDED_FOR="192.0.2.10",
        ).status_code
        == 200
    )


@pytest.mark.django_db
def test_admin_disabling_password_also_revokes(admin_client, tenants):
    user = tenants[0].admin
    user.set_password("Synthetic-Original-Password-721!")
    user.save()
    token = Token.objects.get(user=user)
    result = admin_client.post(
        reverse("admin:auth_user_password_change", args=[user.pk]),
        {
            "usable_password": "false",
            "unset-password": "true",
        },
    )
    assert result.status_code == 302
    user.refresh_from_db()
    assert not user.has_usable_password()
    assert not Token.objects.filter(key=token.key).exists()


def startup(entrypoint, **overrides):
    env = os.environ.copy()
    env.update(
        **(
            STORAGE_ENV
            if overrides.get("DJANGO_SETTINGS_MODULE") != "config.settings.development"
            else {}
        ),
        DJANGO_SETTINGS_MODULE="config.settings.production",
        CLARUS_INSTITUTION_AI_RATE="100/hour",
        DJANGO_SECRET_KEY="synthetic-production-configuration-only-" * 3,
        MEDIA_ROOT=str(Path.cwd() / "synthetic-private-media"),
        CELERY_BROKER_URL=RUNTIME_ENV["CELERY_BROKER_URL"],
        CACHE_URL=RUNTIME_ENV["CACHE_URL"],
        CLARUS_REDIS_CA_FILE=RUNTIME_ENV["CLARUS_REDIS_CA_FILE"],
        OPENAI_API_KEY="synthetic-no-network",
        DJANGO_ALLOWED_HOSTS="clarus.example",
        CLARUS_PUBLIC_BASE_URL="https://clarus.example",
        PYTHON_DOTENV_DISABLED="1",
        PYTHONPATH=str(Path(__file__).resolve().parents[1]),
    )
    for key, value in overrides.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    code = f"import config.{entrypoint}; from django.conf import settings; from config import celery_app; print(settings.DEBUG, settings.API_DOCS_ENABLED); print(celery_app.conf.task_serializer)"
    return subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


@pytest.mark.parametrize("entrypoint", ["wsgi", "asgi", "celery"])
def test_entrypoint_explicit_production_and_development(entrypoint):
    result = startup(entrypoint)
    assert result.returncode == 0, result.stderr
    assert "False False" in result.stdout
    result = startup(entrypoint, DJANGO_SETTINGS_MODULE="config.settings.development")
    assert result.returncode == 0, result.stderr
    assert "True True" in result.stdout


@pytest.mark.parametrize(
    "overrides,missing",
    [
        ({"DJANGO_SECRET_KEY": None}, "DJANGO_SECRET_KEY"),
        (
            {"DJANGO_SECRET_KEY": "django-insecure-development-only"},
            "DJANGO_SECRET_KEY",
        ),
        ({"DJANGO_SECRET_KEY": "change-me"}, "DJANGO_SECRET_KEY"),
        ({"DJANGO_DEBUG": "true"}, "DJANGO_DEBUG"),
        ({"CLARUS_DOCUMENT_STORAGE": "filesystem"}, "CLARUS_DOCUMENT_STORAGE"),
        ({"CACHE_URL": None}, "CACHE_URL"),
        ({"CELERY_BROKER_URL": None}, "CELERY_BROKER_URL"),
        ({"OPENAI_API_KEY": None}, "OPENAI_API_KEY"),
    ],
)
def test_production_invalid_settings(overrides, missing):
    result = startup("wsgi", **overrides)
    assert result.returncode != 0
    assert missing in result.stderr


@pytest.mark.django_db
def test_profile_edit_preserves_drf_token(admin_client, tenants):
    user = tenants[0].admin
    key = Token.objects.get(user=user).key
    result = admin_client.post(
        reverse("admin:accounts_user_change", args=[user.pk]),
        {
            "email": user.email,
            "first_name": "Updated",
            "institution": user.institution_id,
            "role": user.role,
            "is_active": "on",
            "date_joined_0": user.date_joined.strftime("%Y-%m-%d"),
            "date_joined_1": user.date_joined.strftime("%H:%M:%S"),
            "_save": "Save",
        },
    )
    assert result.status_code == 302
    assert Token.objects.get(user=user).key == key


@pytest.mark.django_db
def test_admin_unicode_equivalent_account_cannot_rotate_buckets(admin_user, client):
    from django.core.cache import cache

    password = "Synthetic-Staff-Unicode-Password-721!"
    admin_user.set_password(password)
    admin_user.save()
    alias = "".join(
        chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in admin_user.email
    )
    for _ in range(5):
        assert (
            client.post(
                "/admin/login/",
                {"username": admin_user.email, "password": "invalid"},
                REMOTE_ADDR="192.0.2.20",
            ).status_code
            == 200
        )
    blocked = client.post(
        "/admin/login/",
        {"username": alias, "password": password},
        REMOTE_ADDR="192.0.2.21",
    )
    assert blocked.status_code == 429
    cache.clear()
    assert (
        client.post(
            "/admin/login/",
            {"username": alias, "password": password},
            REMOTE_ADDR="192.0.2.21",
        ).status_code
        == 302
    )


@pytest.mark.django_db
def test_admin_cache_error_redacts_post_before_authentication(monkeypatch, settings):
    from django.core.cache import cache
    from django.views.debug import SafeExceptionReporterFilter

    settings.DEBUG = False
    client = Client(raise_request_exception=False)
    password = "SYNTHETIC-MUST-NOT-LEAK-PASSWORD"
    monkeypatch.setattr(
        cache, "get", Mock(side_effect=RuntimeError("synthetic cache outage"))
    )
    with patch("django.contrib.auth.forms.authenticate") as auth:
        response = client.post(
            "/admin/login/", {"username": "synthetic@example.com", "password": password}
        )
    assert response.status_code == 500
    auth.assert_not_called()
    assert password not in response.content.decode()
    filtered = SafeExceptionReporterFilter().get_post_parameters(response.wsgi_request)
    assert filtered["password"] == "********************"
