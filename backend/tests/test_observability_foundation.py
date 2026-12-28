"""Phase A adversarial proof on final JSON lines, including a real solo worker."""

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from types import SimpleNamespace
from uuid import UUID

import pytest
from celery import Celery
from celery.contrib.testing.app import setup_default_app
from celery.contrib.testing.worker import start_worker
from config.observability import events
from config.observability.formatting import JsonFormatter, SafeStderrHandler
from config.observability.middleware import ObservabilityMiddleware
from django.http import HttpResponse
from django.test import Client, RequestFactory, override_settings
from django.urls import path

from .test_deploy_runtime import RUNTIME_ENV, STORAGE_ENV

MARKER = "PRIVATE_MARKER_bk022"


def explode(request):
    raise RuntimeError(MARKER)


urlpatterns = [path("explode/", explode)]


def test_A01_A04_H03_final_json(observed_events):
    try:
        raise ValueError(MARKER + "\r\n" + '{"event":"forged"}')
    except ValueError as error:
        events.emit(
            "http.request",
            component="http",
            outcome="internal_error",
            level="ERROR",
            status_code=500,
            request_id=events.new_id(),
            correlation_id=events.new_id(),
            method="GET",
            duration_ms=1,
            document_name=MARKER,
            prompt=object(),
            error_code=MARKER,
            model="x" * 1000,
            **events.exception_fields(error),
        )
    data = observed_events()
    assert len(data) == 1
    assert data[0]["schema"] == events.SCHEMA
    assert data[0]["exception_type"] == "ValueError"
    assert data[0]["stack"]
    assert MARKER not in json.dumps(data)
    assert "prompt" not in data[0] and "model" not in data[0]


def test_A03_third_party_cannot_serialize_messages():
    record = logging.LogRecord(
        "openai",
        logging.ERROR,
        "/private/" + MARKER,
        1,
        MARKER + "\r\n%s",
        (object(),),
        None,
    )
    record.request = object()
    record.secret = MARKER
    line = JsonFormatter().format(record)
    assert MARKER not in line
    assert json.loads(line)["event"] == "logger.event"
    assert len(line.splitlines()) == 1


def test_I01_I02_emitter_and_handler_fail_open(monkeypatch):
    class Broken:
        def log(self, *args, **kwargs):
            raise OSError(MARKER)

    events.emit("http.request", component="http", outcome="success", logger=Broken())

    class BrokenStream:
        def write(self, value):
            raise OSError(MARKER)

    handler = SafeStderrHandler(BrokenStream())
    handler.setFormatter(JsonFormatter())
    handler.emit(logging.makeLogRecord({"msg": MARKER}))
    monkeypatch.setattr(
        events.os, "write", lambda *a: (_ for _ in ()).throw(OSError(MARKER))
    )
    events.emit("http.request", component="http", outcome="success", logger=Broken())


def test_B01_B03_server_id_and_no_lazy_user(observed_events):
    request = RequestFactory().get(
        "/", HTTP_X_REQUEST_ID=MARKER, HTTP_X_INSTITUTION_ID="999"
    )

    class LazyTrap:
        def __getattr__(self, name):
            raise AssertionError("middleware touched lazy user")

    request.user = LazyTrap()
    response = ObservabilityMiddleware(lambda req: HttpResponse())(request)
    value = response["X-Request-ID"]
    assert UUID(value).version == 4
    assert value != MARKER
    event = observed_events()[-1]
    assert event["request_id"] == event["correlation_id"] == value
    assert "institution_id" not in event
    assert events.context() == {}


def test_B04_H02_concurrent_institutions(observed_events):
    barrier = Barrier(2)

    def run(tenant):
        def view(request):
            events.bind_context(institution_id=tenant)
            barrier.wait(timeout=5)
            assert events.context()["institution_id"] == tenant
            return HttpResponse()

        result = ObservabilityMiddleware(view)(RequestFactory().get("/"))
        assert events.context() == {}
        return result["X-Request-ID"]

    with ThreadPoolExecutor(2) as pool:
        ids = list(pool.map(run, [11, 22]))
    assert len(set(ids)) == 2
    observed = {row["request_id"]: row["institution_id"] for row in observed_events()}
    assert observed == dict(zip(ids, [11, 22], strict=True))


def test_B05_reset_after_exception(observed_events):
    def bad(request):
        events.bind_context(institution_id=123)
        raise ValueError(MARKER)

    with pytest.raises(ValueError):
        ObservabilityMiddleware(bad)(RequestFactory().get("/"))
    assert events.context() == {}
    ObservabilityMiddleware(lambda req: HttpResponse())(RequestFactory().get("/"))
    assert "institution_id" not in observed_events()[-1]


def test_A05_production_like_500_one_terminal(observed_events):
    with override_settings(
        ROOT_URLCONF=__name__, DEBUG=False, ALLOWED_HOSTS=["testserver"]
    ):
        client = Client(raise_request_exception=False)
        response = client.get("/explode/", HTTP_X_REQUEST_ID=MARKER)
    rows = [row for row in observed_events() if row["event"] == "http.request"]
    assert response.status_code == 500
    assert len(rows) == 1
    assert rows[0]["level"] == "ERROR"
    assert rows[0]["request_id"] == response["X-Request-ID"]
    assert rows[0]["exception_type"] == "RuntimeError"
    assert rows[0]["stack"] and MARKER not in json.dumps(rows)
    assert events.context() == {}


def test_A06_B06_B08_real_worker_retry_chain(observed_events):
    app = Celery("bk022-foundation", broker="memory://", set_as_current=False)
    app.conf.update(
        task_always_eager=False,
        task_ignore_result=True,
        worker_hijack_root_logger=False,
        worker_redirect_stdouts=False,
        task_default_queue="bk022-foundation",
    )
    completed = Event()
    seen = []

    @app.task(bind=True, name="tests.bk022_foundation_parent", max_retries=3)
    def parent(self):
        seen.append(events.context())
        if self.request.retries == 0:
            raise self.retry(exc=ValueError(MARKER), countdown=0)
        child.delay()

    @app.task(name="tests.bk022_foundation_child")
    def child():
        seen.append(events.context())
        completed.set()

    causal = events.new_id()
    old = logging.getLogger().level
    try:
        with (
            setup_default_app(app),
            start_worker(app, pool="solo", perform_ping_check=False, loglevel="INFO"),
        ):
            logging.getLogger().addHandler(observed_events.handler)
            token = events.replace_context(
                request_id=causal,
                correlation_id=causal,
                service="web",
                institution_id=123,
            )
            try:
                result = parent.delay()
            finally:
                events.reset_context(token)
            assert completed.wait(15)
        assert len(seen) == 3
        assert {row["correlation_id"] for row in seen} == {causal}
        assert {row["request_id"] for row in seen} == {causal}
        assert seen[0]["task_id"] == seen[1]["task_id"] == result.id
        assert [row["attempt"] for row in seen] == [1, 2, 1]
        assert all("institution_id" not in row for row in seen)
        rows = observed_events()
        assert any(row["event"] == "task.retry" for row in rows)
        assert any(row["event"] == "task.published" for row in rows)
        assert MARKER not in json.dumps(rows)
        assert events.context() == {}
    finally:
        logging.getLogger().setLevel(old)
        app.close()


@pytest.mark.parametrize("header", [None, "", MARKER, "1111", 12])
def test_B10_B11_missing_invalid_headers(header, observed_events):
    from config.observability import celery_signals

    request = SimpleNamespace(
        headers={"clarus_correlation_id": header, "clarus_request_id": MARKER},
        retries=0,
        delivery_info={},
    )
    task = SimpleNamespace(request=request, name="tests.bk022.invalid")
    celery_signals.started(sender=task, task_id=events.new_id())
    try:
        assert events.valid_id(events.context()["correlation_id"])
        assert events.context()["correlation_origin"] == "task"
        assert "request_id" not in events.context()
    finally:
        celery_signals.finished(sender=task)
    assert events.context() == {}


@pytest.mark.integration
def test_A06_B06_cross_process_redis_worker(tmp_path, observed_events):
    import os
    import subprocess
    import sys
    import time
    from pathlib import Path

    broker = os.environ.get("CLARUS_INTEGRATION_BROKER_URL")
    if not broker:
        pytest.skip("dedicated Redis broker required")
    queue = "bk022-" + events.new_id()
    app = Celery("bk022-publisher", broker=broker, set_as_current=False)
    log = tmp_path / "worker.jsonl"
    causal = events.new_id()
    with log.open("w", encoding="utf-8") as stderr:
        worker = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "celery",
                "-A",
                "tests.observability_worker:app",
                "worker",
                "-P",
                "solo",
                "-Q",
                queue,
                "--without-gossip",
                "--without-mingle",
                "--without-heartbeat",
                "--loglevel",
                "WARNING",
            ],
            cwd=Path(__file__).resolve().parents[1],
            env=dict(os.environ),
            stdout=subprocess.DEVNULL,
            stderr=stderr,
        )
        try:
            token = events.replace_context(
                request_id=causal,
                correlation_id=causal,
                service="web",
                institution_id=987,
            )
            try:
                app.send_task("tests.bk022.process_parent", queue=queue)
            finally:
                events.reset_context(token)
            deadline = time.monotonic() + 35
            while time.monotonic() < deadline:
                rows = []
                for line in log.read_text(encoding="utf-8").splitlines():
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        pytest.fail("worker wrote a non-JSON stderr line")
                    if row.get("schema") == events.SCHEMA:
                        rows.append(row)
                if any(
                    row.get("task_name") == "tests.bk022.process_child"
                    and row["event"] == "task.succeeded"
                    for row in rows
                ):
                    break
                assert worker.poll() is None, log.read_text(encoding="utf-8")
                time.sleep(0.1)
            else:
                pytest.fail(
                    "worker did not complete causal chain: "
                    + log.read_text(encoding="utf-8")
                )
            tasks = [row for row in rows if row["event"].startswith("task.")]
            assert {row["correlation_id"] for row in tasks} == {causal}
            assert all(row["request_id"] == causal for row in tasks)
            assert all("institution_id" not in row for row in tasks)
            starts = [row for row in tasks if row["event"] == "task.started"]
            assert sorted(row["attempt"] for row in starts) == [1, 1, 2]
            assert sum(row["event"] == "task.retry" for row in tasks) == 1
            assert "PRIVATE_WORKER_MARKER" not in log.read_text(encoding="utf-8")
        finally:
            worker.terminate()
            worker.wait(timeout=15)
            with app.connection_for_write() as connection:
                connection.default_channel.queue_delete(queue)
            app.close()


def test_A05_exact_production_subprocess(tmp_path):
    import os
    import subprocess
    import sys
    from pathlib import Path

    environment = dict(
        os.environ,
        **STORAGE_ENV,
        DJANGO_SETTINGS_MODULE="config.settings.production",
        DJANGO_SECRET_KEY="synthetic-bk022-production-probe-" + "x" * 40,
        DJANGO_DEBUG="false",
        DJANGO_ALLOWED_HOSTS="testserver",
        CLARUS_PUBLIC_BASE_URL="https://testserver",
        PYTHON_DOTENV_DISABLED="1",
        OPENAI_API_KEY="fake-not-used",
        CELERY_BROKER_URL=RUNTIME_ENV["CELERY_BROKER_URL"],
        CACHE_URL=RUNTIME_ENV["CACHE_URL"],
        CLARUS_REDIS_CA_FILE=RUNTIME_ENV["CLARUS_REDIS_CA_FILE"],
        CLARUS_INSTITUTION_AI_RATE="10/min",
        MEDIA_ROOT=str(tmp_path),
    )
    code = """
import json, django
django.setup()
from django.conf import settings
from django.test import Client
settings.ROOT_URLCONF = 'tests.test_observability_foundation'
response = Client(raise_request_exception=False).get('/explode/')
assert response.status_code == 500
print(json.dumps({'request_id':response['X-Request-ID']}))
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parents[1],
        env=environment,
        capture_output=True,
        text=True,
        timeout=25,
    )
    assert result.returncode == 0, result.stderr
    request_id = json.loads(result.stdout)["request_id"]
    rows = [json.loads(line) for line in result.stderr.splitlines() if line.strip()]
    assert len(rows) == 1
    row = rows[0]
    assert row["event"] == "http.request" and row["request_id"] == request_id
    assert row["exception_type"] == "RuntimeError" and row["stack"]
    assert events.validate_event(row)
    assert MARKER not in result.stderr


def test_B02_valid_client_uuid_never_adopted(observed_events):
    supplied = events.new_id()
    request = RequestFactory().get("/", HTTP_X_REQUEST_ID=supplied)
    response = ObservabilityMiddleware(lambda req: HttpResponse())(request)
    assert response["X-Request-ID"] != supplied, "client identity was adopted"
    assert observed_events()[-1]["correlation_id"] != supplied


def test_H07_foreign_exception_sanitized(observed_events):
    try:
        raise ValueError(MARKER)
    except ValueError:
        logging.getLogger("pypdf").exception(MARKER)
    row = observed_events()[-1]
    assert row["event"] == "logger.event"
    assert MARKER not in json.dumps(row), "exception message leaked"
    assert row["exception_type"] == "ValueError"


def test_I01_bad_exception_metadata_is_fail_open(observed_events):
    class BadMetadata(Exception):
        @property
        def sqlstate(self):
            raise RuntimeError(MARKER)

    assert events.exception_fields(BadMetadata(MARKER)) == {}
    response = ObservabilityMiddleware(lambda request: HttpResponse())(
        RequestFactory().get("/")
    )
    assert response.status_code == 200 and response["X-Request-ID"]
    assert events.context() == {}


def test_I01_formatter_failure_does_not_fail_request(monkeypatch, observed_events):
    def broken(*args, **kwargs):
        raise TypeError(MARKER)

    monkeypatch.setattr("config.observability.formatting.json.dumps", broken)
    response = ObservabilityMiddleware(lambda request: HttpResponse())(
        RequestFactory().get("/")
    )
    assert response.status_code == 200
    assert observed_events()[-1]["event"] == "telemetry.degraded"
    assert events.context() == {}
