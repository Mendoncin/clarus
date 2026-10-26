import pytest
from apps.assistants.models import Assistant
from apps.documents.models import Document
from apps.institutions.models import Institution
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone

pytestmark = pytest.mark.django_db


@pytest.fixture
def assistant():
    institution = Institution.objects.create(name="School", slug="school")
    return Assistant.objects.create(institution=institution, name="Helper")


def test_creation_defaults_and_validation(assistant):
    before = timezone.now()
    document = Document.objects.create(
        institution=assistant.institution, assistant=assistant, name="Guide"
    )
    document.refresh_from_db()
    document.full_clean()
    assert document.status == "pending" and document.description == ""
    assert before <= document.created_at <= document.updated_at <= timezone.now()
    assert str(document) == "Guide"
    assert list(assistant.documents.all()) == [document]
    assert list(assistant.institution.documents.all()) == [document]


@pytest.mark.parametrize(
    "field,value",
    [("institution", None), ("assistant", None), ("name", ""), ("status", "done")],
)
@pytest.mark.parametrize("operation", ["create", "update"])
def test_database_invariants(assistant, field, value, operation):
    document = Document.objects.create(
        institution=assistant.institution, assistant=assistant, name="Guide"
    )
    before = Document.objects.values().get(pk=document.pk)
    with pytest.raises(IntegrityError), transaction.atomic():
        if operation == "create":
            fields = {
                "institution": assistant.institution,
                "assistant": assistant,
                "name": "Guide",
            }
            fields[field] = value
            Document.objects.create(**fields)
        else:
            Document.objects.filter(pk=document.pk).update(**{field: value})
    assert Document.objects.count() == 1
    assert Document.objects.values().get(pk=document.pk) == before


@pytest.mark.parametrize("status", ["pending", "processing", "ready", "failed"])
def test_internal_code_can_persist_lifecycle_vocabulary(assistant, status):
    document = Document.objects.create(
        institution=assistant.institution,
        assistant=assistant,
        name="Guide",
        status=status,
        processed_text="Valid content" if status == "ready" else "",
    )
    document.refresh_from_db()
    assert document.status == status


def test_clean_rejects_cross_institution_assistant(assistant):
    other = Institution.objects.create(name="Other", slug="other")
    document = Document(institution=other, assistant=assistant, name="Guide")
    with pytest.raises(ValidationError) as error:
        document.clean()
    assert "assistant" in error.value.message_dict


@pytest.mark.parametrize("target", ["institution", "assistant"])
def test_relationships_protect_deletion(assistant, target):
    document = Document.objects.create(
        institution=assistant.institution, assistant=assistant, name="Guide"
    )
    with pytest.raises(ProtectedError) as error:
        getattr(document, target).delete()
    # Prove the direct Document FK protects deletion, not just Assistant's FK.
    assert document in error.value.protected_objects
    assert Document.objects.filter(pk=document.pk).exists()
    assert Assistant.objects.filter(pk=assistant.pk).exists()
    assert Institution.objects.filter(pk=assistant.institution_id).exists()


def test_duplicate_names_within_and_across_scopes(assistant):
    other_institution = Institution.objects.create(name="Other", slug="other")
    same_tenant = Assistant.objects.create(
        institution=assistant.institution, name="Second"
    )
    other_tenant = Assistant.objects.create(institution=other_institution, name="Third")
    for scope in [assistant, assistant, same_tenant, other_tenant]:
        Document.objects.create(
            institution=scope.institution, assistant=scope, name="Guide"
        )
    assert Document.objects.filter(name="Guide").count() == 4
