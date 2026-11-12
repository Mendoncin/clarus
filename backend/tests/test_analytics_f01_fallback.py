"""Fallback is a persisted formal answer, independent of thematic capture."""

from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from apps.assistants.generation import GenerationError
from apps.conversations import knowledge_gaps, turns
from apps.conversations.models import (
    KnowledgeGapCaptureInterval,
    KnowledgeGapMark,
    Message,
)
from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER, RAGResult
from apps.institutions import monthly
from django.utils import timezone

from .analytics_fixtures import institution_history as institution_history
from .knowledge_gap_fixtures import capture_enabled as capture_enabled_fixture
from .knowledge_gap_fixtures import knowledge_domain as knowledge_domain_fixture
from .test_analytics_v4 import enabled as enabled_fixture
from .test_institution_activity_analytics import conversation, message
from .test_institution_analytics import NOW, REPORT_NOW
from .test_institution_users_api import institution_env as institution_fixture

enabled = enabled_fixture
institution_env = institution_fixture
capture_enabled = capture_enabled_fixture
knowledge_domain = knowledge_domain_fixture
pytestmark = pytest.mark.django_db
MONTH = date(2026, 10, 1)


@pytest.mark.parametrize(
    "outcome",
    [
        "answered",
        "unknown_theme",
        "classifier_failure",
        "technical_failure",
        "missing_status",
        "unknown_status",
    ],
)
def test_capture_outcome_cannot_reclassify_or_remove_formal_fallback(
    institution_env, enabled, capture_enabled, knowledge_domain, monkeypatch, outcome
):
    a, _ = institution_env
    monkeypatch.setattr(timezone, "now", lambda: NOW)
    classifier = Mock(wraps=knowledge_gaps.classify)
    if outcome == "classifier_failure":
        classifier.side_effect = RuntimeError("Synthetic thematic failure")
    monkeypatch.setattr(knowledge_gaps, "classify", classifier)

    def answer(**kwargs):
        if outcome == "technical_failure":
            raise GenerationError("generation_failed")
        if outcome in ("missing_status", "unknown_status"):
            result = SimpleNamespace(answer=INSUFFICIENT_CONTEXT_ANSWER, sources=())
            if outcome == "unknown_status":
                result.status = "unrecognized"
            return result
        return RAGResult(
            "answered" if outcome == "answered" else "insufficient_context",
            "Grounded answer" if outcome == "answered" else INSUFFICIENT_CONTEXT_ANSWER,
            (),
            None,
            None,
        )

    monkeypatch.setattr(turns, "answer_question", answer)
    history = list(KnowledgeGapCaptureInterval.objects.order_by("pk").values())
    conv = conversation(a)
    if outcome == "technical_failure":
        with pytest.raises(GenerationError):
            turns.ask(
                user=a.member,
                conversation_id=conv.pk,
                question="CPF 123 synthetic private input",
            )
    else:
        turns.ask(
            user=a.member,
            conversation_id=conv.pk,
            question="CPF 123 synthetic private input",
        )
    counts = monthly.activity_counts(institution_id=a.institution.pk, month=MONTH)
    success = outcome != "technical_failure"
    assert counts == {
        "conversations": 1,
        "total": 1 + int(success),
        "assistant": int(success),
        "fallback": int(outcome not in ("technical_failure", "answered")),
    }
    assert Message.objects.filter(conversation=conv, role="assistant").count() == int(
        success
    )
    if outcome == "unknown_theme":
        assert KnowledgeGapMark.objects.get(conversation=conv).category == "unknown"
    else:
        assert not KnowledgeGapMark.objects.exists()
    if outcome in ("missing_status", "unknown_status", "technical_failure", "answered"):
        classifier.assert_not_called()
    else:
        classifier.assert_called_once()
    assert list(KnowledgeGapCaptureInterval.objects.order_by("pk").values()) == history
    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)
    assert monthly.publish_month(
        institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
    )
    result = a.api.get("/api/institution/analytics/", {"month": "2026-10"}).json()
    assert result["publication"]["state"] == "published"
    assert result["knowledge"]["state"] == "withheld_by_policy"
    assert result["quality"]["feedback"]["total"] == 0
    assert result["utilization"]["messages"]["state"] == "insufficient_data"


@pytest.mark.parametrize("channel", ["chat", "widget", "integration"])
def test_historical_formal_fallback_needs_no_generation_metadata_or_theme(
    institution_env, enabled, channel
):
    a, _ = institution_env
    conv = conversation(a, channel=channel)
    message(conv, "user")
    message(conv, "assistant", content=INSUFFICIENT_CONTEXT_ANSWER)
    assert monthly.activity_counts(institution_id=a.institution.pk, month=MONTH) == {
        "conversations": 1,
        "total": 2,
        "assistant": 1,
        "fallback": 1,
    }
    assert not KnowledgeGapMark.objects.exists()
