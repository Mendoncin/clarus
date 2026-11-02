from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower
from django.utils.crypto import salted_hmac

from .managers import UserManager


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "admin", "Institution admin"
        MEMBER = "member", "Member"

    username = None
    email = models.EmailField(unique=True)
    institution = models.ForeignKey(
        "institutions.Institution",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="users",
    )
    role = models.CharField(max_length=6, choices=Role.choices, blank=True, default="")
    session_revocation_id = models.UUIDField(null=True, editable=False)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    def _get_session_auth_hash(self, secret=None):
        # NULL preserves sessions issued before this field existed. Once rotated,
        # every current/fallback-secret hash binds to the durable revocation ID.
        if self.session_revocation_id is None:
            return super()._get_session_auth_hash(secret=secret)
        return salted_hmac(
            "clarus.accounts.User.session_revocation.v1",
            f"{self.password}:{self.session_revocation_id}",
            secret=secret,
            algorithm="sha256",
        ).hexdigest()

    class Meta(AbstractUser.Meta):
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(email=""), name="accounts_email_not_empty"
            ),
            models.CheckConstraint(
                condition=models.Q(email=Lower("email")),
                name="accounts_email_lowercase",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(institution__isnull=True, role="")
                    | models.Q(institution__isnull=False, role__in=["admin", "member"])
                ),
                name="accounts_institution_role_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(institution__isnull=True)
                    | models.Q(is_staff=False, is_superuser=False)
                ),
                name="accounts_institution_no_staff",
            ),
        ]

    def save(self, *args, **kwargs):
        self.email = type(self).objects.normalize_email(self.email)
        super().save(*args, **kwargs)
