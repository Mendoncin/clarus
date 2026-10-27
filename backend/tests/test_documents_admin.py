from types import SimpleNamespace
from unittest.mock import patch

import pytest
from apps.assistants.models import Assistant
from apps.documents import processing, tasks
from apps.documents.models import Document
from apps.institutions.models import Institution
from django.contrib import admin
from django.urls import reverse

from .test_document_processing import attach

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("mock_index_publication")]


@pytest.fixture
def scope():
    a = Institution.objects.create(name="A", slug="a")
    b = Institution.objects.create(name="B", slug="b")
    assistants = [
        Assistant.objects.create(name=f"Helper {index}", institution=owner)
        for index, owner in enumerate([a, a, b])
    ]
    document = Document.objects.create(
        name="Guide", institution=a, assistant=assistants[0]
    )
    return SimpleNamespace(a=a, b=b, assistants=assistants, document=document)


def test_admin_pages_and_readonly_fields(admin_client, scope):
    assert (
        admin_client.get(reverse("admin:documents_document_changelist")).status_code
        == 200
    )
    for name, args in [("add", []), ("change", [scope.document.pk])]:
        response = admin_client.get(
            reverse(f"admin:documents_document_{name}", args=args)
        )
        assert response.status_code == 200
        adminform = response.context["adminform"]
        assert {
            "status",
            "processing_error",
            "processed_at",
            "created_at",
            "updated_at",
        } <= set(adminform.readonly_fields)
        assert (
            not {
                "status",
                "processing_error",
                "processed_at",
                "processed_text",
                "processing_generation",
                "processing_attempt",
                "created_at",
                "updated_at",
            }
            & adminform.form.fields.keys()
        )
        assert "assistant" in adminform.form.fields
        assert ("institution" in adminform.form.fields) is (name == "add")


def test_admin_creation_cannot_set_status(admin_client, scope):
    response = admin_client.post(
        reverse("admin:documents_document_add"),
        {
            "name": "New guide",
            "institution": scope.a.pk,
            "assistant": scope.assistants[0].pk,
            "status": "ready",
            "_save": "Save",
        },
    )
    assert response.status_code == 302
    doc = Document.objects.get(name="New guide")
    assert doc.institution == scope.a and doc.status == "pending"


@pytest.mark.parametrize("operation", ["add", "change"])
def test_admin_rejects_cross_tenant_pair_without_saving(admin_client, scope, operation):
    args = [] if operation == "add" else [scope.document.pk]
    before = list(Document.objects.values())
    response = admin_client.post(
        reverse(f"admin:documents_document_{operation}", args=args),
        {
            "name": "Must not save",
            "institution": scope.a.pk,
            "assistant": scope.assistants[2].pk,
            "_save": "Save",
        },
    )
    assert response.status_code == 200
    assert "assistant" in response.context["adminform"].form.errors
    assert list(Document.objects.values()) == before


def test_admin_allows_same_tenant_move_but_not_institution_or_status_change(
    admin_client, scope
):
    response = admin_client.post(
        reverse("admin:documents_document_change", args=[scope.document.pk]),
        {
            "name": "Renamed",
            "institution": scope.b.pk,
            "assistant": scope.assistants[1].pk,
            "status": "failed",
            "_save": "Save",
        },
    )
    assert response.status_code == 302
    scope.document.refresh_from_db()
    assert scope.document.name == "Renamed"
    assert scope.document.institution == scope.a
    assert scope.document.assistant == scope.assistants[1]
    assert scope.document.status == "pending"


def test_admin_metadata_edit_does_not_interfere_with_claim(
    admin_client, scope, django_capture_on_commit_callbacks
):
    document = scope.document
    attached = attach(document)
    _, attempt = processing._claim(document.pk, attached.pk, 0)
    with patch.object(
        tasks.process_document, "delay", side_effect=RuntimeError("broker down")
    ) as publish:
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            response = admin_client.post(
                reverse("admin:documents_document_change", args=[document.pk]),
                {
                    "name": "Renamed",
                    "description": "Updated",
                    "assistant": scope.assistants[1].pk,
                    "processing_generation": 999,
                    "processing_attempt": 999,
                    "file-TOTAL_FORMS": 1,
                    "file-INITIAL_FORMS": 1,
                    "file-0-id": attached.pk,
                    "file-0-document": document.pk,
                    "_save": "Save",
                },
            )
        assert response.status_code == 302
        assert callbacks == []
        publish.assert_not_called()
    document.refresh_from_db()
    assert (document.processing_generation, document.processing_attempt) == (0, attempt)
    assert processing._finalize(document.pk, attached.pk, 0, attempt, "content") == 1
    document.refresh_from_db()
    assert document.status == "ready" and document.processed_text == "content"
    assert document.name == "Renamed" and document.description == "Updated"
    assert document.assistant_id == scope.assistants[1].pk


def test_stale_admin_instance_cannot_overwrite_completed_processing(scope):
    document = scope.document
    attached = attach(document)
    _, attempt = processing._claim(document.pk, attached.pk, 0)
    document.refresh_from_db()
    assert processing._finalize(document.pk, attached.pk, 0, attempt, "content") == 1
    document.name = "Renamed from stale form"
    admin.site._registry[Document].save_model(None, document, None, change=True)
    document.refresh_from_db()
    assert document.status == "ready" and document.processed_text == "content"
    assert document.name == "Renamed from stale form"
    assert (document.processing_generation, document.processing_attempt) == (0, attempt)
