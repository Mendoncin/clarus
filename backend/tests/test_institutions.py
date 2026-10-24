from datetime import timedelta
from unittest.mock import patch

import pytest
from apps.institutions.models import Institution
from django.db import IntegrityError, transaction
from django.utils import timezone

pytestmark = pytest.mark.django_db


def test_create_institution():
    before = timezone.now()
    institution = Institution.objects.create(name="Clarus School", slug="clarus-school")
    institution.refresh_from_db()

    assert institution.pk is not None
    assert institution.name == "Clarus School"
    assert institution.slug == "clarus-school"
    assert institution.is_active is True
    assert before <= institution.created_at <= institution.updated_at <= timezone.now()
    assert str(institution) == "Clarus School"


def test_duplicate_names_are_allowed():
    Institution.objects.create(name="School", slug="school-a")
    Institution.objects.create(name="School", slug="school-b")

    assert Institution.objects.filter(name="School").count() == 2


def test_duplicate_slug_is_rejected():
    Institution.objects.create(name="School A", slug="school")

    with pytest.raises(IntegrityError), transaction.atomic():
        Institution.objects.create(name="School B", slug="school")

    assert Institution.objects.filter(slug="school").count() == 1


@pytest.mark.parametrize("slug", ["SCHOOL", "School", ""])
def test_invalid_slug_is_rejected_by_database(slug):
    with pytest.raises(IntegrityError), transaction.atomic():
        Institution.objects.create(name="School", slug=slug)

    assert not Institution.objects.exists()


@pytest.mark.parametrize("slug", ["SCHOOL", "School", ""])
def test_queryset_update_cannot_bypass_slug_constraints(slug):
    institution = Institution.objects.create(name="School", slug="school")

    with pytest.raises(IntegrityError), transaction.atomic():
        Institution.objects.filter(pk=institution.pk).update(slug=slug)

    institution.refresh_from_db()
    assert institution.slug == "school"


def test_save_updates_timestamp_and_preserves_creation_timestamp():
    institution = Institution.objects.create(name="School", slug="school")
    created_at = institution.created_at
    later = institution.updated_at + timedelta(seconds=1)

    with patch("django.utils.timezone.now", return_value=later):
        institution.name = "Renamed School"
        institution.save()

    institution.refresh_from_db()
    assert institution.name == "Renamed School"
    assert institution.updated_at == later
    assert institution.created_at == created_at
