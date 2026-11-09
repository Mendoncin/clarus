"""Synthetic contribution controls; numerical F04 definition is unchanged."""

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest
from apps.conversations.knowledge_gap_domains import CATEGORIES
from apps.conversations.models import KnowledgeGapMark
from apps.institutions.cohort_contributions import cohort_inputs

from .test_cohort_inputs import conversation, message
from .test_cohort_inputs import prepared_inputs as prepared_inputs
from .test_cohort_publication import enabled as enabled_fixture
from .test_f05_retention import pilot as pilot_fixture
from .test_institution_users_api import institution_env as institution_fixture

pilot = pilot_fixture
enabled = enabled_fixture

institution_env = institution_fixture
pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("k", range(1, 6))
def test_duplicate_and_invalid_marks_do_not_amplify_l1(
    institution_env, prepared_inputs, k
):
    from django.db import IntegrityError, transaction

    tenant = institution_env[0]
    month = date(2026, 10, 1)
    conv = conversation(tenant)
    message(conv, datetime(2026, 10, 31, 23, tzinfo=UTC))
    for event_month in (month, date(2026, 11, 1)):
        for category in [*list(CATEGORIES)[:k], "unknown"]:
            KnowledgeGapMark.objects.create(
                institution=tenant.institution,
                conversation=conv,
                month=event_month,
                cohort_month=month,
                observation_days=7,
                taxonomy_version=2,
                category=category,
                retention_scope=prepared_inputs[
                    tenant.institution.pk, event_month, month
                ],
            )
        with pytest.raises(IntegrityError), transaction.atomic():
            KnowledgeGapMark.objects.create(
                institution=tenant.institution,
                conversation=conv,
                month=event_month,
                cohort_month=month,
                observation_days=7,
                taxonomy_version=2,
                category="not_authorized",
                retention_scope=prepared_inputs[
                    tenant.institution.pk, event_month, month
                ],
            )
    domain = SimpleNamespace(
        assistant_id=tenant.assistant.pk, categories=tuple(CATEGORIES)
    )
    result = cohort_inputs(
        institution_id=tenant.institution.pk,
        month=month,
        observation_days=7,
        domains=(domain,),
    )
    assert len(result["T"]) == 5 and sum(result["T"]) == 60
    assert result["T"] == [60 // k if i < k else 0 for i in range(5)]
    assert k * (60 // k) == 60
    assert result["H"] == [1, 0, 0] and result["F"] == [0, 0]


def test_foreign_tenant_and_assistant_do_not_contribute(
    institution_env, prepared_inputs
):
    from apps.assistants.models import Assistant

    tenant, foreign = institution_env
    other = Assistant.objects.create(
        institution=tenant.institution, name="Synthetic unreviewed"
    )
    own = conversation(tenant)
    unrelated = conversation(tenant)
    type(unrelated).objects.filter(pk=unrelated.pk).update(assistant=other)
    foreign_conv = conversation(foreign)
    for conv in (own, unrelated, foreign_conv):
        message(conv, datetime(2026, 10, 31, tzinfo=UTC))
        KnowledgeGapMark.objects.create(
            institution_id=conv.institution_id,
            conversation=conv,
            month=date(2026, 11, 1),
            cohort_month=date(2026, 10, 1),
            observation_days=7,
            taxonomy_version=2,
            category="deadlines",
            retention_scope=prepared_inputs[
                conv.institution_id, date(2026, 11, 1), date(2026, 10, 1)
            ],
        )
    domain = SimpleNamespace(
        assistant_id=tenant.assistant.pk, categories=("deadlines",)
    )
    result = cohort_inputs(
        institution_id=tenant.institution.pk,
        month=date(2026, 10, 1),
        observation_days=7,
        domains=(domain,),
    )
    assert result["T"] == [0, 0, 60, 0, 0]


def test_outside_w_capture_has_no_positive_cohort_contribution(pilot):
    from apps.conversations.knowledge_gaps import capture

    from .test_f05_retention import QUESTION

    tenant, clock = pilot
    first = datetime(2026, 10, 20, tzinfo=UTC)
    clock[0] = first
    conv = conversation(tenant)
    message(conv, first)
    clock[0] = first + timedelta(days=7)
    response = message(conv, clock[0], role="assistant", fallback=True)
    capture(conversation=conv, question=QUESTION, response=response)
    from apps.conversations.knowledge_gap_domains import DOMAIN_POLICIES

    result = cohort_inputs(
        institution_id=tenant.institution.pk,
        month=date(2026, 10, 1),
        observation_days=7,
        domains=DOMAIN_POLICIES,
    )
    assert result["T"] == [0] * 5
