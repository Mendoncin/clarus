"""Institutional management, invitation delivery and adversarial tenant boundaries."""

import re
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

import pytest
from apps.accounts.invitations import invitation_tokens, invitation_url
from apps.accounts.models import User
from apps.assistants.models import Assistant
from apps.institutions.models import Institution
from django.test import Client
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db
URL = "/api/institution/users/"
PASSWORD = "A newly chosen institutional password 731!"
READ_FIELDS = {
    "id",
    "email",
    "first_name",
    "last_name",
    "role",
    "is_active",
    "last_login",
    "date_joined",
}


def api_for(user):
    api = APIClient()
    api.credentials(
        HTTP_AUTHORIZATION=f"Token {Token.objects.get_or_create(user=user)[0].key}"
    )
    return api


@pytest.fixture
def institution_env(settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    tenants = []
    for slug in ("first", "second"):
        institution = Institution.objects.create(name=slug, slug=slug)
        admin = User.objects.create_user(
            f"admin-{slug}@example.com", PASSWORD, institution=institution, role="admin"
        )
        member = User.objects.create_user(
            f"member-{slug}@example.com",
            PASSWORD,
            institution=institution,
            role="member",
        )
        assistant = Assistant.objects.create(
            institution=institution,
            name=slug,
            system_prompt="SECRET",
            widget_allowed_origins=["https://secret.example"],
        )
        tenants.append(
            SimpleNamespace(
                institution=institution,
                admin=admin,
                member=member,
                assistant=assistant,
                api=api_for(admin),
                member_api=api_for(member),
            )
        )
    return tenants


def issued_user(env, **kwargs):
    return User.objects.create_user(
        "invited@example.com", institution=env.institution, role="member", **kwargs
    )


def activation(client, user):
    response = client.get(urlsplit(invitation_url(user)).path)
    assert response.status_code == 302
    assert "definir-senha" in response.url
    assert invitation_tokens.make_token(user) not in response.url
    return response.url


@pytest.mark.parametrize("role", ["member", "admin"])
def test_create_sends_real_test_backend_email_and_never_exposes_token(
    institution_env, role, mailoutbox, caplog
):
    a, _ = institution_env
    response = a.api.post(
        URL,
        {
            "email": "New@Example.COM",
            "first_name": "New",
            "last_name": "Person",
            "role": role,
        },
        format="json",
    )
    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"user", "invitation"}
    assert set(body["user"]) == READ_FIELDS
    user = User.objects.get(pk=body["user"]["id"])
    assert user.role == role and user.institution_id == a.institution.pk
    assert (
        not user.has_usable_password() and not user.is_staff and not user.is_superuser
    )
    assert user.is_active and user.email == "new@example.com"
    assert body["invitation"]["status"] == "handed_off"
    assert len(mailoutbox) == 1 and mailoutbox[0].to == [user.email]
    url = re.search(r"https://[^\s]+", mailoutbox[0].body).group()
    assert url.startswith("https://clarus.example/acesso/")
    assert (
        "acesso/" not in response.content.decode() and "token" not in str(body).lower()
    )
    assert urlsplit(url).path.split("/")[-2] not in caplog.text
    assert "no-store" in response["Cache-Control"]


def test_default_role_and_scoped_safe_reads(institution_env):
    a, b = institution_env
    assert (
        a.api.post(URL, {"email": "default@example.com"}, format="json").json()["user"][
            "role"
        ]
        == "member"
    )
    results = a.api.get(URL, {"institution": b.institution.pk}).json()["results"]
    assert all(set(item) == READ_FIELDS for item in results)
    assert {item["id"] for item in results} == set(
        User.objects.filter(institution=a.institution).values_list("id", flat=True)
    )
    assert a.api.delete(f"{URL}{a.member.pk}/").status_code == 405


@pytest.mark.parametrize(
    "field",
    [
        "institution",
        "institution_id",
        "password",
        "is_staff",
        "is_superuser",
        "groups",
        "user_permissions",
        "is_active",
        "unexpected",
    ],
)
def test_create_forbidden_fields_are_rejected_without_writes(institution_env, field):
    a, _ = institution_env
    before = User.objects.count()
    assert (
        a.api.post(
            URL, {"email": "attack@example.com", field: True}, format="json"
        ).status_code
        == 400
    )
    assert User.objects.count() == before


@pytest.mark.parametrize(
    "field",
    [
        "email",
        "institution",
        "institution_id",
        "password",
        "is_staff",
        "is_superuser",
        "groups",
        "user_permissions",
        "unexpected",
    ],
)
def test_update_forbidden_fields_preserve_all_data(institution_env, field):
    a, _ = institution_env
    before = list(User.objects.values())
    assert (
        a.api.patch(f"{URL}{a.member.pk}/", {field: True}, format="json").status_code
        == 400
    )
    assert list(User.objects.values()) == before


@pytest.mark.parametrize(
    "method,suffix,data",
    [("get", "", {}), ("patch", "", {"role": "admin"}), ("post", "invite/", {})],
)
def test_foreign_user_is_indistinguishable_404(institution_env, method, suffix, data):
    a, b = institution_env
    before = list(User.objects.values())
    response = getattr(a.api, method)(
        f"{URL}{b.member.pk}/{suffix}", data, format="json"
    )
    missing = getattr(a.api, method)(f"{URL}999999999/{suffix}", data, format="json")
    assert response.status_code == missing.status_code == 404
    assert response.json() == missing.json()
    assert list(User.objects.values()) == before


@pytest.mark.parametrize("data", [{"role": "member"}, {"is_active": False}])
def test_self_modification_returns_stable_conflict(institution_env, data):
    a, _ = institution_env
    response = a.api.patch(
        f"{URL}{a.admin.pk}/", {**data, "first_name": "No partial write"}, format="json"
    )
    assert (
        response.status_code == 409
        and response.json()["code"] == "self_modification_forbidden"
    )
    a.admin.refresh_from_db()
    assert a.admin.role == "admin" and a.admin.is_active and a.admin.first_name == ""


def test_profiles_promotion_deactivation_tokens_sessions_reactivation(institution_env):
    a, _ = institution_env
    session = Client()
    session.force_login(a.member)
    token = Token.objects.get(user=a.member)
    response = a.api.patch(
        f"{URL}{a.member.pk}/", {"first_name": "Edited", "role": "admin"}, format="json"
    )
    assert response.status_code == 200 and response.json()["role"] == "admin"
    assert (
        a.api.patch(
            f"{URL}{a.member.pk}/", {"is_active": False}, format="json"
        ).status_code
        == 200
    )
    assert not Token.objects.filter(pk=token.pk).exists()
    assert a.member_api.get("/api/me/").status_code == 401
    assert session.get("/api/me/").status_code == 401
    a.member.refresh_from_db()
    password = a.member.password
    assert (
        a.api.patch(
            f"{URL}{a.member.pk}/", {"is_active": True}, format="json"
        ).status_code
        == 200
    )
    a.member.refresh_from_db()
    assert a.member.password == password


def test_unusable_admin_is_not_operational_replacement(institution_env):
    a, _ = institution_env
    invited = issued_user(a)
    User.objects.filter(pk=invited.pk).update(role="admin")
    api = api_for(invited)
    for data in ({"role": "member"}, {"is_active": False}):
        response = api.patch(f"{URL}{a.admin.pk}/", data, format="json")
        assert (
            response.status_code == 409
            and response.json()["code"] == "last_institution_admin"
        )
    a.admin.refresh_from_db()
    assert a.admin.is_active and a.admin.role == "admin"


def test_duplicate_email_is_generic_across_institutions(institution_env):
    a, b = institution_env
    response = a.api.post(URL, {"email": b.member.email}, format="json")
    assert response.status_code == 400
    assert response.json() == {
        "email": ["Não foi possível criar um usuário com este e-mail."]
    }
    assert b.institution.name not in response.content.decode()


def test_mail_failure_preserves_account_and_allows_controlled_resend(
    institution_env, mailoutbox, caplog
):
    a, _ = institution_env
    with patch(
        "apps.accounts.invitations.EmailMessage.send",
        side_effect=OSError("SMTP SECRET"),
    ):
        response = a.api.post(URL, {"email": "failure@example.com"}, format="json")
    assert (
        response.status_code == 201
        and response.json()["invitation"]["status"] == "delivery_unconfirmed"
    )
    assert "SMTP SECRET" not in response.content.decode() + caplog.text
    user = User.objects.get(email="failure@example.com")
    assert not user.has_usable_password()
    assert (
        a.api.post(f"{URL}{user.pk}/invite/", {}, format="json").json()["status"]
        == "handed_off"
    )
    assert len(mailoutbox) == 1 and mailoutbox[0].to == [user.email]
    with patch("apps.accounts.invitations.EmailMessage.send", return_value=0):
        assert (
            a.api.post(f"{URL}{user.pk}/invite/", {}, format="json").json()["status"]
            == "delivery_unconfirmed"
        )
    assert (
        a.api.post(f"{URL}{a.member.pk}/invite/", {}, format="json").status_code == 409
    )
    assert (
        a.api.post(
            f"{URL}{user.pk}/invite/", {"email": "other@example.com"}, format="json"
        ).status_code
        == 400
    )


def test_activation_requires_csrf_valid_password_and_no_automatic_login(
    institution_env,
):
    a, _ = institution_env
    user = issued_user(a)
    browser = Client(enforce_csrf_checks=True)
    path = activation(browser, user)
    page = browser.get(path)
    assert page.status_code == 200
    assert (
        page["Referrer-Policy"] == "no-referrer" and "no-store" in page["Cache-Control"]
    )
    assert "script-src 'self'" in page["Content-Security-Policy"]
    assert "unsafe-inline" not in page["Content-Security-Policy"]
    assert (
        browser.post(
            path, {"new_password1": PASSWORD, "new_password2": PASSWORD}
        ).status_code
        == 403
    )
    csrf = browser.cookies["csrftoken"].value
    weak = browser.post(
        path,
        {"new_password1": "123", "new_password2": "123", "csrfmiddlewaretoken": csrf},
    )
    assert weak.status_code == 200 and weak.context["form"].errors
    token = invitation_tokens.make_token(user)
    result = browser.post(
        path,
        {
            "new_password1": PASSWORD,
            "new_password2": PASSWORD,
            "csrfmiddlewaretoken": csrf,
        },
    )
    assert result.status_code == 302 and result.url == "/login/"
    user.refresh_from_db()
    assert user.check_password(PASSWORD) and not invitation_tokens.check_token(
        user, token
    )
    assert "_auth_user_id" not in browser.session
    assert not browser.get(path).context["validlink"]


def test_expiration_disabled_user_and_institution_are_not_activated(
    institution_env, settings
):
    a, _ = institution_env
    user = issued_user(a)
    token = invitation_tokens.make_token(user)
    with patch.object(
        invitation_tokens,
        "_now",
        return_value=timezone.now().replace(tzinfo=None)
        + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT + 1),
    ):
        assert not invitation_tokens.check_token(user, token)
    client = Client()
    path = activation(client, user)
    User.objects.filter(pk=user.pk).update(is_active=False)
    assert not client.get(path).context["validlink"]
    user.refresh_from_db()
    assert not user.has_usable_password() and not user.is_active
    User.objects.filter(pk=user.pk).update(is_active=True)
    Institution.objects.filter(pk=a.institution.pk).update(is_active=False)
    assert not client.get(path).context["validlink"]


@pytest.mark.parametrize(
    "base",
    [
        "http://evil.example",
        "https://user:secret@evil.example",
        "https://safe.example/path",
        "https://safe.example?evil=1",
        "//evil.example",
        "",
    ],
)
def test_sensitive_urls_ignore_request_host_and_require_trusted_https(
    institution_env, settings, base, mailoutbox
):
    a, _ = institution_env
    settings.CLARUS_PUBLIC_BASE_URL = base
    result = a.api.post(
        URL,
        {"email": "unconfigured@example.com"},
        format="json",
        HTTP_HOST="testserver",
    )
    assert (
        result.status_code == 201
        and result.json()["invitation"]["status"] == "delivery_unconfirmed"
    )
    assert len(mailoutbox) == 0


def test_member_and_internal_staff_cannot_administer(institution_env):
    a, _ = institution_env
    staff = User.objects.create_user(
        "staff@example.com", PASSWORD, is_staff=True, is_superuser=True
    )
    for api in (a.member_api, api_for(staff)):
        for method, path, data in (
            ("get", URL, {}),
            ("get", "/api/institution/summary/", {}),
            ("get", f"{URL}{a.member.pk}/", {}),
            ("post", URL, {"email": "denied@example.com"}),
            ("patch", f"{URL}{a.member.pk}/", {"role": "admin"}),
            ("post", f"{URL}{a.member.pk}/invite/", {}),
        ):
            assert getattr(api, method)(path, data, format="json").status_code == 403


def test_creation_and_invitation_throttles_share_email_budget(
    institution_env, monkeypatch
):
    from rest_framework.throttling import ScopedRateThrottle

    a, _ = institution_env
    monkeypatch.setattr(
        ScopedRateThrottle,
        "THROTTLE_RATES",
        {
            **ScopedRateThrottle.THROTTLE_RATES,
            "institution_user_creation": "1/hour",
            "institution_invitation": "2/hour",
        },
    )
    assert (
        a.api.post(URL, {"email": "limited@example.com"}, format="json").status_code
        == 201
    )
    assert (
        a.api.post(URL, {"email": "limited2@example.com"}, format="json").status_code
        == 429
    )
    user = User.objects.get(email="limited@example.com")
    assert a.api.post(f"{URL}{user.pk}/invite/", {}, format="json").status_code == 200
    assert a.api.post(f"{URL}{user.pk}/invite/", {}, format="json").status_code == 429


def test_invitation_log_redaction_and_stateless_resend_semantics(institution_env):
    import logging

    from apps.accounts.invitation_logging import RedactInvitationURL

    a, _ = institution_env
    user = issued_user(a)
    url = invitation_url(user)
    record = logging.LogRecord(
        "django.server", logging.INFO, "", 0, '"GET %s HTTP/1.1" 302', (url,), None
    )
    assert RedactInvitationURL().filter(record)
    assert "[redigido]" in record.getMessage()
    token = urlsplit(url).path.split("/")[-2]
    assert token not in record.getMessage()
    assert a.api.post(f"{URL}{user.pk}/invite/", {}, format="json").status_code == 200
    assert invitation_tokens.check_token(user, token)  # Resend is not latest-link-only.


def test_deactivation_preserves_history_and_reactivation_does_not_create_password(
    institution_env,
):
    from apps.conversations.models import Conversation, Feedback, Message

    a, _ = institution_env
    user = issued_user(a)
    conv = Conversation.objects.create(
        institution=a.institution, assistant=a.assistant, user=user
    )
    message = Message.objects.create(
        conversation=conv, role="assistant", content="Historical"
    )
    feedback = Feedback.objects.create(
        institution=a.institution, message=message, rating="positive"
    )
    for active in (False, True):
        assert (
            a.api.patch(
                f"{URL}{user.pk}/", {"is_active": active}, format="json"
            ).status_code
            == 200
        )
        user.refresh_from_db()
        assert (
            not user.has_usable_password() and user.institution_id == a.institution.pk
        )
        assert Conversation.objects.filter(pk=conv.pk).exists()
        assert Feedback.objects.filter(pk=feedback.pk).exists()


def test_expired_invitation_route_and_json_activation_keep_csrf_checks(
    institution_env, settings
):
    a, _ = institution_env
    user = issued_user(a)
    raw_path = urlsplit(invitation_url(user)).path
    with patch.object(
        invitation_tokens,
        "_now",
        return_value=timezone.now().replace(tzinfo=None)
        + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT + 1),
    ):
        expired = Client().get(raw_path)
        assert expired.status_code == 200 and not expired.context["validlink"]
        assert (
            expired["Referrer-Policy"] == "no-referrer"
            and "no-store" in expired["Cache-Control"]
        )
    browser = Client(enforce_csrf_checks=True)
    path = activation(browser, user)
    browser.get(path)
    csrf = browser.cookies["csrftoken"].value
    payload = {"new_password1": PASSWORD, "new_password2": PASSWORD}
    assert (
        browser.post(
            path,
            payload,
            HTTP_ACCEPT="application/json",
            HTTP_ORIGIN="null",
            HTTP_X_CSRFTOKEN=csrf,
        ).status_code
        == 403
    )
    result = browser.post(
        path,
        payload,
        HTTP_ACCEPT="application/json",
        HTTP_ORIGIN="http://testserver",
        HTTP_X_CSRFTOKEN=csrf,
    )
    assert result.status_code == 200 and result.json() == {"activated": True}
    user.refresh_from_db()
    assert user.check_password(PASSWORD)
    assert "_auth_user_id" not in browser.session


def test_confirmation_session_never_persists_plaintext_invitation(institution_env):
    from django.contrib.auth.views import INTERNAL_RESET_SESSION_TOKEN
    from django.contrib.sessions.models import Session

    a, _ = institution_env
    user = issued_user(a)
    original = invitation_url(user)
    raw_token = urlsplit(original).path.split("/")[-2]
    browser = Client()
    response = browser.get(urlsplit(original).path)
    assert response.status_code == 302
    proof = browser.session[INTERNAL_RESET_SESSION_TOKEN]
    assert isinstance(proof, dict) and set(proof) == {"timestamp", "digest"}
    assert raw_token not in str(
        Session.objects.get(session_key=browser.session.session_key).get_decoded()
    )
    assert invitation_tokens.check_token(user, proof)
    assert not invitation_tokens.check_token(user, {**proof, "digest": "0" * 64})
    assert browser.get(response.url).context["validlink"]
    result = browser.post(
        response.url, {"new_password1": PASSWORD, "new_password2": PASSWORD}
    )
    assert result.status_code == 302 and result.url == "/login/"
    user.refresh_from_db()
    assert not invitation_tokens.check_token(user, proof)
