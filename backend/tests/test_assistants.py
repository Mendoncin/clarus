import pytest
from apps.assistants.models import Assistant
from apps.institutions.models import Institution
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone

pytestmark = pytest.mark.django_db


@pytest.fixture
def institution():
    return Institution.objects.create(name="School", slug="school")


def test_creation_defaults_and_identity(institution):
    before = timezone.now()
    assistant = Assistant.objects.create(institution=institution, name="Helper")
    assistant.refresh_from_db()
    assert assistant.pk is not None
    assert assistant.institution == institution
    assert assistant.is_active is True
    assert assistant.description == assistant.system_prompt == ""
    assert before <= assistant.created_at <= assistant.updated_at <= timezone.now()
    assert str(assistant) == "Helper"
    assert list(institution.assistants.all()) == [assistant]


@pytest.mark.parametrize("fields", [{}, {"institution": None}])
def test_institution_required_by_database(fields):
    with pytest.raises(IntegrityError), transaction.atomic():
        Assistant.objects.create(name="Helper", **fields)
    assert not Assistant.objects.exists()


def test_update_cannot_remove_institution(institution):
    assistant = Assistant.objects.create(institution=institution, name="Helper")
    with pytest.raises(IntegrityError), transaction.atomic():
        Assistant.objects.filter(pk=assistant.pk).update(institution=None)
    assistant.refresh_from_db()
    assert assistant.institution == institution


@pytest.mark.parametrize("operation", ["create", "update"])
def test_empty_name_rejected_by_database(institution, operation):
    assistant = Assistant.objects.create(institution=institution, name="Helper")
    with pytest.raises(IntegrityError), transaction.atomic():
        if operation == "create":
            Assistant.objects.create(institution=institution, name="")
        else:
            Assistant.objects.filter(pk=assistant.pk).update(name="")
    assistant.refresh_from_db()
    assert assistant.name == "Helper"
    assert Assistant.objects.count() == 1


def test_institution_deletion_is_protected(institution):
    Assistant.objects.create(institution=institution, name="Helper")
    with pytest.raises(ProtectedError):
        institution.delete()
    assert Institution.objects.filter(pk=institution.pk).exists()


def test_duplicate_names_allowed_within_and_across_institutions(institution):
    other = Institution.objects.create(name="Other", slug="other")
    for owner in [institution, institution, other]:
        Assistant.objects.create(institution=owner, name="Helper")
    assert Assistant.objects.filter(name="Helper").count() == 3
