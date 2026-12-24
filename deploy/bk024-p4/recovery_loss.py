"""D41 acceptance probe. Run only on the isolated P4 Compose network."""

import json
import socket
import sys
import time

import redis
from kombu import Connection, Consumer, Exchange, Queue
from probes import (
    BROKER,
    PRIVATE,
    TLS,
    Document,
    app,
    client,
    expect,
    synthetic_tenant,
    upload,
    verify_document,
)

QUEUE = Queue("celery", Exchange("celery"), routing_key="celery")


def consume(callback):
    with (
        Connection(
            PRIVATE["CLARUS_P4_WORKER_URL"],
            ssl=TLS,
            transport_options=app.conf.broker_transport_options,
        ) as broker,
        broker.channel() as channel,
        Consumer(
            channel, [QUEUE], no_ack=False, auto_declare=False, on_message=callback
        ),
    ):
        broker.drain_events(timeout=3)


def state(probe):
    return [
        probe.llen(BROKER + "celery"),
        probe.hlen(BROKER + "unacked"),
        probe.zcard(BROKER + "unacked_index"),
    ]


def loss(kind):
    with client("BROKER_PROBE") as probe:
        assert state(probe) == [0, 0, 0]
        assistant, token = synthetic_tenant()
        document = upload(assistant, token, b"Synthetic content for durable recovery")
        if kind == "index":
            from apps.documents import tasks

            def process(message):
                assert message.headers["task"] == tasks.process_document.name
                args, kwargs, _ = message.payload
                tasks.process_document.run(*args, **kwargs)
                message.ack()

            consume(process)
            document.refresh_from_db()
            assert document.index_status == Document.IndexStatus.PENDING
        assert state(probe) == [1, 0, 0]
        used = probe.info("memory")["used_memory"]
        assert probe.config_set("maxmemory", max(used - 1_000_000, 1))
        with expect(redis.exceptions.OutOfMemoryError, "zadd"):
            consume(
                lambda _: (_ for _ in ()).throw(
                    AssertionError("reserve succeeded under OOM")
                )
            )
        assert state(probe) == [0, 0, 0]
        print(
            json.dumps(
                {"kind": kind, "document_id": document.pk, "after_loss": state(probe)}
            )
        )


def relief(_):
    with client("BROKER_PROBE") as probe:
        assert probe.config_set("maxmemory", 32 * 1024**2)
        with expect(socket.timeout):
            consume(
                lambda _: (_ for _ in ()).throw(AssertionError("unexpected redelivery"))
            )
        assert state(probe) == [0, 0, 0]


def verify(identifier):
    document = Document.objects.get(pk=int(identifier))
    result = verify_document(document, 1)
    document.refresh_from_db()
    assert document.index_status == Document.IndexStatus.DONE
    assert document.recovery_count == 1 and document.recovery_kind == ""
    with client("BROKER_PROBE") as probe:
        for _ in range(50):
            if state(probe) == [0, 0, 0]:
                break
            time.sleep(0.1)
        assert state(probe) == [0, 0, 0]
    print(json.dumps(result | {"recovery_count": document.recovery_count}))


def unlimit(_):
    with client("BROKER_PROBE") as probe:
        assert probe.config_set("maxmemory", 32 * 1024**2)
        print(json.dumps({"after_relief": state(probe)}))


if __name__ == "__main__":
    {
        "loss": loss,
        "relief": relief,
        "verify": verify,
        "unlimit": unlimit,
    }[sys.argv[1]](sys.argv[2])
