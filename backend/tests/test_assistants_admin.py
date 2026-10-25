import pytest
from apps.assistants.models import Assistant
from apps.institutions.models import Institution
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_admin_changelist_and_add_form(admin_client):
    institution = Institution.objects.create(name="School", slug="school")
    assert (
        admin_client.get(reverse("admin:assistants_assistant_changelist")).status_code
        == 200
    )
    response = admin_client.get(reverse("admin:assistants_assistant_add"))
    assert response.status_code == 200
    form = response.context["adminform"].form
    assert institution in form.fields["institution"].queryset
    assert "created_at" not in form.fields and "updated_at" not in form.fields
    assert {"created_at", "updated_at"} <= set(
        response.context["adminform"].readonly_fields
    )


def test_admin_creation_selects_institution(admin_client):
    institution = Institution.objects.create(name="School", slug="school")
    response = admin_client.post(
        reverse("admin:assistants_assistant_add"),
        {
            "name": "Helper",
            "institution": institution.pk,
            "is_active": "on",
            "_save": "Save",
        },
    )
    assert response.status_code == 302
    assert Assistant.objects.get(name="Helper").institution == institution


def test_admin_change_cannot_transfer_institution(admin_client):
    a = Institution.objects.create(name="A", slug="a")
    b = Institution.objects.create(name="B", slug="b")
    assistant = Assistant.objects.create(name="Helper", institution=a)
    url = reverse("admin:assistants_assistant_change", args=[assistant.pk])
    response = admin_client.get(url)
    assert response.status_code == 200
    adminform = response.context["adminform"]
    assert {"institution", "created_at", "updated_at"} <= set(adminform.readonly_fields)
    assert "institution" not in adminform.form.fields
    response = admin_client.post(
        url,
        {
            "name": "Renamed",
            "institution": b.pk,
            "is_active": "on",
            "_save": "Save",
        },
    )
    assert response.status_code == 302
    assistant.refresh_from_db()
    assert assistant.institution == a and assistant.name == "Renamed"
