"""P2-only controls. Domain services and production configuration stay untouched."""

import json
import os
import select
import socket
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from .systemic_provider import allow_test_port
from .systemic_support import manifest, preflight, publish_ready


def root():
    return Path(manifest()["root"])


def script(queue="pytest", *rules):
    path = root() / f"script-{queue}.json"
    publish_ready(path, {"id": uuid.uuid4().hex, "rules": list(rules)})
    return path


def rule(kind, *actions, contains=""):
    return {"kind": kind, "contains": contains, "actions": list(actions)}


def evidence(name, **data):
    # No payloads/credentials/absolute paths in these intentionally small summaries.
    publish_ready(root() / (name + ".evidence.json"), data)


def events(w):
    from config.observability.metrics import read_events

    text = (
        w.worker.log_path.read_text(encoding="utf-8")
        if w.worker.log_path.exists()
        else ""
    )
    return read_events(text.splitlines())[0]


def task_events(w, suffix, event=None):
    return [
        row
        for row in events(w)
        if row.get("task_name", "").endswith("." + suffix)
        and (event is None or row["event"] == event)
    ]


def worker_config(w, **values):
    publish_ready(root() / f"p2-{w.worker.queue}.json", values)
    return {
        "BK023_P2": "1",
        **({"BK023_P2_PORT": str(values["port"])} if "port" in values else {}),
    }


def install_worker(app):
    """Passive publish observation plus optional transport/storage boundary faults."""
    from celery import signals
    from django.core.files.storage import FileSystemStorage

    queue = os.environ["BK023_QUEUE"]
    config = json.loads((root() / f"p2-{queue}.json").read_text())
    if "write_url" in config:
        app.conf.update(CELERY_BROKER_WRITE_URL=config["write_url"])
    if "read_url" in config:
        app.conf.update(CELERY_BROKER_READ_URL=config["read_url"])

    def record(kind, **data):
        with (root() / f"p2-{queue}.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"kind": kind, "pid": os.getpid(), **data}) + "\n")

    def publishing(sender=None, headers=None, **kwargs):
        record(
            "before_publish", task=sender, id=headers["id"], retries=headers["retries"]
        )

    def published(sender=None, headers=None, **kwargs):
        record(
            "after_publish", task=sender, id=headers["id"], retries=headers["retries"]
        )

    def postrun(sender=None, task_id=None, state=None, **kwargs):
        record("postrun", task=sender.name, id=task_id, state=state)

    signals.task_postrun.connect(postrun, weak=False)
    if "port" in config:
        from redis.connection import Connection

        original_connect = Connection._connect

        def connect(self):
            try:
                return original_connect(self)
            except OSError as error:
                if self.port == config["port"]:
                    record(
                        "transport_error",
                        port=self.port,
                        exception_type=type(error).__name__,
                    )
                raise

        Connection._connect = connect

    signals.before_task_publish.connect(publishing, weak=False)
    signals.after_task_publish.connect(published, weak=False)

    if config.get("consumer_trace"):
        from queue import Empty

        from kombu.transport.redis import Channel

        start, read = Channel._brpop_start, Channel._brpop_read

        def brpop_start(self, *args, **kwargs):
            result = start(self, *args, **kwargs)
            record("brpop_start", timeout=self.brpop_timeout)
            return result

        def brpop_read(self, *args, **kwargs):
            try:
                result = read(self, *args, **kwargs)
            except Empty:
                record("brpop_idle")
                raise
            except Exception as error:
                record("brpop_error", exception_type=type(error).__name__)
                raise
            record("brpop_delivery")
            return result

        Channel._brpop_start, Channel._brpop_read = brpop_start, brpop_read
        record("transport_options", options=dict(app.conf.broker_transport_options))

    if config.get("storage_fail"):
        original = FileSystemStorage._open

        def unavailable(self, name, mode="rb"):
            if mode == "rb":
                record("storage_read_failed")
                raise OSError("PRIVATE-STORAGE-EXCEPTION")
            return original(self, name, mode)

        FileSystemStorage._open = unavailable


def transport_rows(w):
    path = root() / f"p2-{w.worker.queue}.jsonl"
    return (
        [json.loads(line) for line in path.read_text().splitlines()]
        if path.exists()
        else []
    )


@contextmanager
def write_broker(w, port):
    """New producer connections, real Redis transport; restore before fixture cleanup."""
    allow_test_port(port)
    app = w.app
    previous = app.conf.broker_write_url
    # Select a fresh producer for this endpoint; never close Kombu shared pools.
    app.amqp._producer_pool = None
    app.conf.update(CELERY_BROKER_WRITE_URL=f"redis://127.0.0.1:{port}/0")
    try:
        assert f":{port}/" in app.connection_for_write().as_uri()
        yield
    finally:
        app.amqp._producer_pool = None
        app.conf.update(CELERY_BROKER_WRITE_URL=previous)


class TCPControl:
    """Owned loopback listener: silent, refused, or forwarding disposable Redis."""

    def __init__(
        self, *, upstream=None, silent=False, refused=False, lose_publish_reply=False
    ):
        preflight()
        self.socket = socket.socket()
        self.socket.bind(("127.0.0.1", 0))
        self.port = self.socket.getsockname()[1]
        allow_test_port(self.port)
        self.upstream, self.silent = upstream, silent
        self.lose_publish_reply = lose_publish_reply
        self.publish_sent = threading.Event()
        self.replies_withheld = 0
        self.accepted = threading.Event()
        self.received = threading.Event()
        self.received_bytes = 0
        self.stopped = threading.Event()
        self.connections = []
        self.threads = []
        self.accepts = 0
        self.bytes_forwarded = 0
        self.lock = threading.Lock()
        if not refused:
            self.socket.listen()
            self.socket.settimeout(0.1)
            thread = threading.Thread(target=self.run, daemon=True)
            self.threads.append(thread)
            thread.start()

    def run(self):
        while not self.stopped.is_set():
            try:
                client, _ = self.socket.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            with self.lock:
                self.connections.append(client)
                self.accepts += 1
            self.accepted.set()
            thread = threading.Thread(
                target=self.drain if self.silent else self.forward,
                args=(client,),
                daemon=True,
            )
            self.threads.append(thread)
            thread.start()

    def drain(self, client):
        # Receive the Redis handshake but never send a reply. Counting bytes
        # establishes that the blocked client reached protocol I/O, not just TCP.
        client.settimeout(0.1)
        while not self.stopped.is_set():
            try:
                data = client.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                return
            if not data:
                return
            self.received_bytes += len(data)
            self.received.set()

    def forward(self, client):
        peer = None
        withhold = False
        try:
            peer = socket.create_connection(("127.0.0.1", self.upstream), timeout=3)
            with self.lock:
                self.connections.append(peer)
            while not self.stopped.is_set():
                readable, _, _ = select.select([client, peer], [], [], 0.1)
                for source in readable:
                    data = source.recv(65536)
                    if not data:
                        return
                    destination = peer if source is client else client
                    if (
                        source is client
                        and self.lose_publish_reply
                        and b"$5\r\nLPUSH\r\n" in data.upper()
                    ):
                        withhold = True
                        self.publish_sent.set()
                    if source is peer and withhold:
                        self.replies_withheld += len(data)
                        continue
                    destination.sendall(data)
                    self.bytes_forwarded += len(data)
        except OSError:
            if not self.stopped.is_set():
                # Transport disconnect is visible to the client; never fake success.
                return
        finally:
            client.close()
            if peer:
                peer.close()

    def drop_connections(self):
        with self.lock:
            connections = list(self.connections)
        for connection in connections:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            connection.close()

    def stop(self):
        self.stopped.set()
        self.socket.close()
        self.drop_connections()
        for thread in self.threads:
            thread.join(timeout=5)
            assert not thread.is_alive(), "ENV owned TCP thread still alive"

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.stop()


def wait_file(name, seconds=20):
    from .systemic_fixtures import poll

    return poll(lambda: (root() / name).exists(), stage=name, seconds=seconds)


def release(name):
    (root() / (name + ".release")).touch()


def assert_private(w, *markers):
    raw = w.events.stream.getvalue()
    if w.worker.log_path.exists():
        raw += w.worker.log_path.read_text(encoding="utf-8")
    for marker in (
        "PRIVATE-EXCEPTION",
        "PRIVATE-CREDENTIAL",
        "PRIVATE-PROVIDER-METADATA",
        *markers,
    ):
        assert marker not in raw, "PRIVATE_DATA_IN_FORMATTED_EVENTS"


def finished(w, suffix, count=1):
    from .systemic_fixtures import poll

    return poll(
        lambda: (
            len(task_events(w, suffix, "task.succeeded"))
            + len(task_events(w, suffix, "task.failed"))
            >= count
        ),
        stage=f"{suffix} terminal count {count}",
        worker=w.worker,
    )


def timeline():
    return round(time.monotonic(), 6)
