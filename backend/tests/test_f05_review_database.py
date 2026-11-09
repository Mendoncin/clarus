"""Direct PostgreSQL bypass regressions, independent of Python model validation."""

from datetime import UTC, date, datetime

import pytest
from apps.conversations.models import KnowledgeGapMark, KnowledgeGapRetentionScope
from django.db import IntegrityError, connection, transaction

from .test_cohort_inputs import conversation, message
from .test_f05_retention import enabled as enabled
from .test_f05_retention import institution_env as institution_env
from .test_f05_retention import pilot as pilot

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize(
    "table",
    [
        "knowledgegapretentionscope",
        "knowledgegapcaptureepoch",
        "knowledgegapcaptureinterval",
        "knowledgegapmark",
    ],
)
def test_r5_direct_truncate_cascade_rejected(pilot, table):
    # Savepoint guarantees that the pre-hardening reproduction cannot erase the
    # fixture even when TRUNCATE succeeds and the expectation fails.
    with pytest.raises(IntegrityError), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(f'TRUNCATE "conversations_{table}" CASCADE')
        transaction.set_rollback(True)


def test_r5_unauthorized_category_bulk_insert_rejected(pilot):
    tenant, _ = pilot
    conv = conversation(tenant)
    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeGapMark.objects.bulk_create(
            [
                KnowledgeGapMark(
                    institution=tenant.institution,
                    conversation=conv,
                    month=date(2026, 10, 1),
                    category="not_authorized",
                    taxonomy_version=2,
                )
            ]
        )


def test_r5_prospective_mark_requires_prepared_matching_scope(pilot):
    tenant, _ = pilot
    conv = conversation(tenant)
    message(conv, datetime(2026, 10, 1, tzinfo=UTC))
    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeGapMark.objects.create(
            institution=tenant.institution,
            conversation=conv,
            month=date(2026, 10, 1),
            cohort_month=date(2026, 10, 1),
            observation_days=7,
            category="deadlines",
            taxonomy_version=2,
        )
    scope = KnowledgeGapRetentionScope.objects.get(
        institution=tenant.institution,
        month=date(2026, 10, 1),
        cohort_month=date(2026, 10, 1),
    )
    mark = KnowledgeGapMark.objects.create(
        institution=tenant.institution,
        conversation=conv,
        month=date(2026, 10, 1),
        cohort_month=date(2026, 10, 1),
        observation_days=7,
        category="deadlines",
        taxonomy_version=2,
        retention_scope=scope,
    )
    assert mark.pk
    with pytest.raises(IntegrityError), transaction.atomic():
        KnowledgeGapRetentionScope.objects.filter(pk=scope.pk).update(prepared_at=None)


def test_r5_wrong_owner_tenant_taxonomy_and_unprepared_scope_rejected(
    pilot, institution_env
):
    tenant, _ = pilot
    foreign = institution_env[1]
    conv = conversation(tenant)
    message(conv, datetime(2026, 10, 1, tzinfo=UTC))
    own = KnowledgeGapRetentionScope.objects.get(
        institution=tenant.institution,
        month=date(2026, 10, 1),
        cohort_month=date(2026, 10, 1),
    )
    wrong = KnowledgeGapRetentionScope.objects.get(
        institution=tenant.institution,
        month=date(2026, 11, 1),
        cohort_month=date(2026, 11, 1),
    )
    for changes in (
        dict(retention_scope=wrong),
        dict(institution=foreign.institution, retention_scope=own),
        dict(taxonomy_version=3),
        dict(observation_days=6),
    ):
        fields = dict(
            institution=tenant.institution,
            conversation=conv,
            month=date(2026, 10, 1),
            cohort_month=date(2026, 10, 1),
            observation_days=7,
            category="deadlines",
            taxonomy_version=2,
            retention_scope=own,
        )
        fields.update(changes)
        with pytest.raises(IntegrityError), transaction.atomic():
            KnowledgeGapMark.objects.create(**fields)
