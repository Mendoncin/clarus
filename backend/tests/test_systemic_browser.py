"""S-10/T02 and S-11/T04: Chrome + WSGI + P1 pipeline, SDK fake only.

Run serially via widget_browser_server.py --systemic-manifest <owned manifest>.
Browser absence/errors fail R4. Raw CDP output stays in the owned local root.
"""

import json
import os
import subprocess
from pathlib import Path

import pytest
from apps.conversations.models import Feedback, Message, WidgetSession
from django.db import connection

from .systemic_browser_support import browser_servers
from .systemic_fixtures import ask, widget
from .systemic_fixtures import systemic as systemic_fixture
from .systemic_fixtures import tenants as tenants_fixture
from .systemic_support import manifest, preflight
from .test_systemic_isolation import competitive_world

systemic = systemic_fixture
tenants = tenants_fixture
pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]


def run_browser(w, settings, mode, markers):
    settings.DEBUG = True
    settings.ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]
    settings.CLARUS_WIDGET_ALLOW_HTTP_LOOPBACK = True
    root = Path(manifest()["root"])
    config, result = (
        root / f"{mode}-browser-config.json",
        root / f"{mode}-browser-result.json",
    )
    with browser_servers(w) as surfaces:
        result.unlink(missing_ok=True)
        config.write_text(
            json.dumps(
                {k: v for k, v in surfaces.items() if k != "requests"}
                | {
                    "mode": mode,
                    "marker": markers[0],
                    "forbidden": list(markers[1:]),
                    "result": str(result),
                }
            ),
            encoding="utf-8",
        )
        preflight()
        process = subprocess.run(
            [
                "node",
                str(Path(__file__).parent / "js/systemic-browser.mjs"),
                str(config),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=150,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
        )
        (root / f"{mode}-browser.log").write_text(
            process.stdout + process.stderr, encoding="utf-8"
        )
        assert process.returncode == 0, process.stdout + process.stderr
        browser = json.loads(result.read_text(encoding="utf-8"))
        assert browser["cleanup"] is True
    return browser, surfaces["requests"]


def verify_turn(w, docs, markers, browser):
    """Cross-check independently captured selection, SDK input, DB and DOM."""
    message = Message.objects.select_related("conversation__widget_session").get(
        public_id=browser["messageId"]
    )
    selected = {c.pk for c in w.selected[-1]}
    sources = {pk for s in message.sources for pk in s["chunk_ids"]}
    allowed = set(docs[0].chunks.values_list("pk", flat=True))
    assert selected and sources == selected, "P3_SOURCES_NOT_SELECTED"
    assert sources <= allowed, "P3_UNAUTHORIZED_SOURCE"
    assert {c.pk for c in w.captured[-1][1]} <= allowed, "P3_UNAUTHORIZED_RETRIEVAL"
    calls = [c for c in w.calls if c["kind"] == "generation"]
    assert len(calls) == browser["successfulTurns"], "P3_REAL_SDK_GENERATION_MISSING"
    assert all(markers[0] in c["input"] for c in calls), "P3_CONTEXT_EVIDENCE_MISSING"
    assert all(m not in str(c) for c in calls for m in markers[1:]), (
        "P3_FOREIGN_CONTEXT"
    )
    assert markers[0] in message.content and message.content == browser["answer"]
    assert browser["sourceNames"] == [s["document_name"] for s in message.sources]
    conversation = message.conversation
    assert conversation.institution_id == w.a.institution.pk
    assert conversation.assistant_id == w.a.assistants[0].pk
    assert conversation.user_id is None and conversation.widget_session_id
    session = conversation.widget_session
    assert session.institution_id == conversation.institution_id
    assert session.assistant_id == conversation.assistant_id
    assert len(session.token_hash) == 64
    assert (
        conversation.messages.filter(role="user").count() == browser["successfulTurns"]
    )
    assert conversation.messages.count() == 2 * browser["successfulTurns"]
    return message


def summary(mode, browser, requests, message, w):
    from .systemic_support import publish_ready

    # Intentionally omit synthetic tokens, local roots, prompts and raw events.
    publish_ready(
        Path(manifest()["root"]) / f"{mode}.evidence.json",
        {
            "scenario": mode,
            "browser": browser,
            "http": requests,
            "message_id": str(message.public_id),
            "conversation_id": str(message.conversation.public_id),
            "worker_subprocess": w.worker.process.pid != os.getpid(),
            "database": connection.vendor,
            "selected_chunks": [c.pk for c in w.selected[-1]],
            "sources_match_selection": True,
            "sdk_context_verified": True,
        },
    )


def test_S10_widget_real_rag(systemic, settings):
    w = systemic
    # No indexed evidence => no documentary answer and no SDK generation.
    ask(w, widget(w.a), "prazo matricula", [])
    docs, markers, _ = competitive_world(w)
    settings.CLARUS_RAG_TOP_K = 1
    browser, requests = run_browser(w, settings, "S10", markers)
    message = verify_turn(w, docs, markers, browser)
    feedback = Feedback.objects.filter(message=message).first()
    assert feedback and feedback.rating == "positive", "P3_FEEDBACK_MESSAGE_MISSING"
    assert feedback.institution_id == w.a.institution.pk
    assert browser["feedbackMessageId"] == str(message.public_id)
    before = (Message.objects.count(), Feedback.objects.count(), len(w.calls))
    other, other_url = widget(w.b)
    assert (
        other.put(
            other_url + str(message.public_id) + "/feedback/",
            {"rating": "negative"},
            format="json",
        ).status_code
        == 404
    )
    a_client, _ = widget(w.a)
    assert a_client.get(other_url).status_code == 404
    own_url = f"/api/widget/{w.a.assistants[0].public_id}/messages/"
    assert (
        a_client.put(
            own_url + str(message.public_id) + "/feedback/",
            {"rating": "negative"},
            format="json",
        ).status_code
        == 404
    )
    assert before == (Message.objects.count(), Feedback.objects.count(), len(w.calls))
    feedback.refresh_from_db()
    assert feedback.rating == "positive"
    assert WidgetSession.objects.get(pk=message.conversation.widget_session_id)
    summary("S10", browser, requests, message, w)


def test_S11_cross_site_csp_offline(systemic, settings):
    w = systemic
    docs, markers, _ = competitive_world(w)
    settings.CLARUS_RAG_TOP_K = 1
    browser, requests = run_browser(w, settings, "S11", markers)
    message = verify_turn(w, docs, markers, browser)
    assert browser["hostCspBlocked"] and browser["frameAncestorsBlocked"]
    assert browser["offlineError"] == "net::ERR_INTERNET_DISCONNECTED"
    assert browser["offlineBackendUnchanged"] and browser["noReplay"]
    assert (
        len(
            [
                r
                for r in requests
                if r["method"] == "POST" and r["path"].endswith("messages/")
            ]
        )
        == 2
    )
    summary("S11", browser, requests, message, w)
