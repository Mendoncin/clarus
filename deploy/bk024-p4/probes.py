"""Integration probes executed on the private P4 Compose network."""

import json
import os
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Barrier
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

import django
import redis

assert os.environ.get("CLARUS_BK024_P4_TLS") == "1"
django.setup()

from apps.accounts.models import User  # noqa: E402
from apps.assistants.models import Assistant  # noqa: E402
from apps.documents.models import Document  # noqa: E402
from apps.institutions.models import Institution  # noqa: E402
from config.celery import app  # noqa: E402
from config.throttling import enforce_institution_ai_limit  # noqa: E402
from django.conf import settings  # noqa: E402
from django.core.cache import cache  # noqa: E402
from django.test import override_settings  # noqa: E402
from kombu import Connection  # noqa: E402
from kombu.exceptions import OperationalError  # noqa: E402
from rest_framework.authtoken.models import Token  # noqa: E402
from rest_framework.exceptions import Throttled  # noqa: E402

PRIVATE = dict(
    line.split("=", 1) for line in Path("/run/p4-probe.env").read_text().splitlines()
)
TLS = settings.CELERY_BROKER_USE_SSL
BROKER = "clarus:broker:"
COUNTER = "p4:restart-budget"


def client(name, **options):
    return redis.Redis.from_url(
        PRIVATE[f"CLARUS_P4_{name}_URL"],
        **(TLS | {"socket_timeout": 2, "socket_connect_timeout": 2} | options),
    )


@contextmanager
def expect(error_type, message=None):
    try:
        yield
    except error_type as error:
        if message is not None:
            assert message in str(error).lower(), type(error).__name__
    else:
        raise AssertionError(f"Expected {error_type.__name__}")


def transport():
    from importlib.metadata import version

    print({name: version(name) for name in ("celery", "kombu", "redis")})
    for service, name, limit in (
        ("broker", "BROKER_PROBE", 32),
        ("cache", "CACHE_PROBE", 24),
    ):
        with client(name) as probe:
            result = probe.info("server")
            assert result["valkey_version"] == "8.1.13"
            assert result["arch_bits"] == 64
            assert probe.config_get("maxmemory-policy") == {
                "maxmemory-policy": "noeviction"
            }
            assert int(probe.config_get("maxmemory")["maxmemory"]) == limit * 1024**2
            print(service, result["valkey_version"], result["redis_version"], limit)
    with app.connection_for_read() as connection:
        assert connection.ssl == TLS
        connection.ensure_connection(max_retries=0)
    assert app.backend.__class__.__name__ == "DisabledBackend"
    # Kombu passes the same required TLS options to redis-py on its producer path.
    with Connection(
        PRIVATE["CLARUS_P4_PRODUCER_URL"],
        ssl=TLS | {"ssl_ca_certs": "/etc/ssl/certs/ca-certificates.crt"},
        transport_options=app.conf.broker_transport_options,
    ) as connection:
        with expect(OperationalError, "certificate verify failed"):
            connection.ensure_connection(max_retries=0)
    with client("WORKER") as connection:
        with connection.lock(BROKER + "p4:lua-lock", timeout=10, blocking_timeout=2):
            assert connection.exists(BROKER + "p4:lua-lock")
        assert not connection.exists(BROKER + "p4:lua-lock")
    with client(
        "CACHE", ssl_ca_certs="/etc/ssl/certs/ca-certificates.crt"
    ) as connection:
        with expect(redis.exceptions.ConnectionError, "certificate verify failed"):
            connection.ping()
    address = socket.gethostbyname("cache")
    cache_client = client("CACHE")
    params = cache_client.connection_pool.connection_kwargs
    with redis.Redis(
        host=address,
        ssl=True,
        username=params["username"],
        password=params["password"],
        **TLS,
    ) as connection:
        with expect(redis.exceptions.ConnectionError, "ip address mismatch"):
            connection.ping()
    with client("CACHE", password="synthetic-invalid-password") as connection:
        # Redis URL credentials take priority over keyword arguments.
        altered = connection.connection_pool.connection_kwargs | {
            "password": "synthetic-invalid-password"
        }
        connection.connection_pool.disconnect()
        with redis.Redis(
            connection_pool=redis.ConnectionPool(
                connection_class=redis.SSLConnection, **altered
            )
        ) as invalid:
            with expect(redis.exceptions.AuthenticationError):
                invalid.ping()
    with redis.Redis(
        host="cache",
        ssl=True,
        username="disabled",
        password=PRIVATE["CLARUS_P4_DISABLED_PASSWORD"],
        **TLS,
    ) as connection:
        with expect(redis.exceptions.AuthenticationError):
            connection.ping()
    with redis.Redis(
        host="cache", socket_timeout=2, socket_connect_timeout=2
    ) as connection:
        with expect(redis.exceptions.ConnectionError):
            connection.ping()
    for name, foreign in (
        ("PRODUCER", "cache"),
        ("WORKER", "cache"),
        ("CACHE", "broker"),
    ):
        with client(name) as connection:
            params = connection.connection_pool.connection_kwargs
            with redis.Redis(
                host=foreign,
                ssl=True,
                username=params["username"],
                password=params["password"],
                **TLS,
            ) as denied:
                with expect(redis.exceptions.AuthenticationError):
                    denied.ping()
            with expect(redis.exceptions.NoPermissionError):
                connection.config_get("maxmemory")
            with expect(redis.exceptions.NoPermissionError):
                if name == "CACHE":
                    connection.set(BROKER + "foreign", "x")
                else:
                    connection.lpush("clarus:1:foreign", "x")
    print("TLS, ACL, isolamento, result backend e limites confirmados")


def expired():
    with client("CACHE") as connection:
        with expect(redis.exceptions.ConnectionError, "certificate has expired"):
            connection.ping()
    print("Certificado expirado rejeitado")


def call(method, path, token, body=None, content_type="application/json"):
    headers = {"Host": "clarus.local", "Authorization": "Token " + token}
    if body is not None:
        headers["Content-Type"] = content_type
    request = Request(
        "http://api:8000" + path, data=body, headers=headers, method=method
    )
    try:
        response = urlopen(request, timeout=45)
    except HTTPError as error:
        response = error
    with response:
        data = response.read()
        return response.status, response.headers, data


def synthetic_tenant():
    slug = uuid4().hex
    institution = Institution.objects.create(name="P4 synthetic", slug=slug)
    user = User.objects.create_user(
        f"{slug}@example.invalid", institution=institution, role="admin"
    )
    assistant = Assistant.objects.create(institution=institution, name="P4 synthetic")
    return assistant, Token.objects.create(user=user).key


def upload(assistant, token, text, expected_header="published"):
    code, _, body = call(
        "POST",
        "/api/documents/",
        token,
        json.dumps({"name": "P4 synthetic", "assistant": assistant.pk}).encode(),
    )
    assert code == 201
    document = Document.objects.get(pk=json.loads(body)["id"])
    boundary = b"p4syntheticboundary"
    body = (
        b"--" + boundary + b'\r\nContent-Disposition: form-data; name="file"; '
        b'filename="p4.txt"\r\nContent-Type: text/plain\r\n\r\n'
        + text
        + b"\r\n--"
        + boundary
        + b"--\r\n"
    )
    code, headers, _ = call(
        "POST",
        f"/api/documents/{document.pk}/file/",
        token,
        body,
        "multipart/form-data; boundary=" + boundary.decode(),
    )
    assert (code, headers.get("X-Clarus-Task-Publication")) == (201, expected_header)
    return document


@contextmanager
def saturated(probe):
    limit = probe.config_get("maxmemory")["maxmemory"]
    key = "p4:synthetic-pressure"
    assert probe.set(key, b"x" * 2**20)
    try:
        assert probe.config_set("maxmemory", 1)
        with expect(redis.exceptions.OutOfMemoryError):
            probe.set("p4:overflow", "x")
        yield
    finally:
        probe.config_set("maxmemory", limit)
        probe.delete(key)


def broker_memory():
    with client("BROKER_PROBE") as probe:
        assistant, token = synthetic_tenant()
        healthy = upload(assistant, token, b"P4 accepted before pressure.")
        assert probe.llen(BROKER + "celery") == 1
        with saturated(probe):
            try:
                app.send_task("config.tasks.ping", retry=False)
            except OperationalError as error:
                assert isinstance(error.__cause__, redis.exceptions.OutOfMemoryError)
            else:
                raise AssertionError("Kombu confirmed a publication under OOM")
            document = upload(
                assistant, token, b"P4 pending under pressure.", "unconfirmed"
            )
            code, headers, body = call(
                "POST", f"/api/documents/{document.pk}/process/", token
            )
            assert (code, headers.get("X-Clarus-Task-Publication")) == (
                503,
                "unconfirmed",
            )
            assert json.loads(body)["code"] == "task_publication_unconfirmed"
            document.refresh_from_db()
            assert document.status == "pending" and document.processing_generation == 1
            assert document.file.size > 0 and not document.chunks.exists()
            assert probe.llen(BROKER + "celery") == 1
        code, headers, _ = call("POST", f"/api/documents/{document.pk}/process/", token)
        assert (code, headers.get("X-Clarus-Task-Publication")) == (202, "published")
        assert probe.llen(BROKER + "celery") == 2
        print("Documentos aceitos para checagem após drenagem", healthy.pk, document.pk)
        with saturated(probe):
            with client("WORKER") as consumer:
                # Reproduce the actual Kombu reserve order at the transport boundary.
                # BRPOP removes the delivery before QoS.append writes HSET/ZADD.
                assert consumer.brpop(BROKER + "celery", timeout=1) is not None
                with expect(redis.exceptions.OutOfMemoryError):
                    with consumer.pipeline() as transaction:
                        transaction.zadd(
                            BROKER + "unacked_index", {"probe": time.time()}
                        )
                        transaction.hset(BROKER + "unacked", "probe", "synthetic")
                        transaction.execute()
                assert probe.llen(BROKER + "celery") == 1
                assert probe.hlen(BROKER + "unacked") == 0
        # Re-dispatch the known synthetic delivery removed in the controlled reserve test.
        code, headers, _ = call("POST", f"/api/documents/{healthy.pk}/process/", token)
        assert (code, headers.get("X-Clarus-Task-Publication")) == (202, "published")
        print("BRPOP retirou a mensagem antes da falha OOM no registro unacked")
        print("Verificar documentos aceitos", healthy.pk, document.pk)


def cache_memory():
    assistant, token = synthetic_tenant()
    other, _ = synthetic_tenant()
    with client("CACHE_PROBE") as probe:
        cache.set("p4:atomic", 0, timeout=10)
        with ThreadPoolExecutor(max_workers=8) as threads:
            counts = list(threads.map(lambda _: cache.incr("p4:atomic"), range(32)))
        assert sorted(counts) == list(range(1, 33))
        assert cache.get("p4:atomic") == 32
        cache.set("p4:expiry", 2, timeout=1)
        time.sleep(1.1)
        assert cache.get("p4:expiry") is None
        with override_settings(CLARUS_INSTITUTION_AI_RATE="1/hour"):
            enforce_institution_ai_limit(assistant.institution_id)
            with expect(Throttled):
                enforce_institution_ai_limit(assistant.institution_id)
            with saturated(probe):
                assert cache.get("p4:atomic") == 32
                with expect(redis.exceptions.OutOfMemoryError):
                    cache.set("p4:blocked", 1, timeout=30)
                with expect(redis.exceptions.OutOfMemoryError):
                    enforce_institution_ai_limit(other.institution_id)
                with expect(Throttled):
                    enforce_institution_ai_limit(assistant.institution_id)
                status, _, _ = call("GET", "/api/me/", token)
                assert status in {500, 503}, status
                print("HTTP throttle durante OOM", status)
            enforce_institution_ai_limit(other.institution_id)
            with expect(Throttled):
                enforce_institution_ai_limit(other.institution_id)
        cache.set(COUNTER, 23, timeout=180)
    print(
        "Cache OOM: leitura preservada, escrita e nova admissão rejeitadas, 32 incrementos únicos"
    )


def cache_concurrency():
    first, _ = synthetic_tenant()
    other, _ = synthetic_tenant()
    start = Barrier(8, timeout=10)

    def attempt(_):
        start.wait()
        try:
            enforce_institution_ai_limit(first.institution_id)
        except Throttled:
            return False
        return True

    with override_settings(CLARUS_INSTITUTION_AI_RATE="1/hour"):
        with ThreadPoolExecutor(max_workers=8) as threads:
            admitted = sum(threads.map(attempt, range(8)))
        assert 1 <= admitted <= 8
        with expect(Throttled):
            enforce_institution_ai_limit(first.institution_id)
        enforce_institution_ai_limit(other.institution_id)
    print(
        f"Janela aproximada: {admitted}/8 requisições simultâneas admitidas sob cota 1/h"
    )


def cache_down():
    with expect(redis.exceptions.ConnectionError):
        cache.get(COUNTER)
    with expect(redis.exceptions.ConnectionError):
        cache.set(COUNTER, 24, timeout=180)
    print("Cache indisponível: leitura e escrita falharam")


def cache_restarted():
    assert cache.get(COUNTER) == 23
    with client("CACHE_PROBE") as probe:
        assert probe.ttl(cache.make_key(COUNTER)) in range(1, 181)
    print("Contador e TTL mantidos após reinício do cache")


def queue_state():
    with client("BROKER_PROBE") as probe:
        details = probe.info("errorstats")
        deliveries = []
        for row in probe.hvals(BROKER + "unacked"):
            message, _, _ = json.loads(row)
            headers = message["headers"]
            deliveries.append(
                {
                    "id": headers["id"],
                    "task": headers["task"],
                    "redelivered": headers.get("redelivered", False),
                }
            )
        print(
            json.dumps(
                {
                    "queued": probe.llen(BROKER + "celery"),
                    "unacked": deliveries,
                    "unacked_index": probe.zcard(BROKER + "unacked_index"),
                    "oom": details.get("errorstat_OOM", {}),
                }
            )
        )


def verify_document(document, expected):
    deadline = time.monotonic() + 170
    while time.monotonic() < deadline:
        document.refresh_from_db()
        assert document.status != Document.Status.FAILED
        if (
            document.status == Document.Status.READY
            and document.chunks.count() == expected
        ):
            break
        time.sleep(0.15)
    else:
        raise AssertionError(
            f"Document {document.pk} failed to produce {expected} chunks"
        )
    chunks = document.chunks.order_by("position")
    for position, chunk in enumerate(chunks.iterator(chunk_size=64)):
        assert (
            chunk.position == position
            and chunk.institution_id == document.institution_id
        )
        assert len(chunk.embedding) == 1536 and sum(chunk.embedding) == 1
    return {
        "status": document.status,
        "chunks": expected,
        "processing_attempt": document.processing_attempt,
        "generation": document.processing_generation,
    }


def workload(label, expected):
    text = f"P4-{label} ".encode()
    if expected == 1:
        text += b"Controlled synthetic workload."
    else:
        text += b"a" * (1500 + 1300 * (expected - 2))
    assistant, token = synthetic_tenant()
    start = time.time()
    document = upload(assistant, token, text)
    print(json.dumps({"id": document.pk, "sent": start, "name": label}), flush=True)
    result = verify_document(document, expected)
    result["ready_seconds"] = round(time.time() - start, 3)
    print(json.dumps(result), flush=True)


def verify_drained():
    for pk in sys.argv[2:]:
        document = Document.objects.get(pk=int(pk))
        print(pk, json.dumps(verify_document(document, 1)))


def broker_down():
    assistant, token = synthetic_tenant()
    document = upload(
        assistant, token, b"P4 pending while broker unavailable.", "unconfirmed"
    )
    code, headers, body = call("POST", f"/api/documents/{document.pk}/process/", token)
    assert (code, headers.get("X-Clarus-Task-Publication")) == (503, "unconfirmed")
    assert json.loads(body)["code"] == "task_publication_unconfirmed"
    document.refresh_from_db()
    assert document.status == "pending" and not document.chunks.exists()
    print("Broker indisponível: publicação não confirmada, documento pendente")


def redis_defaults():
    options = app.conf.broker_transport_options
    for key in (
        "task_acks_late",
        "task_reject_on_worker_lost",
        "worker_prefetch_multiplier",
        "worker_soft_shutdown_timeout",
        "worker_cancel_long_running_tasks_on_connection_loss",
        "task_soft_time_limit",
        "task_time_limit",
        "broker_connection_timeout",
        "broker_connection_retry",
        "broker_connection_retry_on_startup",
        "broker_connection_max_retries",
        "task_publish_retry",
        "task_publish_retry_policy",
    ):
        print(key, app.conf[key])
    from kombu.transport.redis import Channel

    print(
        "visibility_timeout",
        options.get("visibility_timeout", Channel.visibility_timeout),
    )
    print("broker_transport_options", options)


if __name__ == "__main__":
    {
        "transport": transport,
        "expired": expired,
        "broker-memory": broker_memory,
        "cache-memory": cache_memory,
        "cache-concurrency": cache_concurrency,
        "cache-down": cache_down,
        "cache-restarted": cache_restarted,
        "broker-down": broker_down,
        "queue-state": queue_state,
        "verify-drained": verify_drained,
        "defaults": redis_defaults,
        "workload": lambda: workload(sys.argv[2], int(sys.argv[3])),
    }[sys.argv[1]]()
