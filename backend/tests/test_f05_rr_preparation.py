"""RR-4 application and database enforcement are deliberately tested separately."""

from datetime import UTC, date, datetime
from unittest.mock import Mock

import pytest
from apps.conversations import knowledge_gaps, turns
from apps.conversations.models import (
    KnowledgeGapCaptureEpoch,
    KnowledgeGapCaptureInterval,
    KnowledgeGapMark,
    KnowledgeGapRetentionScope,
)
from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER, RAGResult
from apps.institutions import cohort_reporting as reporting
from apps.institutions.cohort_contributions import cohort_inputs
from apps.institutions.models import AnalyticsCohortRelease, AnalyticsCohortSnapshot
from django.db import IntegrityError, connection, transaction

from .analytics_db_owner import owner_maintenance
from .test_cohort_inputs import conversation
from .test_f05_retention import QUESTION, add_mark
from .test_f05_retention import enabled as enabled
from .test_f05_retention import institution_env as institution_env
from .test_f05_retention import pilot as pilot

pytestmark = pytest.mark.django_db(transaction=True)
MONTH = date(2029, 1, 1)  # Outside pilot's explicitly prepared test cohorts.


def preparation_history():
    return [
        list(m.objects.order_by("pk").values())
        for m in (
            KnowledgeGapCaptureEpoch,
            KnowledgeGapCaptureInterval,
            KnowledgeGapRetentionScope,
        )
    ]


def test_rr4_real_turn_without_preparation_rejects_before_classifier_even_without_trigger(
    pilot, monkeypatch
):
    tenant, clock = pilot
    clock[0] = datetime(2029, 1, 2, tzinfo=UTC)
    assert not KnowledgeGapRetentionScope.objects.filter(cohort_month=MONTH).exists()
    conv = conversation(tenant)
    classifier = Mock(side_effect=AssertionError("Unprepared capture classified"))
    monkeypatch.setattr(knowledge_gaps, "classify", classifier)
    monkeypatch.setattr(
        turns,
        "answer_question",
        lambda **kwargs: RAGResult(
            "insufficient_context", INSUFFICIENT_CONTEXT_ANSWER, (), None, None
        ),
    )
    before = preparation_history()
    state_before = reporting.thematic_period_state(
        institution_id=tenant.institution.pk,
        month=MONTH,
        now=datetime(2029, 2, 9, tzinfo=UTC),
    )
    # Disposable test DBA action. A surviving DB trigger cannot hide a missing
    # application check (the review's MD mutation). Restored in finally.
    with owner_maintenance(trigger="kg_prepared_owner_guard"):
        user, response = turns.ask(
            user=tenant.admin, conversation_id=conv.pk, question=QUESTION
        )
    assert user.content == QUESTION
    assert response.content == INSUFFICIENT_CONTEXT_ANSWER
    classifier.assert_not_called()
    assert not KnowledgeGapMark.objects.filter(conversation=conv).exists()
    assert preparation_history() == before
    assert (
        cohort_inputs(
            institution_id=tenant.institution.pk, month=MONTH, observation_days=7
        )["T"]
        == [0] * 5
    )
    assert (
        reporting.thematic_period_state(
            institution_id=tenant.institution.pk,
            month=MONTH,
            now=datetime(2029, 2, 9, tzinfo=UTC),
        )
        == state_before
        == "withheld_by_policy"
    )
    assert not AnalyticsCohortRelease.objects.exists()
    assert not AnalyticsCohortSnapshot.objects.exists()


def test_rr4_direct_postgresql_insert_missing_prepared_owner_rejected_by_trigger(pilot):
    tenant, clock = pilot
    conv = conversation(tenant)
    with pytest.raises(IntegrityError, match="prepared consuming owner") as exc:
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO conversations_knowledgegapmark
                (institution_id,conversation_id,month,category,taxonomy_version,cohort_month,observation_days,retention_scope_id)
                VALUES (%s,%s,%s,%s,2,%s,7,NULL)""",
                [tenant.institution.pk, conv.pk, MONTH, "deadlines", MONTH],
            )
    # 23514 raised by kg_prepared_owner_guard, not model validation or a CHECK.
    assert exc.value.__cause__.sqlstate == "23514"
    assert exc.value.__cause__.diag.constraint_name is None
    assert "kg_prepared_owner_guard" in exc.value.__cause__.diag.context
    assert not KnowledgeGapMark.objects.filter(conversation=conv).exists()


def test_rr5_direct_postgresql_cannot_reassign_valid_category(pilot):
    tenant, clock = pilot
    mark = add_mark(
        tenant,
        clock,
        datetime(2026, 10, 1, tzinfo=UTC),
        datetime(2026, 10, 2, tzinfo=UTC),
    )
    with pytest.raises(IntegrityError, match="category is immutable"):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                "UPDATE conversations_knowledgegapmark SET category=%s WHERE id=%s",
                ["procedures", mark.pk],
            )
    mark.refresh_from_db()
    assert mark.category == "deadlines"
    # Idempotent update and cleanup deletion remain possible.
    KnowledgeGapMark.objects.filter(pk=mark.pk).update(category="deadlines")
    KnowledgeGapMark.objects.filter(pk=mark.pk).delete()
    assert not KnowledgeGapMark.objects.filter(pk=mark.pk).exists()


def test_rr5_additive_migration_preserves_populated_marks_and_rolls_back_guard_only(
    pilot,
):
    from django.db.migrations.executor import MigrationExecutor

    tenant, clock = pilot
    mark = add_mark(
        tenant,
        clock,
        datetime(2026, 10, 1, tzinfo=UTC),
        datetime(2026, 10, 2, tzinfo=UTC),
    )
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    before = list(KnowledgeGapMark.objects.order_by("pk").values())
    preparation = preparation_history()
    try:
        MigrationExecutor(connection).migrate(
            [("conversations", "0013_thematic_integrity_guards")]
        )
        assert list(KnowledgeGapMark.objects.order_by("pk").values()) == before
        MigrationExecutor(connection).migrate(latest)
        assert list(KnowledgeGapMark.objects.order_by("pk").values()) == before
        assert preparation_history() == preparation
        with (
            pytest.raises(IntegrityError, match="category is immutable"),
            transaction.atomic(),
        ):
            KnowledgeGapMark.objects.filter(pk=mark.pk).update(category="procedures")
    finally:
        MigrationExecutor(connection).migrate(latest)
