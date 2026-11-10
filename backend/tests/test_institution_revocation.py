"""Real password login: revocation must survive reactivation and dormant browsers."""

import re
from urllib.parse import urlsplit

import pytest
from apps.accounts.invitations import invitation_tokens, invitation_url
from apps.accounts.models import User
from apps.conversations.models import Conversation, Feedback, Message
from django.test import Client

from .test_institution_users_api import PASSWORD, URL, issued_user
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
pytestmark = pytest.mark.django_db


def browser_login(user):
    browser = Client(enforce_csrf_checks=True)
    browser.get("/login/")
    response = browser.post(
        "/login/",
        {
            "username": user.email,
            "password": PASSWORD,
            "csrfmiddlewaretoken": browser.cookies["csrftoken"].value,
        },
    )
    assert response.status_code == 302
    return browser


@pytest.mark.parametrize("role", ["member", "admin"])
def test_old_sessions_and_token_never_revive_after_reactivation(
    institution_env, role, settings
):
    a, b = institution_env
    User.objects.filter(pk=a.member.pk).update(role=role)
    a.member.refresh_from_db()
    browsers = [browser_login(a.member), browser_login(a.member)]
    other = browser_login(b.member)
    conversation = Conversation.objects.create(
        institution=a.institution, assistant=a.assistant, user=a.member
    )
    message = Message.objects.create(
        conversation=conversation, role="assistant", content="Preserved private answer"
    )
    feedback = Feedback.objects.create(
        institution=a.institution, message=message, rating="positive"
    )
    for browser in browsers:
        assert browser.get("/chat/").status_code == 200
        assert browser.get("/api/me/").status_code == 200
        assert browser.get("/painel/").status_code == (200 if role == "admin" else 403)
        assert browser.get("/api/institution/summary/").status_code == (
            200 if role == "admin" else 403
        )
    assert a.api.patch(f"{URL}{a.member.pk}/", {"is_active": False}).status_code == 200
    # A observes revocation while B stays dormant until AFTER reactivation.
    assert browsers[0].get("/chat/").status_code == 302
    assert browsers[0].get("/api/me/").status_code == 401
    assert a.member_api.get("/api/me/").status_code == 401
    assert a.api.patch(f"{URL}{a.member.pk}/", {"is_active": True}).status_code == 200
    for browser in browsers:
        for path in ("/chat/", "/painel/"):
            assert browser.get(path).status_code == 302
        for path in ("/api/me/", "/api/assistants/", "/api/institution/summary/"):
            assert browser.get(path).status_code == 401
    assert a.member_api.get("/api/me/").status_code == 401
    fresh = browser_login(a.member)
    another_fresh = browser_login(a.member)
    assert fresh.get("/chat/").status_code == 200
    assert fresh.get("/api/me/").status_code == 200
    assert another_fresh.get("/api/me/").status_code == 200
    assert fresh.get(f"/api/conversations/{conversation.public_id}/").status_code == 200
    assert fresh.get(f"/api/assistants/{b.assistant.pk}/").status_code == 404
    assert a.api.get(f"/api/conversations/{conversation.public_id}/").status_code == 404
    assert other.get("/chat/").status_code == other.get("/api/me/").status_code == 200
    assert a.api.get("/api/institution/summary/").status_code == 200
    assert Feedback.objects.filter(pk=feedback.pk, message=message).exists()
    a.member.refresh_from_db()
    assert a.member.role == role and a.member.check_password(PASSWORD)
    # Secret rotation must accept fresh sessions via Django's fallback path, while
    # no fallback hash ever omits the durable revocation ID.
    settings.SECRET_KEY_FALLBACKS = [settings.SECRET_KEY]
    settings.SECRET_KEY = "rotated-test-secret"
    assert fresh.get("/api/me/").status_code == 200
    for browser in browsers:
        assert browser.get("/api/me/").status_code == 401


def test_pending_invitation_and_confirmation_proof_never_revive(
    institution_env, mailoutbox
):
    a, _ = institution_env
    user = issued_user(a)
    token = invitation_tokens.make_token(user)
    original = urlsplit(invitation_url(user)).path
    browser = Client(enforce_csrf_checks=True)
    confirmation = browser.get(original).url
    assert browser.get(confirmation).context["validlink"]
    assert invitation_tokens.check_token(user, token)
    for active in (False, True):
        assert a.api.patch(f"{URL}{user.pk}/", {"is_active": active}).status_code == 200
        user.refresh_from_db()
        assert not invitation_tokens.check_token(user, token)
        assert not Client().get(original).context["validlink"]
        assert not browser.get(confirmation).context["validlink"]
        browser.post(
            confirmation,
            {
                "new_password1": PASSWORD,
                "new_password2": PASSWORD,
                "csrfmiddlewaretoken": browser.cookies["csrftoken"].value,
            },
        )
        user.refresh_from_db()
        assert user.is_active == active and not user.has_usable_password()
    assert a.api.post(f"{URL}{user.pk}/invite/", {}).status_code == 200
    fresh_url = re.search(r"https://[^\s]+", mailoutbox[-1].body).group()
    fresh_token = urlsplit(fresh_url).path.split("/")[-2]
    assert fresh_token != token and invitation_tokens.check_token(user, fresh_token)
    confirmation = browser.get(urlsplit(fresh_url).path).url
    assert browser.get(confirmation).context["validlink"]
    response = browser.post(
        confirmation,
        {
            "new_password1": PASSWORD,
            "new_password2": PASSWORD,
            "csrfmiddlewaretoken": browser.cookies["csrftoken"].value,
        },
    )
    assert response.status_code == 302 and response.url == "/login/"
    user.refresh_from_db()
    assert user.check_password(PASSWORD)
    assert not invitation_tokens.check_token(user, fresh_token)
    assert browser_login(user).get("/api/me/").status_code == 200


def test_internal_admin_deactivation_revokes_sessions_tokens_and_invitation(
    institution_env, admin_client
):
    a, _ = institution_env
    user = a.member
    browser = browser_login(user)
    invited = issued_user(a)
    invitation = invitation_tokens.make_token(invited)
    for target in (user, invited):
        for active in (False, True):
            response = admin_client.post(
                f"/admin/accounts/user/{target.pk}/change/",
                {
                    "email": target.email,
                    "institution": a.institution.pk,
                    "role": target.role,
                    "date_joined_0": target.date_joined.strftime("%Y-%m-%d"),
                    "date_joined_1": target.date_joined.strftime("%H:%M:%S"),
                    **({"is_active": "on"} if active else {}),
                    "_save": "Save",
                },
            )
            assert response.status_code == 302
            target.refresh_from_db()
            assert target.is_active == active
            if target.pk == invited.pk:
                assert not invitation_tokens.check_token(target, invitation)
    assert browser.get("/chat/").status_code == 302
    assert browser.get("/api/me/").status_code == 401
    assert a.member_api.get("/api/me/").status_code == 401
    assert browser_login(user).get("/api/me/").status_code == 200


def test_stale_internal_admin_save_preserves_institutional_revocation(institution_env):
    from apps.accounts.admin import AccountAdmin
    from django.contrib import admin

    a, _ = institution_env
    browser = browser_login(a.member)
    stale = User.objects.get(pk=a.member.pk)
    for active in (False, True):
        assert (
            a.api.patch(f"{URL}{stale.pk}/", {"is_active": active}).status_code == 200
        )
    marker = User.objects.get(pk=stale.pk).session_revocation_id
    assert marker is not None and stale.session_revocation_id is None
    stale.first_name = "Internal operator edit"
    AccountAdmin(User, admin.site).save_model(None, stale, None, change=True)
    stale.refresh_from_db()
    assert (
        stale.session_revocation_id == marker
        and stale.first_name == "Internal operator edit"
    )
    assert browser.get("/api/me/").status_code == 401
