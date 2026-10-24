from datetime import timedelta
from unittest.mock import patch

import pytest
from apps.institutions.admin import InstitutionAdmin
from apps.institutions.models import Institution
from django.contrib import admin
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_institution_is_registered_and_accessible(admin_client):
    assert isinstance(admin.site.get_model_admin(Institution), InstitutionAdmin)
    response = admin_client.get(reverse("admin:institutions_institution_changelist"))
    assert response.status_code == 200


def test_delete_permission_and_bulk_delete_are_disabled(rf, admin_user):
    request = rf.get("/admin/")
    request.user = admin_user
    model_admin = admin.site.get_model_admin(Institution)
    institution = Institution.objects.create(name="School", slug="school")

    assert not model_admin.has_delete_permission(request)
    assert not model_admin.has_delete_permission(request, institution)
    assert "delete_selected" not in model_admin.get_actions(request)


@pytest.mark.parametrize("method", ["get", "post"])
def test_admin_delete_endpoint_is_denied(admin_client, method):
    institution = Institution.objects.create(name="School", slug="school")
    url = reverse("admin:institutions_institution_delete", args=[institution.pk])

    response = getattr(admin_client, method)(url, {"post": "yes"})

    assert response.status_code == 403
    assert Institution.objects.filter(pk=institution.pk).exists()


def test_deactivate_action_preserves_records_and_only_changes_selection(admin_client):
    selected = [
        Institution.objects.create(name="School A", slug="school-a"),
        Institution.objects.create(name="School B", slug="school-b"),
    ]
    unselected = Institution.objects.create(name="School C", slug="school-c")
    unselected_before = Institution.objects.values().get(pk=unselected.pk)
    selected_timestamps = {item.pk: item.updated_at for item in selected}
    later = max(selected_timestamps.values()) + timedelta(seconds=1)

    with patch("django.utils.timezone.now", return_value=later):
        response = admin_client.post(
            reverse("admin:institutions_institution_changelist"),
            {
                "action": "deactivate_institutions",
                "_selected_action": [institution.pk for institution in selected],
            },
        )

    assert response.status_code == 302
    for institution in selected:
        institution.refresh_from_db()
        assert institution.is_active is False
        assert institution.updated_at == later
        assert institution.updated_at > selected_timestamps[institution.pk]
    unselected.refresh_from_db()
    assert unselected.is_active is True
    assert Institution.objects.values().get(pk=unselected.pk) == unselected_before
    assert Institution.objects.count() == 3
