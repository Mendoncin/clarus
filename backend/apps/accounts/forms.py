from django.contrib.auth.forms import (
    AdminPasswordChangeForm,
    AdminUserCreationForm,
    UserChangeForm,
)
from django.db import transaction
from rest_framework.authtoken.models import Token

from .models import User


class AccountCreationForm(AdminUserCreationForm):
    class Meta(AdminUserCreationForm.Meta):
        model = User
        fields = ("email",)
        field_classes = {}


class AccountChangeForm(UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = User
        field_classes = {}


class RevokingAdminPasswordChangeForm(AdminPasswordChangeForm):
    def save(self, commit=True):
        if not commit:
            return super().save(commit=False)
        with transaction.atomic():
            # Serialize with issuance, deactivation and profile edits. Reload so
            # changing a password cannot restore stale role/revocation fields.
            self.user = User.objects.select_for_update().get(pk=self.user.pk)
            user = super().save(commit=True)
            Token.objects.filter(user_id=user.pk).delete()
            return user
