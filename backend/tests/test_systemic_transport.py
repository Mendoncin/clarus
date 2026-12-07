"""D-16: publisher bounds must preserve the real Redis consumer."""

import json
import time

import pytest
import redis

from .systemic_fixtures import indexed, poll, upload
from .systemic_fixtures import systemic as systemic_fixture
from .systemic_fixtures import tenants as tenants_fixture
from .systemic_p2_support import (
    TCPControl,
    evidence,
    finished,
    transport_rows,
    worker_config,
    write_broker,
)

systemic = systemic_fixture
tenants = tenants_fixture
pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]
TEXT = "prazo matricula " * 120 + "EVID-D16"


def test_C16_consumer_idle_brpop_reconnect_sequence(systemic):
    w = systemic
    timings = []
    with redis.Redis.from_url(w.app.conf.broker_url) as client:
        for _ in range(30):
            started = time.monotonic()
            assert client.ping()
            timings.append((time.monotonic() - started) * 1000)
    with TCPControl(upstream=w.worker.m["redis_port"]) as proxy:
        first = upload(w, w.a, TEXT)
        w.worker.start(
            extra_env=worker_config(
                w,
                port=proxy.port,
                read_url=f"redis://127.0.0.1:{proxy.port}/0",
                consumer_trace=True,
            )
        )
        indexed(w, first, TEXT)
        before = sum(r["kind"] == "brpop_idle" for r in transport_rows(w))
        idle_start = time.monotonic()
        poll(
            lambda: (
                sum(r["kind"] == "brpop_idle" for r in transport_rows(w)) >= before + 12
            ),
            stage="12 real idle BRPOP cycles",
            worker=w.worker,
            seconds=35,
        )
        idle_seconds = time.monotonic() - idle_start
        assert idle_seconds > 2 * w.app.conf.broker_transport_options["socket_timeout"]
        idle_rows = transport_rows(w)
        assert not [r for r in idle_rows if r["kind"] == "brpop_error"]
        assert {r["timeout"] for r in idle_rows if r["kind"] == "brpop_start"} == {1}
        after_idle = upload(w, w.b, TEXT + " EVID-AFTER-IDLE")
        indexed(w, after_idle, TEXT + " EVID-AFTER-IDLE")
        finished(w, "index_document", 2)
        proxy.drop_connections()  # Disconnect only this owned consumer transport.
        docs = [upload(w, w.a, TEXT + f" EVID-SEQ-{n}") for n in range(3)]
        for n, doc in enumerate(docs):
            indexed(w, doc, TEXT + f" EVID-SEQ-{n}")
        finished(w, "index_document", 5)
        rows = transport_rows(w)
        assert proxy.accepts >= 2, "CONSUMER_DID_NOT_RECONNECT"
        assert sum(r["kind"] == "brpop_delivery" for r in rows) >= 10
        assert all(doc.processing_attempt == 1 for doc in [first, after_idle, *docs])
        w.worker.stop()
    evidence(
        "C16",
        idle_seconds=round(idle_seconds, 3),
        brpop_timeout=1,
        brpop_idle_cycles=sum(r["kind"] == "brpop_idle" for r in rows),
        brpop_deliveries=sum(r["kind"] == "brpop_delivery" for r in rows),
        consumer_reconnections=proxy.accepts,
        ping_max_ms=round(max(timings), 3),
        ping_median_ms=round(sorted(timings)[len(timings) // 2], 3),
        transport_options=dict(w.app.conf.broker_transport_options),
    )


def test_C16_timeout_does_not_mean_not_delivered(systemic):
    w = systemic
    with TCPControl(
        upstream=w.worker.m["redis_port"], lose_publish_reply=True
    ) as proxy:
        with write_broker(w, proxy.port):
            doc = upload(w, w.a, TEXT)
        assert proxy.publish_sent.is_set() and proxy.replies_withheld > 0
        assert any(e["event"] == "task.publish_failed" for e in w.events())
        # Independent direct Redis connection observes acceptance despite timeout.
        with redis.Redis.from_url(w.app.conf.broker_url) as client:
            messages = [json.loads(raw) for raw in client.lrange(w.worker.queue, 0, -1)]
        assert messages, "ACK_LOSS_DID_NOT_REACH_REDIS"
        ids = {m["headers"]["id"] for m in messages}
        assert len(ids) == 1
        w.worker.start()
        indexed(w, doc, TEXT)
        finished(w, "process_document", len(messages))
        assert doc.processing_attempt == 1
        w.worker.stop()
    evidence(
        "C16-ambiguous",
        publication_failure_observed=True,
        accepted_messages=len(messages),
        logical_task_ids=len(ids),
        final_chunks=doc.chunks.count(),
        processing_attempt=doc.processing_attempt,
        conclusion="timeout is not proof of non-delivery; duplicate delivery converges",
    )
