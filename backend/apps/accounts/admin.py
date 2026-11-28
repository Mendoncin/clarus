from uuid import uuid4

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.db import transaction
from rest_framework.authtoken.models import Token

from .forms import (
    AccountChangeForm,
    AccountCreationForm,
    RevokingAdminPasswordChangeForm,
)
from .models import User


@admin.register(User)
class AccountAdmin(UserAdmin):
    change_password_form = RevokingAdminPasswordChangeForm
    form = AccountChangeForm
    add_form = AccountCreationForm
    ordering = ("email",)
    list_display = (
        "email",
        "first_name",
        "last_name",
        "institution",
        "role",
        "is_staff",
    )
    search_fields = ("email", "first_name", "last_name")
    list_filter = ("is_staff", "is_superuser", "is_active", "role")
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal info", {"fields": ("first_name", "last_name")}),
        ("Institution", {"fields": ("institution", "role")}),
        (
            "Permissions",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "institution",
                    "role",
                    "usable_password",
                    "password1",
                    "password2",
                ),
            },
        ),
    )

    def save_model(self, request, obj, form, change):
        if not change:
            return super().save_model(request, obj, form, change)
        with transaction.atomic():
            # Internal/global operators retain their existing authority. Lock only
            # User (never acquire Institution afterward) and preserve the current
            # marker even if this form loaded before institutional revocation.
            current = User.objects.select_for_update().get(pk=obj.pk)
            obj.session_revocation_id = current.session_revocation_id
            # Password is read-only in this form; its separate change flow or an
            # invitation redemption may have committed since form construction.
            obj.password = current.password
            if current.is_active and not obj.is_active:
                obj.session_revocation_id = uuid4()
            super().save_model(request, obj, form, change)
            if not obj.is_active:
                Token.objects.filter(user_id=obj.pk).delete()
