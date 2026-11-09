from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest
from apps.conversations.knowledge_gap_domains import CATEGORIES, TAXONOMY_VERSION
from apps.conversations.knowledge_gaps import cohort_metadata
from apps.conversations.models import (
    Conversation,
    KnowledgeGapCaptureEpoch,
    KnowledgeGapMark,
    KnowledgeGapRetentionScope,
    Message,
)
from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER
from apps.institutions.cohort_contributions import cohort_inputs
from django.db import connection
from django.test.utils import CaptureQueriesContext

from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
pytestmark = pytest.mark.django_db
MONTH = date(2026, 10, 1)
START = datetime(2026, 10, 31, 23, 59, tzinfo=UTC)


@pytest.fixture
def prepared_inputs(institution_env):
    from .f05_fixtures import prepare_test_cohorts

    start = datetime(2026, 9, 1, tzinfo=UTC)
    KnowledgeGapCaptureEpoch.objects.update_or_create(
        taxonomy_version=2,
        defaults=dict(
            started_at=start, retention_owned_from=start, retention_integrity_from=start
        ),
    )
    prepare_test_cohorts([t.institution.pk for t in institution_env], through_year=2026)
    return {
        (s.institution_id, s.month, s.cohort_month): s
        for s in KnowledgeGapRetentionScope.objects.filter(prepared_at__isnull=False)
    }


def conversation(tenant):
    return Conversation.objects.create(
        institution=tenant.institution, assistant=tenant.assistant, user=tenant.admin
    )


def message(conv, at, role="user", fallback=False):
    m = Message.objects.create(
        conversation=conv,
        role=role,
        content=INSUFFICIENT_CONTEXT_ANSWER if fallback else "private test content",
    )
    Message.objects.filter(pk=m.pk).update(created_at=at)
    m.created_at = at
    return m


def inputs(tenant, month=MONTH, domains=()):
    return cohort_inputs(
        institution_id=tenant.institution.pk,
        month=month,
        observation_days=7,
        domains=domains,
    )


def test_first_user_not_creation_empty_and_cross_month(institution_env):
    a, b = institution_env
    empty = conversation(a)
    conversation(b)
    assert inputs(a) == {"H": [0, 0, 0], "F": [0, 0], "T": [0] * 5}
    message(empty, START - timedelta(days=1), role="assistant")
    message(empty, START)
    assert inputs(a)["H"] == [1, 0, 0]
    message(empty, START + timedelta(minutes=2))
    assert inputs(a)["H"] == [0, 1, 0]
    assert inputs(a, date(2026, 11, 1))["H"] == [0, 0, 0]
    # USER technical attempts count even if no answer is ever persisted.
    assert inputs(a)["F"] == [0, 0]
    before = inputs(a)
    message(empty, START + timedelta(days=7))
    message(empty, START + timedelta(days=70), role="assistant", fallback=True)
    assert inputs(a) == before
    assert inputs(b)["H"] == [0, 0, 0]


@pytest.mark.parametrize("questions,cell", [(1, 0), (2, 1), (4, 1), (5, 2), (20, 2)])
def test_h_one_cell_and_sensitivity_one(institution_env, questions, cell):
    a, _ = institution_env
    before = inputs(a)
    conv = conversation(a)
    for i in range(questions):
        message(conv, START + timedelta(seconds=i))
    after = inputs(a)
    assert after["H"][cell] == 1
    assert sum(abs(x - y) for x, y in zip(after["H"], before["H"], strict=True)) == 1


def test_f_disjoint_semantics_and_window(institution_env):
    a, _ = institution_env
    for fallback in (False, True):
        conv = conversation(a)
        message(conv, START)
        message(conv, START + timedelta(seconds=1), role="assistant")
        if fallback:
            message(conv, START + timedelta(seconds=2), role="assistant", fallback=True)
            message(conv, START + timedelta(seconds=3), role="assistant", fallback=True)
    assert inputs(a)["F"] == [1, 1]
    extra = conversation(a)
    message(extra, START)
    before = inputs(a)["F"]
    message(extra, START + timedelta(days=7), role="assistant", fallback=True)
    assert inputs(a)["F"] == before
    message(extra, START + timedelta(days=6), role="assistant")
    assert sum(abs(x - y) for x, y in zip(inputs(a)["F"], before, strict=True)) == 1


def test_prospective_metadata_and_no_historical_backfill(institution_env, settings):
    settings.CLARUS_ANALYTICS_COHORT_OBSERVATION_DAYS = 7
    a, _ = institution_env
    conv = conversation(a)
    message(conv, START)
    response = message(conv, START + timedelta(days=1), role="assistant", fallback=True)
    assert cohort_metadata(conv, response) == {
        "cohort_month": MONTH,
        "observation_days": 7,
    }
    response.created_at = START + timedelta(days=7)
    Message.objects.filter(pk=response.pk).update(created_at=response.created_at)
    assert cohort_metadata(conv, response) == {}
    response.created_at = START - timedelta(seconds=1)
    Message.objects.filter(pk=response.pk).update(created_at=response.created_at)
    assert cohort_metadata(conv, response) == {}
    KnowledgeGapMark.objects.create(
        institution=a.institution,
        conversation=conv,
        month=date(2026, 11, 1),
        category="deadlines",
        taxonomy_version=TAXONOMY_VERSION,
    )
    assert inputs(a)["T"] == [0] * 5


@pytest.mark.parametrize("k", range(1, 6))
def test_t_fractional_units_distinct_categories_and_one_statement(
    institution_env, prepared_inputs, k
):
    a, _ = institution_env
    conv = conversation(a)
    message(conv, START)
    domain = SimpleNamespace(assistant_id=a.assistant.pk, categories=tuple(CATEGORIES))
    for code in list(CATEGORIES)[:k] + ["unknown"]:
        KnowledgeGapMark.objects.create(
            institution=a.institution,
            conversation=conv,
            month=MONTH,
            category=code,
            taxonomy_version=TAXONOMY_VERSION,
            cohort_month=MONTH,
            observation_days=7,
            retention_scope=prepared_inputs[a.institution.pk, MONTH, MONTH],
        )
    with CaptureQueriesContext(connection) as queries:
        result = inputs(a, domains=[domain])
    assert len(queries) == 1
    assert sum(result["T"]) == 60
    assert all(x in {0, 60 // k} for x in result["T"])
    assert "private test content" not in str(result)


def test_original_turn_capture_stores_prospective_cohort_without_upgrading_old_mark(
    institution_env, settings, monkeypatch
):
    from apps.conversations import knowledge_gap_domains as domains
    from apps.conversations import knowledge_gaps
    from django.utils import timezone

    from .knowledge_gap_coverage_fixtures import ensure_operational_history

    a, _ = institution_env
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = True
    settings.CLARUS_ANALYTICS_COHORT_OBSERVATION_DAYS = 7
    now = START + timedelta(days=1)
    monkeypatch.setattr(timezone, "now", lambda: now)
    domain = domains.DomainPolicy(
        institution_id=a.institution.pk,
        assistant_id=a.assistant.pk,
        subjects=("a emissão do cartão da biblioteca",),
        categories=tuple(CATEGORIES),
        effective_from=datetime(2026, 9, 1, tzinfo=UTC),
    )
    monkeypatch.setattr(domains, "DOMAIN_POLICIES", (domain,))
    ensure_operational_history(settings)
    question = "Qual é o prazo para a emissão do cartão da biblioteca?"
    for historical in (False, True):
        conv = conversation(a)
        message(conv, START)
        response = message(conv, now, role="assistant", fallback=True)
        if historical:
            old = KnowledgeGapMark.objects.create(
                institution=a.institution,
                conversation=conv,
                month=date(2026, 11, 1),
                category="deadlines",
                taxonomy_version=TAXONOMY_VERSION,
            )
        knowledge_gaps.capture(conversation=conv, question=question, response=response)
        mark = KnowledgeGapMark.objects.get(conversation=conv)
        assert mark.month == date(2026, 11, 1)  # Original D8 event-month scope.
        if historical:
            assert mark.pk == old.pk and mark.cohort_month is None
        else:
            assert mark.cohort_month == MONTH and mark.observation_days == 7
        assert question not in str(mark.__dict__)


def test_exact_upper_cohort_boundary_is_disjoint(institution_env):
    a, _ = institution_env
    boundary = datetime(2026, 11, 1, tzinfo=UTC)
    for first in (boundary - timedelta(microseconds=1), boundary):
        conv = conversation(a)
        message(conv, first)
        message(conv, first + timedelta(seconds=1), role="assistant", fallback=True)
    october = inputs(a)
    november = inputs(a, date(2026, 11, 1))
    assert october["H"] == november["H"] == [1, 0, 0]
    assert october["F"] == november["F"] == [1, 0]
    assert sum(october["H"]) + sum(november["H"]) == 2


def test_theme_outside_authorized_domain_contributes_nothing(
    institution_env, prepared_inputs
):
    a, _ = institution_env
    conv = conversation(a)
    message(conv, START)
    for category in ("deadlines", "requirements"):
        KnowledgeGapMark.objects.create(
            institution=a.institution,
            conversation=conv,
            month=MONTH,
            category=category,
            taxonomy_version=TAXONOMY_VERSION,
            cohort_month=MONTH,
            observation_days=7,
            retention_scope=prepared_inputs[a.institution.pk, MONTH, MONTH],
        )
    domain = SimpleNamespace(assistant_id=a.assistant.pk, categories=("deadlines",))
    result = inputs(a, domains=[domain])
    assert result["T"] == [0, 0, 60, 0, 0]
    assert inputs(a)["T"] == [0] * 5


@pytest.mark.parametrize(
    "first",
    [
        datetime(2026, 12, 31, 23, 59, tzinfo=UTC),
        datetime.fromisoformat("2027-01-01T02:00:00+03:00"),
    ],
)
def test_elapsed_window_utc_year_and_offset_boundaries(institution_env, first):
    a, _ = institution_env
    conv = conversation(a)
    message(conv, first)
    message(conv, first + timedelta(days=7) - timedelta(microseconds=1))
    message(conv, first + timedelta(days=7))
    assert inputs(a, date(2026, 12, 1))["H"] == [0, 1, 0]
    assert inputs(a, date(2027, 1, 1))["H"] == [0, 0, 0]
