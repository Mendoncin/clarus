"""Checkpoint regressions: observable guarantees, actual ORM and final JSON."""

import json
import logging
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from apps.conversations import turns
from apps.conversations.models import Conversation, Message
from apps.documents import indexing, processing
from apps.documents.limits import DocumentProcessingError
from apps.documents.models import Chunk, Document
from apps.documents.rag import ANSWERED, RAGResult
from config.observability import celery_signals, events
from config.observability import middleware as http
from config.observability.formatting import JsonFormatter
from django.db import IntegrityError, OperationalError
from django.http import HttpResponse
from django.test import RequestFactory
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import ResponseError as RedisResponseError

from .test_conversations import conversation as conversation_fixture
from .test_conversations import people as people_fixture
from .test_document_processing import attach
from .test_documents_api import tenants as tenant_fixture
from .test_indexing import ready, vector
from .test_integrations import env as integration_fixture
from .test_integrations import exchange
from .test_widget import authorize, create_session, url

people = people_fixture
conversation = conversation_fixture
tenants = tenant_fixture
integration = integration_fixture
MARKER = "BK022_CHECKPOINT_PRIVATE"


def terminal(observed, name):
    rows = [row for row in observed() if row["event"] == name]
    assert len(rows) == 1
    assert MARKER not in json.dumps(rows)
    return rows[0]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("interruption", [SystemExit, KeyboardInterrupt])
@pytest.mark.parametrize("position", ["extract", "after_finalize"])
def test_F03_processing_interrupt_not_success(
    tenants, monkeypatch, observed_events, interruption, position
):
    doc = tenants[0].documents[0]
    attached = attach(doc, b"Synthetic valid text", "text/plain")
    monkeypatch.setattr(indexing, "dispatch_after_commit", lambda *a: None)
    error = interruption(MARKER)
    if position == "extract":
        monkeypatch.setattr(processing, "_extract", Mock(side_effect=error))
    else:
        finalize = processing._finalize

        def stop(*args):
            finalize(*args)
            raise error

        monkeypatch.setattr(processing, "_finalize", stop)
    with pytest.raises(interruption) as caught:
        processing.process_document(doc.pk, attached.pk, 0)
    assert caught.value is error
    row = terminal(observed_events, "document.processing")
    assert row["outcome"] == "unknown" and row["error_code"] == "interrupted"
    assert row["failed_stage"] == ("extract" if position == "extract" else "finalize")
    doc.refresh_from_db()
    assert doc.status == ("processing" if position == "extract" else "ready")
    assert events.context() == {}


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("operation", ["indexing", "rag"])
@pytest.mark.parametrize("after_commit", [False, True])
@pytest.mark.parametrize("interruption", [SystemExit, KeyboardInterrupt])
def test_F03_index_and_turn_interrupt_not_success(
    tenants,
    monkeypatch,
    observed_events,
    operation,
    after_commit,
    interruption,
):
    error = interruption(MARKER)
    target = indexing if operation == "indexing" else turns
    native_atomic = target.transaction.atomic
    transactions = 0

    @contextmanager
    def interrupt_after_commit(*args, **kwargs):
        nonlocal transactions
        transactions += 1
        count = transactions
        with native_atomic(*args, **kwargs):
            yield
        if count == (1 if operation == "indexing" else 2):
            raise error

    if after_commit:
        monkeypatch.setattr(target.transaction, "atomic", interrupt_after_commit)
    if operation == "indexing":
        doc = ready(tenants[0].documents[0])
        before = Document.objects.values().get(pk=doc.pk)
        monkeypatch.setattr(
            indexing,
            "embed_texts",
            Mock(
                side_effect=(lambda texts: [vector() for _ in texts])
                if after_commit
                else error
            ),
        )

        def action():
            return indexing.index_document(doc.pk, doc.processing_attempt)

        name = "document.indexing"
    else:
        a = tenants[0]
        conversation = Conversation.objects.create(
            institution=a.institution, assistant=a.assistants[0], user=a.admin
        )
        monkeypatch.setattr(
            turns,
            "answer_question",
            Mock(
                return_value=RAGResult(ANSWERED, MARKER, (), None, None),
                side_effect=None if after_commit else error,
            ),
        )

        def action():
            return turns._run_turn(conversation=conversation, question=MARKER)

        name = "rag.turn"
    with pytest.raises(interruption) as caught:
        action()
    assert caught.value is error
    assert terminal(observed_events, name)["outcome"] == "unknown"
    if operation == "indexing":
        assert Document.objects.values().get(pk=doc.pk) == before
        assert Chunk.objects.filter(document=doc).count() == int(after_commit)
    else:
        assert Message.objects.filter(
            conversation=conversation, role="assistant"
        ).count() == int(after_commit)
    assert events.context() == {}


@pytest.mark.django_db
@pytest.mark.parametrize("permanent", [False, True])
def test_F04_primary_and_failed_state_update_remain_visible(
    tenants, monkeypatch, observed_events, permanent
):
    doc = tenants[0].documents[0]
    attached = attach(doc, b"Synthetic", "text/plain")
    error = (
        DocumentProcessingError("corrupted_file") if permanent else RuntimeError(MARKER)
    )
    monkeypatch.setattr(processing, "_extract", Mock(side_effect=error))
    monkeypatch.setattr(
        processing, "mark_failed", Mock(side_effect=OperationalError(MARKER))
    )
    with pytest.raises(type(error)) as caught:
        processing.process_document(doc.pk, attached.pk, 0)
    assert caught.value is error
    row = terminal(observed_events, "document.processing")
    assert row["state_update_failed"] is True
    assert row["state_update_exception_type"] == "OperationalError"
    assert row["exception_type"] == type(error).__name__
    assert row["failed_stage"] == "extract" and row["outcome"] == "failure"
    doc.refresh_from_db()
    assert doc.status == "processing"


@pytest.mark.parametrize(
    "name", ["django.server", "django.request", "django.security.csrf"]
)
def test_F05_invitation_filter_protects_additional_handlers(name):
    logger = logging.getLogger(name)
    record = logging.makeLogRecord(
        {"name": name, "msg": "/acesso/private-id/private-token/", "args": ()}
    )
    assert logger.filter(record)
    assert "private-token" not in record.getMessage()
    assert "[redigido]" in record.getMessage()


def test_F06_inner_frames_and_actual_deployment_root(
    observed_events, tmp_path, monkeypatch
):
    deployed = tmp_path / "runtime"
    monkeypatch.setattr(events, "_SOURCE_ROOT", deployed)
    source = str(deployed / "apps" / "checkpoint_frame.py")
    code = compile(
        "def leaf():\n    raise RuntimeError('" + MARKER + "')\n", source, "exec"
    )
    namespace = {}
    exec(code, namespace)

    def recurse(depth):
        return recurse(depth - 1) if depth else namespace["leaf"]()

    try:
        recurse(40)
    except RuntimeError as error:
        events.emit(
            "logger.event",
            component="library",
            outcome="failure",
            **events.exception_fields(error),
        )
    row = terminal(observed_events, "logger.event")
    assert len(row["stack"]) <= 24
    assert row["stack"][-1] == "backend/apps/checkpoint_frame.py:2:leaf"


@pytest.mark.parametrize(
    "error,code",
    [
        (IntegrityError(MARKER), "database_error"),
        (OperationalError(MARKER), "database_unavailable"),
        (RedisConnectionError(MARKER), "cache_unavailable"),
        (RedisResponseError(MARKER), "cache_error"),
        (ConnectionError(MARKER), "network_unavailable"),
        (TimeoutError(MARKER), "network_unavailable"),
        (OSError(MARKER), "http_500"),
    ],
)
def test_F07_dependency_codes_are_not_guessed(error, code, observed_events):
    with pytest.raises(type(error)) as caught:
        http.ObservabilityMiddleware(Mock(side_effect=error))(RequestFactory().get("/"))
    assert caught.value is error
    assert terminal(observed_events, "http.request")["error_code"] == code


@pytest.mark.parametrize("operation", ["replace", "scoped", "bind", "reset"])
def test_F10_context_io_failure_does_not_mask_domain(monkeypatch, operation):
    real = events._CONTEXT

    class Broken:
        get = real.get

        def set(self, value):
            if operation in {"replace", "scoped", "bind"}:
                raise OSError(MARKER)
            return real.set(value)

        def reset(self, token):
            raise OSError(MARKER)

    token = events.replace_context(institution_id=51)
    monkeypatch.setattr(events, "_CONTEXT", Broken())
    if operation == "replace":
        response = http.ObservabilityMiddleware(
            lambda r: HttpResponse("domain result")
        )(RequestFactory().get("/"))
        assert response.content == b"domain result"
    elif operation == "bind":
        events.bind_context(institution_id=52)
    else:
        error = ValueError(MARKER)
        with pytest.raises(ValueError) as caught:
            with events.scoped_context(institution_id=52):
                raise error
        assert caught.value is error
    monkeypatch.setattr(events, "_CONTEXT", real)
    events.reset_context(token)


def test_F10_replaced_boundary_also_fail_open(monkeypatch):
    saved = events.replace_context(institution_id=999)
    monkeypatch.setattr(http, "replace_context", Mock(side_effect=OSError(MARKER)))
    result = http.ObservabilityMiddleware(lambda r: HttpResponse("ok"))(
        RequestFactory().get("/")
    )
    assert result.status_code == 200
    monkeypatch.setattr(events, "replace_context", Mock(side_effect=OSError(MARKER)))
    error = ValueError(MARKER)
    with pytest.raises(ValueError) as caught:
        with events.scoped_context(institution_id=11):
            raise error
    assert caught.value is error
    events.reset_context(saved)


@pytest.mark.parametrize(
    "level,expected", [(25, "INFO"), (35, "WARNING"), (45, "ERROR"), (55, "CRITICAL")]
)
def test_F12_custom_logging_levels_safe(level, expected):
    record = logging.LogRecord("external", level, "private", 1, MARKER, (), None)
    line = JsonFormatter().format(record)
    assert json.loads(line)["level"] == expected
    assert MARKER not in line and "telemetry.degraded" not in line


def test_F13_queue_delay_is_not_reported_for_retry(observed_events):
    causal = events.new_id()
    published = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    for retry in (0, 1):
        request = SimpleNamespace(
            headers={"clarus_correlation_id": causal, "clarus_published_at": published},
            retries=retry,
            delivery_info={},
        )
        task = SimpleNamespace(
            request=request, name="apps.documents.tasks.index_document"
        )
        celery_signals.started(sender=task, task_id=events.new_id())
        celery_signals.finished(sender=task)
    rows = [r for r in observed_events() if r["event"] == "task.started"]
    assert rows[0]["queue_delay_ms"] >= 900
    assert "queue_delay_ms" not in rows[1]
    assert events.context() == {}


@pytest.mark.django_db
def test_F13_widget_auth_context_before_turn(setup_widget, observed_events):
    env = setup_widget
    token = create_session(env)
    authorize(env, token)
    response = env.client.get(url(env.assistant), HTTP_X_INSTITUTION_ID="99999")
    assert response.status_code == 200
    row = [
        r
        for r in observed_events()
        if r.get("request_id") == response["X-Request-ID"]
        and r["event"] == "http.request"
    ]
    assert len(row) == 1 and row[0]["institution_id"] == env.institution.pk


@pytest.mark.django_db
def test_F13_integration_credential_context_before_turn(integration, observed_events):
    response = exchange(integration)
    assert response.status_code == 201
    row = [
        r
        for r in observed_events()
        if r.get("request_id") == response["X-Request-ID"]
        and r["event"] == "http.request"
    ]
    assert len(row) == 1 and row[0]["institution_id"] == integration.institution.pk


@pytest.mark.django_db
def test_F13_processing_retry_limit_is_policy(tenants, monkeypatch, observed_events):
    from config.jobs import RETRY_POLICY

    doc = tenants[0].documents[0]
    attached = attach(doc, b"Synthetic", "text/plain")
    monkeypatch.setitem(RETRY_POLICY, "max_retries", 1)
    monkeypatch.setattr(
        processing,
        "_read_file",
        Mock(side_effect=processing.TransientProcessingError(MARKER)),
    )
    with events.scoped_context(
        task_name="apps.documents.tasks.process_document", attempt=2
    ):
        with pytest.raises(processing.TransientProcessingError):
            processing.process_document(doc.pk, attached.pk, 0)
    assert terminal(observed_events, "document.processing")["outcome"] == "failure"


@pytest.mark.django_db
def test_F13_storage_upload_failure_is_observed(tenants, monkeypatch, observed_events):
    from django.core.files.uploadedfile import SimpleUploadedFile

    a, _ = tenants
    doc = a.documents[0]
    storage = processing.DocumentFile._meta.get_field("file").storage
    monkeypatch.setattr(storage, "save", Mock(side_effect=OSError(MARKER)))
    response = a.api.post(
        f"/api/documents/{doc.pk}/file/",
        {
            "file": SimpleUploadedFile(
                "synthetic.txt", b"safe", content_type="text/plain"
            )
        },
        format="multipart",
    )
    assert response.status_code == 503
    row = terminal(observed_events, "storage.failure")
    assert row["document_id"] == doc.pk and row["error_code"] == "storage_unavailable"


def test_F13_institution_never_in_publication_headers():
    headers = {"institution_id": 91, "clarus_institution_id": 92}
    with events.scoped_context(institution_id=93, correlation_id=events.new_id()):
        celery_signals.before_publish(headers=headers)
    assert "institution_id" not in headers and "clarus_institution_id" not in headers


@pytest.mark.django_db
def test_F13_retrieval_search_duration_actual_query(
    tenants, monkeypatch, observed_events
):
    a, _ = tenants
    from django.db import connection

    clock = [100.0]
    monkeypatch.setattr("time.monotonic", lambda: clock[0])

    def embedding(texts):
        clock[0] += 0.003
        return [vector()]

    def query(execute, sql, params, many, context):
        result = execute(sql, params, many, context)
        clock[0] += 0.007
        return result

    monkeypatch.setattr(indexing, "embed_texts", embedding)
    with connection.execute_wrapper(query):
        rows = indexing.search_chunks(
            institution_id=a.institution.pk,
            assistant_id=a.assistants[0].pk,
            query=MARKER,
        )
    assert rows == []
    row = terminal(observed_events, "retrieval.search")
    assert row["outcome"] == "success" and row["duration_ms"] == 7
    assert terminal(observed_events, "retrieval.embedding")["duration_ms"] == 3


@pytest.mark.django_db
@pytest.mark.parametrize("scenario", ["embedding", "mixed_invalid", "inactive"])
def test_F09_turn_boundary_and_delivered_answer(
    conversation, monkeypatch, observed_events, scenario
):
    from apps.assistants.generation import GenerationError, GenerationResult
    from apps.documents import rag
    from apps.documents.embeddings import EmbeddingError

    from .test_rag import candidate

    monkeypatch.setattr(turns, "answer_question", rag.answer_question)
    if scenario == "embedding":
        monkeypatch.setattr(
            indexing, "embed_texts", Mock(side_effect=EmbeddingError(MARKER))
        )
        with pytest.raises(EmbeddingError):
            turns._run_turn(conversation=conversation, question=MARKER)
        row = terminal(observed_events, "rag.turn")
        assert (
            row["outcome"] == "retrieval_failed" and row["failed_stage"] == "embedding"
        )
    elif scenario == "inactive":
        conversation.assistant.is_active = False
        with pytest.raises(GenerationError):
            turns._run_turn(conversation=conversation, question=MARKER)
        row = terminal(observed_events, "rag.turn")
        assert row["outcome"] == "conflict" and row["level"] == "INFO"
    else:
        monkeypatch.setattr(
            rag,
            "search_chunks",
            Mock(return_value=[candidate(score=float("nan")), candidate(pk=2)]),
        )
        monkeypatch.setattr(
            rag,
            "generate_text",
            Mock(return_value=GenerationResult(MARKER, "gpt-6-luna", None)),
        )
        _, response = turns._run_turn(conversation=conversation, question=MARKER)
        assert Message.objects.filter(pk=response.pk, content=MARKER).exists()
        row = terminal(observed_events, "rag.turn")
        assert row["outcome"] == "answered" and row["level"] == "INFO"
        assert row["anomaly_code"] == "invalid_score"
        assert terminal(observed_events, "rag.retrieval")["level"] == "WARNING"


def test_F11_native_trace_not_a_second_error(observed_events):
    task = SimpleNamespace(
        name="apps.documents.tasks.index_document", request=SimpleNamespace()
    )
    celery_signals.failed(
        sender=task, task_id=events.new_id(), exception=RuntimeError(MARKER)
    )
    logging.getLogger("celery.app.trace").error("Task exception %s", MARKER)
    errors = [r for r in observed_events() if r["level"] == "ERROR"]
    assert len(errors) == 1 and errors[0]["event"] == "task.failed"


def test_F11_revocation_signal_and_metrics(observed_events):
    from celery.signals import task_revoked
    from config.observability.metrics import aggregate

    root, identity = events.new_id(), events.new_id()
    request = SimpleNamespace(
        id=identity,
        name="apps.documents.tasks.index_document",
        retries=1,
        headers={"clarus_correlation_id": root},
    )
    responses = task_revoked.send(
        sender=None, request=request, terminated=False, expired=True, signum=None
    )
    assert responses
    row = terminal(observed_events, "task.revoked")
    assert row["task_id"] == identity and row["attempt"] == 2
    assert row["correlation_id"] == root and row["level"] == "INFO"
    result = aggregate(observed_events.stream.getvalue().splitlines())
    assert any(
        r["name"] == "task_outcomes_total"
        and r["labels"]["outcome"] == "revoked"
        and r["value"] == 1
        for r in result["metrics"]
    )
    assert result["coverage"]["inferable_gaps"]["terminal_without_start"] == 0


@pytest.mark.django_db
@pytest.mark.parametrize("surface", ["browser", "admin"])
def test_F08_non_drf_throttle_scopes(client, monkeypatch, observed_events, surface):
    from config.admin_site import AdminLoginAccountThrottle, AdminLoginIPThrottle
    from rest_framework.throttling import ScopedRateThrottle, SimpleRateThrottle

    monkeypatch.setattr(
        "django.contrib.auth.forms.authenticate", Mock(return_value=None)
    )
    monkeypatch.setattr(SimpleRateThrottle, "timer", lambda self: 1000)
    if surface == "browser":
        monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", {"auth": "1/min"})
        path, expected = "/login/", {"auth"}
    else:
        monkeypatch.setattr(AdminLoginIPThrottle, "get_rate", lambda self: "1/min")
        monkeypatch.setattr(AdminLoginAccountThrottle, "get_rate", lambda self: "1/min")
        path, expected = "/admin/login/", {"admin_login_ip", "admin_login_account"}
    for _ in range(2):
        response = client.post(
            path, {"username": "synthetic@example.com", "password": MARKER}
        )
    assert response.status_code == 429
    rows = [
        r
        for r in observed_events()
        if r.get("request_id") == response["X-Request-ID"]
        and r["event"] == "throttle.denied"
    ]
    assert {r["scope"] for r in rows} == expected
    assert MARKER not in json.dumps(rows)


@pytest.mark.django_db
def test_F08_chat_throttle_exact_scope(conversation, monkeypatch, observed_events):
    from config.throttling import ConversationMessageThrottle
    from rest_framework.authtoken.models import Token
    from rest_framework.test import APIClient

    monkeypatch.setattr(ConversationMessageThrottle, "get_rate", lambda self: "1/min")
    client = APIClient()
    client.credentials(
        HTTP_AUTHORIZATION="Token " + Token.objects.create(user=conversation.user).key
    )
    monkeypatch.setattr(
        turns,
        "answer_question",
        Mock(return_value=RAGResult(ANSWERED, MARKER, (), None, None)),
    )
    for _ in range(2):
        response = client.post(
            f"/api/conversations/{conversation.public_id}/messages/",
            {"content": MARKER},
            format="json",
        )
    assert response.status_code == 429
    row = terminal(observed_events, "throttle.denied")
    assert row["scope"] == "conversation_messages"


@pytest.mark.django_db
def test_F12_panel_context_after_authorization(tenants, client, observed_events):
    a, _ = tenants
    client.force_login(a.admin)
    response = client.get("/painel/", HTTP_X_INSTITUTION_ID="99999")
    assert response.status_code == 200
    row = terminal(observed_events, "http.request")
    assert row["institution_id"] == a.institution.pk


def test_F10_failed_root_never_reuses_previous_tenant(monkeypatch):
    saved = events.replace_context(institution_id=999, correlation_id=events.new_id())
    monkeypatch.setattr(http, "replace_context", Mock(side_effect=OSError(MARKER)))

    def view(request):
        assert events.context() == {}
        return HttpResponse("domain result")

    try:
        response = http.ObservabilityMiddleware(view)(RequestFactory().get("/"))
        assert response.content == b"domain result"
    finally:
        events.reset_context(saved)
    assert events.context() == {}


def test_F05_invitation_redaction_failure_is_safe(observed_events):
    class BadArgument:
        def __str__(self):
            raise RuntimeError(MARKER)

    logging.getLogger("django.server").warning("%s", BadArgument())
    rows = observed_events()
    assert rows and all(events.validate_event(row) for row in rows)
    assert MARKER not in observed_events.stream.getvalue()


def test_F11_parent_signal_never_borrows_another_task_tenant(observed_events):
    from billiard.exceptions import WorkerLostError

    other, failed, revoked = events.new_id(), events.new_id(), events.new_id()
    request = SimpleNamespace(
        id=revoked, name="apps.documents.tasks.index_document", retries=0, headers={}
    )
    task = SimpleNamespace(name=request.name, request=SimpleNamespace())
    with events.scoped_context(
        service="worker",
        task_id=other,
        institution_id=999,
        correlation_id=events.new_id(),
    ):
        expected = events.context()
        celery_signals.failed(
            sender=task, task_id=failed, exception=WorkerLostError(MARKER)
        )
        celery_signals.revoked(request=request)
        assert events.context() == expected
    for row in observed_events():
        assert row["service"] == "worker"
        assert "institution_id" not in row and "correlation_id" not in row
    assert events.context() == {}
