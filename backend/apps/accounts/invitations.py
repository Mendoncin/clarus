"""Purpose-bound, stateless first-access invitations. No administrative token output."""

from hashlib import sha256
from hmac import compare_digest
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import EmailMessage
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import base36_to_int, urlsafe_base64_encode


class InvitationTokenGenerator(PasswordResetTokenGenerator):
    key_salt = "clarus.accounts.initial_invitation.v1"

    def _make_hash_value(self, user, timestamp):
        value = (
            super()._make_hash_value(user, timestamp)
            + f"{user.institution_id}:{user.is_active}:{user.role}"
        )
        if user.session_revocation_id is not None:
            value += f":{user.session_revocation_id}"
        return value

    @staticmethod
    def session_proof(token):
        """Keep only a one-way proof in Django's persisted confirmation session."""
        return {
            "timestamp": base36_to_int(token.split("-", 1)[0]),
            "digest": sha256(token.encode()).hexdigest(),
        }

    def check_token(self, user, token):
        if not eligible(user):
            return False
        if isinstance(token, dict):
            # PasswordResetConfirmView passes its session value here. A proof is
            # never accepted from the public URL, whose token is always a string.
            timestamp, digest = token.get("timestamp"), token.get("digest")
            if (
                type(timestamp) is not int
                or timestamp < 0
                or not isinstance(digest, str)
            ):
                return False
            for secret in [self.secret, *self.secret_fallbacks]:
                candidate = self._make_token_with_timestamp(user, timestamp, secret)
                if compare_digest(sha256(candidate.encode()).hexdigest(), digest):
                    return super().check_token(user, candidate)
            return False
        return super().check_token(user, token)


invitation_tokens = InvitationTokenGenerator()


def eligible(user):
    return bool(
        user
        and user.is_active
        and user.institution_id
        and user.institution.is_active
        and user.role in ("admin", "member")
        and not user.is_staff
        and not user.is_superuser
        and not user.has_usable_password()
    )


def invitation_url(user):
    base = settings.CLARUS_PUBLIC_BASE_URL
    parsed = urlsplit(base)
    loopback = settings.DEBUG and parsed.hostname in ("localhost", "127.0.0.1")
    if (
        not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
        or (parsed.scheme != "https" and not (loopback and parsed.scheme == "http"))
    ):
        raise ImproperlyConfigured(
            "Configure uma URL pública Clarus confiável com HTTPS."
        )
    return base.rstrip("/") + reverse(
        "web:activate",
        kwargs={
            "uidb64": urlsafe_base64_encode(force_bytes(user.pk)),
            "token": invitation_tokens.make_token(user),
        },
    )


def send_invitation(user):
    """A handoff is confirmed only when the configured backend returns one send.

    SMTP acceptance is not proof of inbox delivery. Never log exceptions here:
    backend exceptions can contain the sensitive message or SMTP credentials.
    """
    try:
        url = invitation_url(user)
        message = EmailMessage(
            subject="Clarus — convite para primeiro acesso",
            body=(
                "Você recebeu um convite para acessar o Clarus.\n"
                "Defina sua senha pelo link abaixo. Não compartilhe este link.\n\n"
                f"{url}\n\n"
                f"Validade: {settings.PASSWORD_RESET_TIMEOUT // 3600} horas. "
                "Se não esperava este convite, ignore esta mensagem."
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[user.email],
        )
        sent = message.send() == 1
    except Exception:
        sent = False
    return {
        "status": "handed_off" if sent else "delivery_unconfirmed",
        "detail": (
            "Convite entregue ao serviço de e-mail configurado. Verifique também a pasta de spam."
            if sent
            else "Conta preservada. A entrega do convite não foi confirmada. Utilize Reenviar convite; não crie outra conta."
        ),
    }
