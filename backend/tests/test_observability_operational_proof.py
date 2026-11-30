"""Final privacy, API surface and measured synchronous logging cost."""

import io
import json
import logging
import math
import os
import statistics
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from apps.conversations import turns
from apps.conversations.models import Message
from apps.documents.rag import ANSWERED, RAGResult
from config.observability import events
from config.observability.formatting import JsonFormatter, SafeStderrHandler
from config.observability.middleware import ObservabilityMiddleware
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import Resolver404, resolve

from .test_conversations import conversation as conversation_fixture
from .test_conversations import people as people_fixture
from .test_widget import url

people = people_fixture
conversation = conversation_fixture
MARKER = "BK022_OPERATIONAL_PRIVATE_MARKER"


def test_H07_H08_sql_paths_and_arbitrary_extras(observed_events):
    class DatabaseFailure(Exception):
        sqlstate = "23505"
        diag = SimpleNamespace(
            constraint_name="documents_chunk_document_position_key",
            message_detail=MARKER,
        )

    try:
        try:
            exec(
                compile(
                    "raise RuntimeError('" + MARKER + "')",
                    "/private/" + MARKER + "/source.py",
                    "exec",
                )
            )
        except RuntimeError as cause:
            raise DatabaseFailure(MARKER) from cause
    except DatabaseFailure as error:
        events.emit(
            "logger.event",
            component="library",
            outcome="failure",
            level="ERROR",
            sql=MARKER,
            params=[MARKER],
            request=object(),
            headers={"Authorization": MARKER},
            storage_key=MARKER,
            **events.exception_fields(error),
        )
    row = observed_events()[-1]
    assert row["sqlstate"] == "23505"
    assert row["constraint"] == "documents_chunk_document_position_key"
    assert MARKER not in json.dumps(row)
    assert "/private/" not in json.dumps(row)
    assert events.validate_event(row)


@pytest.mark.parametrize(
    "route",
    ["/metrics/", "/api/observability/", "/api/logs/", "/api/operational_metrics/"],
)
def test_H09_no_public_telemetry_endpoint(route):
    with pytest.raises(Resolver404):
        resolve(route)


@pytest.mark.django_db
def test_H10_anonymous_widget_has_no_institution(setup_widget, observed_events):
    env = setup_widget
    response = env.client.post(
        url(env.assistant),
        {"content": MARKER},
        format="json",
        HTTP_X_INSTITUTION_ID=str(env.institution.pk),
    )
    assert response.status_code == 401
    rows = [
        row
        for row in observed_events()
        if row.get("request_id") == response["X-Request-ID"]
    ]
    assert rows and all("institution_id" not in row for row in rows)
    assert MARKER not in json.dumps(rows)


def measurements(function, n):
    values = []
    for _ in range(n):
        start = time.perf_counter_ns()
        function()
        values.append((time.perf_counter_ns() - start) / 1_000_000)
    ordered = sorted(values)
    return {
        "samples": n,
        "median_ms": round(statistics.median(values), 6),
        "p95_ms": round(ordered[math.ceil(n * 0.95) - 1], 6),
    }


@pytest.mark.django_db(transaction=True)
def test_I03_overhead_observed_not_slo(conversation, monkeypatch, settings):
    settings.CLARUS_INSTITUTION_AI_RATE = None
    settings.CLARUS_INSTITUTION_AI_REQUIRED = False
    monkeypatch.setattr(
        turns,
        "answer_question",
        Mock(return_value=RAGResult(ANSWERED, MARKER, (), None, None)),
    )
    stream = io.StringIO()
    handler = SafeStderrHandler(stream)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("clarus.events")
    previous = logger.handlers[:], logger.propagate, logger.disabled
    logger.handlers, logger.propagate, logger.disabled = [handler], False, False
    try:
        request = RequestFactory().get("/synthetic/")
        view = lambda req: HttpResponse()  # noqa: E731
        middleware = ObservabilityMiddleware(view)
        baseline = measurements(lambda: view(request), 500)
        http = measurements(lambda: middleware(request), 500)
        payload = {
            "schema": events.SCHEMA,
            "ts": "2026-11-29T12:00:00+00:00",
            "level": "INFO",
            "event": "logger.event",
            "component": "telemetry",
            "outcome": "success",
            "service": "command",
        }
        record = logging.makeLogRecord({"clarus_event": payload})
        formatter = measurements(lambda: JsonFormatter().format(record), 1000)
        emission = measurements(
            lambda: events.emit(
                "logger.event", component="telemetry", outcome="success"
            ),
            1000,
        )
        logger.disabled = True
        rag_disabled = measurements(
            lambda: turns._run_turn(conversation=conversation, question=MARKER), 20
        )
        logger.disabled = False
        rag_json = measurements(
            lambda: turns._run_turn(conversation=conversation, question=MARKER), 20
        )
        assert Message.objects.filter(role="assistant", content=MARKER).count() == 40
        assert MARKER not in stream.getvalue()
        count = len(stream.getvalue().splitlines())

        class Slow(io.StringIO):
            def write(self, value):
                time.sleep(0.001)
                return super().write(value)

        slow = SafeStderrHandler(Slow())
        slow.setFormatter(JsonFormatter())
        logger.handlers = [slow]
        slow_result = measurements(
            lambda: events.emit(
                "logger.event", component="telemetry", outcome="success"
            ),
            10,
        )
    finally:
        logger.handlers, logger.propagate, logger.disabled = previous
    assert events.context() == {}
    result = {
        "method": "warm-process perf_counter_ns, synthetic HTTP and actual RAG turn persistence with fake answer; no real provider",
        "http_view_without_middleware": baseline,
        "http_with_observability": http,
        "formatter_only": formatter,
        "emitter_to_StringIO": emission,
        "rag_logger_disabled_metadata_still_enabled": rag_disabled,
        "rag_json_to_StringIO": rag_json,
        "slow_handler_1ms_requested_sleep": slow_result,
        "formatted_lines": count,
        "formatted_bytes": len(stream.getvalue().encode()),
        "limitations": [
            "No production collector/disk/IPC measurement",
            "RAG disabled mode still constructs telemetry metadata",
            "Sequential modes subject to DB/OS/cache variance",
            "Synchronous stderr can block indefinitely; this benchmark is not an upper bound",
            "No overhead acceptance threshold or SLO approved",
        ],
    }
    evidence = os.environ.get("CLARUS_BK022_EVIDENCE_DIR")
    if evidence:
        (Path(evidence) / "overhead.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8"
        )


@pytest.mark.django_db
def test_C08_real_unavailable_redis_no_provider(people, settings, observed_events):
    import socket

    from django.test import override_settings

    from .test_documents_api import authenticated_client

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        unavailable_port = probe.getsockname()[1]
    api = authenticated_client(people.users[0])
    api.raise_request_exception = False
    configured = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": f"redis://:{MARKER}@127.0.0.1:{unavailable_port}/1",
            "OPTIONS": {"socket_connect_timeout": 0.2, "socket_timeout": 0.2},
        }
    }
    with override_settings(CACHES=configured):
        response = api.get("/api/documents/")
    assert response.status_code == 500
    rows = [
        row
        for row in observed_events()
        if row.get("request_id") == response["X-Request-ID"]
    ]
    terminal = [row for row in rows if row["event"] == "http.request"]
    assert len(terminal) == 1 and terminal[0]["error_code"] == "cache_unavailable"
    assert not any(row["event"] == "provider.call" for row in rows)
    assert MARKER not in json.dumps(rows)
