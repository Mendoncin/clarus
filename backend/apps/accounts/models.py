from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower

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

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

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
