import pytest
from apps.accounts.models import User
from apps.institutions.models import Institution
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.migrations.recorder import MigrationRecorder
from django.db.models.deletion import ProtectedError

pytestmark = pytest.mark.django_db


def test_fresh_database_migration_graph_and_no_model_drift():
    applied = MigrationRecorder.Migration.objects.values_list("app", "name")
    assert ("accounts", "0001_initial") in applied
    assert ("institutions", "0001_initial") in applied
    assert ("admin", "0001_initial") in applied
    assert ("authtoken", "0004_alter_tokenproxy_options") in applied
    call_command("makemigrations", check=True, dry_run=True, verbosity=0)


def test_create_user_normalizes_email_and_hashes_password():
    user = User.objects.create_user("Person@EXAMPLE.COM", "test-password")
    user.refresh_from_db()
    assert user.email == "person@example.com"
    assert user.password != "test-password"
    assert user.check_password("test-password")
    assert not user.is_staff and not user.is_superuser
    assert user.institution is None and user.role == ""
    assert User.objects.get_by_natural_key("PERSON@Example.Com") == user


def test_no_password_is_unusable():
    assert not User.objects.create_user("user@example.com").has_usable_password()


@pytest.mark.parametrize("email", ["", None])
def test_manager_requires_email(email):
    with pytest.raises(ValueError):
        User.objects.create_user(email)


def test_case_variant_duplicate_is_rejected():
    User.objects.create_user("Person@EXAMPLE.COM")
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user("PERSON@example.com")
    assert User.objects.count() == 1


@pytest.mark.parametrize("email", ["PERSON@example.com", "Person@Example.Com", ""])
@pytest.mark.parametrize("operation", ["update", "bulk_create"])
def test_database_rejects_invalid_email_bypassing_save(email, operation):
    user = User.objects.create_user("person@example.com")
    with pytest.raises(IntegrityError), transaction.atomic():
        if operation == "update":
            User.objects.filter(pk=user.pk).update(email=email)
        else:
            User.objects.bulk_create([User(email=email)])
    user.refresh_from_db()
    assert user.email == "person@example.com"
    assert User.objects.count() == 1


def test_normal_save_normalizes_email():
    user = User.objects.create(email="Person@EXAMPLE.COM")
    user.refresh_from_db()
    assert user.email == "person@example.com"


def test_create_superuser():
    user = User.objects.create_superuser("Operator@EXAMPLE.COM", "test-password")
    assert user.is_staff and user.is_superuser
    assert user.institution is None and user.role == ""
    assert user.email == "operator@example.com"
    assert user.check_password("test-password")


@pytest.mark.parametrize("flag", ["is_staff", "is_superuser"])
def test_create_superuser_rejects_incompatible_flags(flag):
    with pytest.raises(ValueError, match=flag):
        User.objects.create_superuser("operator@example.com", **{flag: False})


@pytest.mark.parametrize(
    "has_institution,role,flags",
    [
        (True, "", {}),
        (True, "other", {}),
        (False, "admin", {}),
        (False, "member", {}),
        (False, "other", {}),
        (True, "admin", {"is_staff": True}),
        (True, "member", {"is_superuser": True}),
    ],
)
def test_database_rejects_invalid_institutional_state(has_institution, role, flags):
    institution = Institution.objects.create(name="School", slug="school")
    user = User.objects.create_user("user@example.com")
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.filter(pk=user.pk).update(
            institution=institution if has_institution else None, role=role, **flags
        )
    user.refresh_from_db()
    assert user.institution is None and user.role == ""
    assert not user.is_staff and not user.is_superuser


@pytest.mark.parametrize("role", [User.Role.ADMIN, User.Role.MEMBER])
def test_institutional_user_and_protected_institution(role):
    institution = Institution.objects.create(name="School", slug="school")
    user = User.objects.create_user(
        "user@example.com", institution=institution, role=role
    )
    assert list(institution.users.all()) == [user]
    assert not user.is_staff and not user.is_superuser
    with pytest.raises(ProtectedError):
        institution.delete()
    assert Institution.objects.filter(pk=institution.pk).exists()
