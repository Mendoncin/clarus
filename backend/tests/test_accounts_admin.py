import pytest
from apps.accounts.admin import AccountAdmin
from apps.accounts.models import User
from apps.institutions.models import Institution
from django.contrib import admin
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_email_user_admin_pages(admin_client):
    user = User.objects.create_user("user@example.com")
    model_admin = admin.site.get_model_admin(User)
    assert isinstance(model_admin, AccountAdmin)
    for name, args in [
        ("changelist", []),
        ("add", []),
        ("change", [user.pk]),
    ]:
        response = admin_client.get(reverse(f"admin:accounts_user_{name}", args=args))
        assert response.status_code == 200
        if name != "changelist":
            assert "username" not in response.context["adminform"].form.fields


def test_admin_creates_institutional_user_with_normalized_email(admin_client):
    institution = Institution.objects.create(name="School", slug="school")
    response = admin_client.post(
        reverse("admin:accounts_user_add"),
        {
            "email": "Member@EXAMPLE.COM",
            "institution": institution.pk,
            "role": "member",
            "usable_password": "true",
            "password1": "Safe-Test-Password-182!",
            "password2": "Safe-Test-Password-182!",
            "_save": "Save",
        },
    )
    assert response.status_code == 302
    user = User.objects.get(email="member@example.com")
    assert user.check_password("Safe-Test-Password-182!")
    assert user.institution == institution and user.role == "member"
    assert not user.is_staff and not user.is_superuser


def test_admin_can_manage_institution_and_role(admin_client):
    user = User.objects.create_user("member@example.com")
    institution = Institution.objects.create(name="School", slug="school")
    response = admin_client.post(
        reverse("admin:accounts_user_change", args=[user.pk]),
        {
            "email": "Member@EXAMPLE.COM",
            "first_name": "Updated",
            "last_name": "User",
            "institution": institution.pk,
            "role": "admin",
            "is_active": "on",
            "date_joined_0": user.date_joined.strftime("%Y-%m-%d"),
            "date_joined_1": user.date_joined.strftime("%H:%M:%S"),
            "_save": "Save",
        },
    )
    assert response.status_code == 302
    user.refresh_from_db()
    assert user.email == "member@example.com"
    assert user.first_name == "Updated"
    assert user.institution == institution and user.role == "admin"
    assert not user.is_staff and not user.is_superuser


def test_admin_form_rejects_invalid_institutional_state(admin_client):
    institution = Institution.objects.create(name="School", slug="school")
    response = admin_client.post(
        reverse("admin:accounts_user_add"),
        {
            "email": "member@example.com",
            "institution": institution.pk,
            "role": "",
            "usable_password": "false",
            "_save": "Save",
        },
    )
    assert response.status_code == 200
    assert response.context["adminform"].form.errors
    assert not User.objects.filter(email="member@example.com").exists()


def test_institution_admin_cannot_access_django_admin(client):
    user = User.objects.create_user(
        "admin@example.com",
        "test-password",
        institution=Institution.objects.create(name="School", slug="school"),
        role="admin",
    )
    assert not user.is_staff
    response = client.post(
        reverse("admin:login"),
        {
            "username": user.email,
            "password": "test-password",
            "next": "/admin/",
        },
    )
    assert response.status_code == 200
    assert response.context["form"].errors
    client.force_login(user)
    assert client.get(reverse("admin:index")).status_code == 302
