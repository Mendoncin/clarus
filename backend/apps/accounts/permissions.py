from rest_framework.permissions import BasePermission

from .models import User


class HasActiveInstitution(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        allowed = bool(
            user
            and user.is_authenticated
            and user.institution_id is not None
            and user.institution.is_active
        )
        if allowed:
            from config.observability.events import bind_http_institution

            bind_http_institution(user.institution_id)
        return allowed


class IsInstitutionAdmin(BasePermission):
    """Role authorization; combine with active institution context and queryset scoping."""

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.role == User.Role.ADMIN)
