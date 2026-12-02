"""T07: the P1 SDK class raises real SDK errors; all domain boundaries execute."""

import pytest
from django.core.management import call_command

from .systemic_fixtures import ask, chat, indexed, upload
from .systemic_fixtures import systemic as systemic_fixture
from .systemic_fixtures import tenants as tenants_fixture
from .systemic_p2_support import (
    assert_private,
    events,
    finished,
    rule,
    script,
    task_events,
    worker_config,
)

systemic = systemic_fixture
tenants = tenants_fixture
pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]
TEXT = "prazo matricula " * 100 + "EVID-PRIVATE-DOCUMENT"


@pytest.fixture
def ready_world(systemic):
    w = systemic
    script()
    doc = upload(w, w.a, TEXT)
    w.worker.start()
    indexed(w, doc, TEXT)
    try:
        yield w, doc
    finally:
        script()


def messages(channel):
    from apps.conversations.models import Conversation

    return Conversation.objects.get(public_id=channel[1].split("/")[-3]).messages


@pytest.mark.parametrize("failure", ["timeout", "429", "401", "500"])
def test_S30_question_embedding_failure(ready_world, failure):
    w, doc = ready_world
    channel = chat(w.a)
    script("pytest", rule("embedding", {"error": failure}))
    before = len(w.calls)
    response = channel[0].post(
        channel[1], {"content": "prazo matricula PRIVATE-QUESTION"}, format="json"
    )
    assert response.status_code == 503
    assert response.data["code"] == "retrieval_unavailable"
    calls = w.calls[before:]
    assert [c["kind"] for c in calls] == ["embedding"], (
        "GENERATION_AFTER_EMBEDDING_FAILURE"
    )
    assert calls[0]["input"] == ["prazo matricula PRIVATE-QUESTION"]
    assert list(messages(channel).values_list("role", flat=True)) == ["user"]
    assert all(not m.sources for m in messages(channel).all())
    assert any(
        e["event"] == "retrieval.embedding" and e["outcome"] == "failure"
        for e in w.events()
    )
    assert_private(w, "PRIVATE-QUESTION", "EVID-PRIVATE-DOCUMENT")
    script()
    ask(w, channel, "prazo matricula", [doc])


@pytest.mark.parametrize(
    "action,status",
    [
        ({"error": "timeout"}, 503),
        ({"error": "429"}, 503),
        ({"error": "500"}, 503),
        ({"error": "401"}, 502),
        ({"status": "incomplete"}, 502),
        ({"malformed": True}, 502),
    ],
)
def test_S31_generation_failure_and_recovery(ready_world, action, status):
    w, doc = ready_world
    channel = chat(w.a)
    script("pytest", rule("generation", action))
    before = len(w.calls)
    response = channel[0].post(
        channel[1], {"content": "prazo matricula"}, format="json"
    )
    assert response.status_code == status
    assert [c["kind"] for c in w.calls[before:]] == ["embedding", "generation"]
    assert w.selected[-1] and all(c.document_id == doc.pk for c in w.selected[-1])
    assert list(messages(channel).values_list("role", flat=True)) == ["user"]
    assert_private(w, "EVID-PRIVATE-DOCUMENT")
    script()
    message = ask(w, channel, "prazo matricula", [doc])
    assert message.sources
    assert list(messages(channel).values_list("role", flat=True)) == [
        "user",
        "user",
        "assistant",
    ]


def test_S32_permanent_worker_embedding_failure_reindex(systemic):
    w = systemic
    script()
    script(w.worker.queue, rule("embedding", {"error": "401"}))
    doc = upload(w, w.a, TEXT)
    w.worker.start(extra_env=worker_config(w))
    finished(w, "index_document")
    doc.refresh_from_db()
    assert doc.status == "ready" and not doc.chunks.exists(), (
        "PARTIAL_INDEX_AFTER_FAILURE"
    )
    assert len(task_events(w, "index_document", "task.started")) == 1
    assert not task_events(w, "index_document", "task.retry")
    failures = [e for e in events(w) if e["event"] == "document.indexing"]
    assert len(failures) == 1
    assert failures[0]["outcome"] == "failure" and failures[0]["recovery"] == "reindex"
    assert failures[0]["error_code"] == "embedding_provider_rejected"
    assert len(w.worker.rows()) == 1
    assert_private(w, "EVID-PRIVATE-DOCUMENT")
    w.worker.stop()
    script(w.worker.queue)
    call_command("index_documents", document_id=doc.pk)
    indexed(w, doc, TEXT)
    ask(w, chat(w.a), "prazo matricula", [doc])


def test_S33_usage_not_returned(ready_world):
    w, doc = ready_world
    script("pytest", rule("generation", {"no_usage": True}))
    ask(w, chat(w.a), "prazo matricula", [doc])
    provider = [
        e
        for e in w.events()
        if e["event"] == "provider.call" and e.get("operation") == "generation"
    ][-1]
    assert provider["usage_status"] == "not_returned"
    assert not {"input_tokens", "output_tokens", "total_tokens"} & provider.keys()
    assert not any("cost" in key for key in provider)
    assert_private(w, "EVID-PRIVATE-DOCUMENT")
