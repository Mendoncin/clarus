"""Actual PostgreSQL interleavings: one SQL input snapshot and one durable release."""

from threading import Barrier

import pytest
from apps.conversations.models import KnowledgeGapMark
from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER
from apps.institutions import monthly, privacy
from apps.institutions.analytics_contributions import bounded_inputs
from apps.institutions.models import (
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
)
from django.db import connection, transaction
from django.utils import timezone

from .analytics_fixtures import institution_history as institution_history
from .knowledge_gap_fixtures import approved_themes as approved_themes_fixture
from .knowledge_gap_fixtures import knowledge_domain as knowledge_domain_fixture
from .test_analytics_v4 import MONTH
from .test_analytics_v4 import enabled as enabled_fixture
from .test_document_processing_concurrency import _join, _start
from .test_institution_activity_analytics import conversation, message
from .test_institution_analytics import REPORT_NOW
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
enabled = enabled_fixture
knowledge_domain = knowledge_domain_fixture
approved_themes = approved_themes_fixture
pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)


def test_commits_during_aggregation_cannot_mix_metric_input_snapshots(
    institution_env, approved_themes
):
    assert connection.vendor == "postgresql"
    a, _ = institution_env
    conv = conversation(a)
    message(conv, "user")
    domains = monthly.publishable_policies(
        a.institution.pk, start=monthly.bounds(MONTH)[0]
    )
    kwargs = dict(
        institution_id=a.institution.pk,
        month=MONTH,
        profile=privacy.privacy_profile(),
        domains=domains,
    )
    workers = []

    def write():
        with transaction.atomic():
            message(conv, "assistant", content=INSUFFICIENT_CONTEXT_ANSWER)
            KnowledgeGapMark.objects.create(
                institution=a.institution,
                conversation=conv,
                month=MONTH,
                taxonomy_version=2,
                category="deadlines",
            )

    def interleave(execute, sql, params, many, context):
        result = execute(sql, params, many, context)
        if 'FROM "conversations_conversation"' in sql and "ARRAY" in sql:
            workers.append(_start(write))
            _join(workers[-1])  # Committed BEFORE cursor rows are consumed.
        return result

    with connection.execute_wrapper(interleave):
        before = bounded_inputs(**kwargs)
    assert len(workers) == 1
    assert before["conversations"] == before["total"] == 1
    assert (
        before["assistant"] == before["fallback"] == sum(before["topics"].values()) == 0
    )
    after = bounded_inputs(**kwargs)
    assert after["total"] == 2
    assert after["assistant"] == after["fallback"] == after["topics"]["deadlines"] == 1


def test_concurrent_publications_spend_exactly_one_budget_and_sample_once(
    institution_env, enabled, monkeypatch
):
    a, _ = institution_env
    calls = []

    def draw(q):
        calls.append(q)
        return 0

    monkeypatch.setattr(privacy, "discrete_laplace", draw)
    barrier = Barrier(2, timeout=5)

    def publish():
        barrier.wait()
        return monthly.publish_month(
            institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
        ).pk

    workers = [_start(publish), _start(publish)]
    assert _join(workers[0]) == _join(workers[1])
    assert len(calls) == 4  # conversations, messages, fallback and denominator.
    assert (
        AnalyticsMonthlyPublication.objects.count()
        == AnalyticsPrivacyRelease.objects.count()
        == 1
    )
