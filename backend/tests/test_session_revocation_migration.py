"""Populated upgrade preserves passwords, sessions, invitations and owned records."""

import pytest
from django.contrib.auth.hashers import make_password
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.contrib.sessions.backends.db import SessionStore
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import Client
from django.utils.crypto import salted_hmac


@pytest.mark.django_db(transaction=True)
def test_populated_revocation_upgrade_preserves_existing_authentication_and_history():
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    before = [
        (app, "0001_initial") if app == "accounts" else (app, name)
        for app, name in latest
    ]
    try:
        executor.migrate(before)
        old = executor.loader.project_state(before).apps
        institution = old.get_model("institutions", "Institution").objects.create(
            name="Existing", slug="existing-revocation"
        )
        assistant = old.get_model("assistants", "Assistant").objects.create(
            institution=institution, name="Existing assistant"
        )
        password = make_password("Existing chosen password 731!")
        user = old.get_model("accounts", "User").objects.create(
            institution=institution,
            email="existing-revocation@example.com",
            role="member",
            password=password,
        )
        invited = old.get_model("accounts", "User").objects.create(
            institution=institution,
            email="existing-invitation@example.com",
            role="member",
            password=make_password(None),
        )
        inactive = old.get_model("accounts", "User").objects.create(
            institution=institution,
            email="inactive-before-upgrade@example.com",
            role="member",
            password=password,
            is_active=False,
        )
        conversation = old.get_model("conversations", "Conversation").objects.create(
            institution=institution, assistant=assistant, user=user
        )
        message = old.get_model("conversations", "Message").objects.create(
            conversation=conversation, role="assistant", content="Existing answer"
        )
        feedback = old.get_model("conversations", "Feedback").objects.create(
            institution=institution,
            message=message,
            rating="positive",
            comment="Existing feedback",
        )
        token = old.get_model("authtoken", "Token").objects.create(
            user=user, key="a" * 40
        )
        auth_hash = salted_hmac(
            "django.contrib.auth.models.AbstractBaseUser.get_session_auth_hash",
            password,
            algorithm="sha256",
        ).hexdigest()
        session = SessionStore()
        session.update(
            {
                "_auth_user_id": str(user.pk),
                "_auth_user_backend": "django.contrib.auth.backends.ModelBackend",
                "_auth_user_hash": auth_hash,
            }
        )
        session.save()

        class LegacyInvitationTokens(PasswordResetTokenGenerator):
            key_salt = "clarus.accounts.initial_invitation.v1"

            def _make_hash_value(self, user, timestamp):
                login = (
                    ""
                    if user.last_login is None
                    else user.last_login.replace(microsecond=0, tzinfo=None)
                )
                return f"{user.pk}{user.password}{login}{timestamp}{user.email}{user.institution_id}:{user.is_active}:{user.role}"

        invitation = LegacyInvitationTokens().make_token(invited)
        executor = MigrationExecutor(connection)
        executor.migrate(latest)
        from apps.accounts.invitations import invitation_tokens
        from apps.accounts.models import User
        from apps.conversations.models import Conversation, Feedback, Message
        from rest_framework.authtoken.models import Token

        current = User.objects.get(pk=user.pk)
        inactive_current = User.objects.get(pk=inactive.pk)
        assert inactive_current.session_revocation_id is not None
        assert not inactive_current.is_active and inactive_current.password == password
        User.objects.filter(pk=inactive.pk).update(is_active=True)
        inactive_current.refresh_from_db()
        assert inactive_current.get_session_auth_hash() != auth_hash
        assert current.session_revocation_id is None and current.password == password
        assert current.check_password("Existing chosen password 731!")
        assert current.get_session_auth_hash() == auth_hash
        assert invitation_tokens.check_token(
            User.objects.get(pk=invited.pk), invitation
        )
        browser = Client()
        browser.cookies["sessionid"] = session.session_key
        assert (
            browser.get("/chat/").status_code
            == browser.get("/api/me/").status_code
            == 200
        )
        assert Token.objects.get(user=current).key == token.key
        assert (
            Conversation.objects.get(pk=conversation.pk).created_at
            == conversation.created_at
        )
        assert Message.objects.get(pk=message.pk).content == "Existing answer"
        assert Feedback.objects.get(pk=feedback.pk).comment == "Existing feedback"
    finally:
        MigrationExecutor(connection).migrate(latest)
