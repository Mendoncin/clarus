"""Parent-row serialization for every institutional role/activation write."""

from uuid import uuid4

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from apps.institutions.models import Institution

from .models import User


class AdministrationConflict(APIException):
    status_code = 409

    def __init__(self, code, detail):
        super().__init__({"code": code, "detail": detail})


def locked_administrator(institution_id, actor_id):
    """Call inside atomic, before target locks. Never authorize a stale request.user."""
    institution = get_object_or_404(
        Institution.objects.select_for_update(), pk=institution_id
    )
    actor = User.objects.filter(institution_id=institution_id, pk=actor_id).first()
    if not (
        institution.is_active
        and actor
        and actor.is_active
        and actor.role == User.Role.ADMIN
        and not actor.is_staff
        and not actor.is_superuser
    ):
        raise PermissionDenied("Acesso administrativo indisponível.")
    return institution


def create_institution_user(*, institution_id, actor_id, data):
    try:
        with transaction.atomic():
            locked_administrator(institution_id, actor_id)
            return User.objects.create_user(
                **data,
                institution_id=institution_id,
                password=None,
                is_staff=False,
                is_superuser=False,
            )
    except IntegrityError as error:
        # Only email uniqueness violations are a domain rejection, including races.
        if getattr(error.__cause__, "sqlstate", None) != "23505":
            raise
        raise ValidationError(
            {"email": ["Não foi possível criar um usuário com este e-mail."]}
        ) from None


def update_institution_user(*, institution_id, actor_id, target_id, data):
    with transaction.atomic():
        locked_administrator(institution_id, actor_id)
        target = get_object_or_404(
            User.objects.filter(institution_id=institution_id).select_for_update(),
            pk=target_id,
        )
        if target.pk == actor_id and (
            data.get("role", target.role) != User.Role.ADMIN
            or not data.get("is_active", target.is_active)
        ):
            raise AdministrationConflict(
                "self_modification_forbidden",
                "Você não pode remover seu próprio acesso administrativo.",
            )
        reducing = (
            target.is_active
            and target.role == User.Role.ADMIN
            and (
                not data.get("is_active", target.is_active)
                or data.get("role", target.role) != User.Role.ADMIN
            )
        )
        if reducing:
            remaining = User.objects.filter(
                institution_id=institution_id,
                role=User.Role.ADMIN,
                is_active=True,
                is_staff=False,
                is_superuser=False,
            ).exclude(pk=target.pk)
            # Django's unusable-password marker is checked by its public method.
            if not any(
                user.has_usable_password() for user in remaining.only("password")
            ):
                raise AdministrationConflict(
                    "last_institution_admin",
                    "É necessário manter um administrador ativo com senha definida.",
                )
        fields = list(data)
        if target.is_active and data.get("is_active") is False:
            # Atomic with deactivation under Institution -> User locks. A stale
            # login/session save cannot mint the new hash, even after reactivation.
            target.session_revocation_id = uuid4()
            fields.append("session_revocation_id")
        for field, value in data.items():
            setattr(target, field, value)
        if data:
            target.save(update_fields=fields)
        if not target.is_active:
            Token.objects.filter(user_id=target.pk).delete()
        return target
