"""S-14/S-15: real pipeline Messages, exact Feedback and closed v5 gates.

Only the approved SDK fake is installed. No clock, ownership, generation,
publication or retrieval substitutions; F08 runs separately as a historical lab.
"""

from uuid import uuid4

import pytest
from apps.conversations.models import Conversation, Feedback, Message
from apps.institutions import models as accounting
from django.apps import apps

from .systemic_fixtures import ask, widget
from .systemic_fixtures import systemic as systemic_fixture
from .systemic_fixtures import tenants as tenants_fixture
from .test_f08_acceptance import (
    test_default_gates_and_certification_are_closed as assert_default_gates,
)
from .test_systemic_isolation import QUERY, competitive_world

systemic = systemic_fixture
tenants = tenants_fixture
pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]


def publication_state():
    return {
        model.__name__: list(model.objects.order_by("pk").values())
        for model in (
            accounting.AnalyticsCohortRelease,
            accounting.AnalyticsCohortSnapshot,
            accounting.AnalyticsPrivacyRelease,
            accounting.AnalyticsMonthlyPublication,
        )
    }


def unchanged_state():
    # Include persisted content, timestamps, institutional counts, derivatives
    # and accounting; count-only assertions would miss an illicit UPDATE.
    models = [Conversation, Message, Feedback, accounting.Institution]
    models += [
        model
        for model in apps.get_app_config("conversations").get_models()
        if model.__name__.startswith("KnowledgeGap")
    ]
    return {
        model.__name__: list(model.objects.order_by("pk").values()) for model in models
    } | publication_state()


def test_S14_real_feedback_default_analytics_closed(systemic, settings):
    w = systemic
    assert_default_gates(settings)
    before = publication_state()
    assert all(not rows for rows in before.values())
    docs, markers, _ = competitive_world(w)
    settings.CLARUS_RAG_TOP_K = 1
    owner, url = widget(w.a)
    message = ask(w, (owner, url), QUERY, [docs[0]], forbidden=markers[1:])
    assert markers[0] in message.content
    assert message.conversation.institution_id == w.a.institution.pk
    messages = list(Message.objects.order_by("pk").values())
    calls = len(w.calls)
    endpoint = url + str(message.public_id) + "/feedback/"
    payload = {"rating": "positive", "comment": "Synthetic pipeline feedback"}
    response = owner.put(endpoint, payload, format="json")
    assert response.status_code == 201, response.data
    feedback = Feedback.objects.get(message=message)
    identity = (feedback.pk, feedback.created_at)
    for _ in range(2):
        assert owner.put(endpoint, payload, format="json").status_code == 200
    feedback.refresh_from_db()
    assert (feedback.pk, feedback.created_at) == identity
    assert feedback.institution_id == w.a.institution.pk
    assert feedback.rating == "positive" and feedback.comment == payload["comment"]
    assert Feedback.objects.count() == 1
    assert list(Message.objects.order_by("pk").values()) == messages
    assert len(w.calls) == calls, "FEEDBACK_INVOKED_PROVIDER"
    rows = w.a.api.get("/api/feedback/")
    assert rows.status_code == 200 and rows.data["count"] == 1
    assert rows.data["results"][0]["id"] == feedback.pk
    assert w.a.api.get(f"/api/feedback/{feedback.pk}/").status_code == 200
    assert w.b.api.get("/api/feedback/").data["count"] == 0
    assert w.b.api.get(f"/api/feedback/{feedback.pk}/").status_code == 404
    for tenant in (w.a, w.b):
        response = tenant.api.get("/api/institution/analytics/cohorts/")
        assert response.status_code == 200, response.data
        assert response["Cache-Control"] == "private, no-store"
        data = response.data
        assert data["definitions_version"] == 5
        assert data["feedback_semantics"] == "current_state_by_created_at"
        assert data["utilization"] == {
            "conversations_started": {"state": "withheld_by_policy"},
            "question_intensity": {"state": "withheld_by_policy"},
        }
        assert data["conversation_fallback"] == {"state": "withheld_by_policy"}
        assert data["knowledge_gaps"]["state"] == "withheld_by_policy"
        assert data["knowledge_gaps"]["themes"] == []
        # Newly received exact Feedback belongs to the current UTC month. The
        # public default selects a closed month: its real zero is legitimate;
        # protected suppressed metrics above have no numeric values at all.
        assert data["feedback"]["total"] == 0
        assert data["feedback"]["positive_rate"] is None
        assert data["feedback"]["negative_rate"] is None
    assert publication_state() == before, "DEFAULT_GATES_PUBLISHED_OR_CHARGED"
    assert_default_gates(settings)


def test_S15_real_invalid_and_crossed_feedback(systemic, settings):
    w = systemic
    docs, markers, _ = competitive_world(w)
    settings.CLARUS_RAG_TOP_K = 1
    owner, url = widget(w.a)
    message = ask(w, (owner, url), QUERY, [docs[0]], forbidden=markers[1:])
    foreign, foreign_url = widget(w.b)
    foreign_message = ask(
        w, (foreign, foreign_url), QUERY, [docs[2]], forbidden=markers[:2]
    )
    other, _ = widget(w.a)
    user_message = message.conversation.messages.get(role="user")

    def endpoint(base, public_id):
        return base + str(public_id) + "/feedback/"

    attempts = [
        ("USER", owner, endpoint(url, user_message.public_id)),
        ("missing", owner, endpoint(url, uuid4())),
        ("other-session", other, endpoint(url, message.public_id)),
        ("B-to-A", foreign, endpoint(foreign_url, message.public_id)),
        ("A-to-B", owner, endpoint(url, foreign_message.public_id)),
        ("foreign-route", owner, endpoint(foreign_url, foreign_message.public_id)),
    ]
    before = unchanged_state()
    calls = len(w.calls)
    bodies = []
    for label, client, target in attempts:
        response = client.put(target, {"rating": "negative"}, format="json")
        assert response.status_code == 404, (label, response.status_code)
        bodies.append(response.data)
        if label == "foreign-route":
            # Wrong Widget route has its own documented public error code;
            # target lookup inside an authorized route remains indistinguishable.
            assert response.data["code"] == "widget_unavailable"
        else:
            assert response.data == bodies[0], "CROSSED_FEEDBACK_DISCLOSURE"
        assert unchanged_state() == before, (label, "INVALID_FEEDBACK_CHANGED_STATE")
        assert len(w.calls) == calls
        assert all(
            str(value) not in str(response.data)
            for value in (
                message.public_id,
                foreign_message.public_id,
                message.content,
                foreign_message.content,
                *markers,
            )
        )
    assert Feedback.objects.count() == 0
