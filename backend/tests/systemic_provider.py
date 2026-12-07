"""Deterministic synthetic SDK boundary, shared by pytest and Celery."""

import hashlib
import json
import math
import os
import re
import socket
import struct
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

CALLS = []
_INSTALLED = False
_TEST_PORTS = set()
_SCRIPT_COUNTS = {}
_SCRIPT_LOCK = threading.Lock()
_RECORD_LOCK = threading.Lock()


def vector(text):
    values = [0.0] * 1536
    for token in re.findall(r"\w+", text.casefold()):
        digest = hashlib.sha256(token.encode()).digest()
        values[int.from_bytes(digest[:4], "big") % 1536] += 1
    norm = math.sqrt(sum(x * x for x in values)) or 1
    # pgvector stores float32; compare the exact stored representation.
    return [struct.unpack("f", struct.pack("f", x / norm))[0] for x in values]


def record(kind, params):
    row = {
        "kind": kind,
        "pid": os.getpid(),
        "queue": os.environ.get("BK023_QUEUE", "pytest"),
        **params,
    }
    root = Path(os.environ["MEDIA_ROOT"]).parent
    # S-04 has concurrent HTTP threads in one PID. Independent Windows append
    # handles can overlap; keep the complete test-trace record under one lock.
    # Each PID already has a separate file; no domain/provider behavior changes.
    with _RECORD_LOCK:
        CALLS.append(row)
        with (root / f"provider-{os.getpid()}.jsonl").open(
            "a", encoding="utf-8"
        ) as stream:
            stream.write(json.dumps(row, ensure_ascii=True) + "\n")


def allow_test_port(port):
    """Explicit test-process capability; never reads ambient production settings."""
    if type(port) is not int or not 1024 < port < 65536:
        raise ValueError("Invalid test loopback port")
    _TEST_PORTS.add(port)


def scripted(kind, params):
    """One P1 SDK fake, with optional owned-file scripts shared with the worker."""
    root = Path(os.environ["MEDIA_ROOT"]).parent
    queue = os.environ.get("BK023_QUEUE", "pytest")
    path = root / f"script-{queue}.json"
    if not path.exists():
        return {}
    script = json.loads(path.read_text(encoding="utf-8"))
    for number, rule in enumerate(script["rules"]):
        if rule["kind"] != kind or rule.get("contains", "") not in str(params):
            continue
        with _SCRIPT_LOCK:
            key = (script["id"], number)
            index = _SCRIPT_COUNTS.get(key, 0)
            _SCRIPT_COUNTS[key] = index + 1
        actions = rule["actions"]
        action = actions[min(index, len(actions) - 1)]
        if gate := action.get("gate"):
            from .systemic_support import publish_ready

            payload = {"pid": os.getpid(), "kind": kind}
            if (
                os.environ.get("DJANGO_SETTINGS_MODULE")
                == "tests.systemic_linux_settings"
            ):
                from celery import current_task

                from .systemic_linux_support import process_identity

                payload["identity"] = process_identity(os.getpid())
                executing = current_task._get_current_object()
                if executing is not None:
                    payload.update(
                        task_id=executing.request.id,
                        attempt=executing.request.retries + 1,
                        redelivered=bool(
                            executing.request.delivery_info.get("redelivered")
                        ),
                    )
            publish_ready(root / (gate + ".hit"), payload)
            deadline = time.monotonic() + 40
            while not (root / (gate + ".release")).exists():
                if time.monotonic() >= deadline:
                    raise AssertionError("ENV provider gate supervisor deadline")
                threading.Event().wait(0.02)
        error = action.get("error")
        if error:
            import httpx2 as httpx
            import openai

            request = httpx.Request(
                "POST", "https://synthetic.invalid/PRIVATE-CREDENTIAL"
            )
            if error == "timeout":
                raise openai.APITimeoutError(request=request)
            status = int(error)
            response = httpx.Response(status, request=request)
            error_type = {
                401: openai.AuthenticationError,
                429: openai.RateLimitError,
                500: openai.InternalServerError,
            }.get(status, openai.APIStatusError)
            raise error_type(
                "PRIVATE-EXCEPTION",
                response=response,
                body={"private": "PRIVATE-PROVIDER-METADATA"},
            )
        return action
    return {}


class Embeddings:
    def create(self, *, input, **kwargs):
        record("embedding", {"input": input, **kwargs})
        scripted("embedding", {"input": input, **kwargs})
        return SimpleNamespace(
            data=[
                SimpleNamespace(index=i, embedding=vector(t))
                for i, t in enumerate(input)
            ],
            usage=SimpleNamespace(prompt_tokens=1, total_tokens=1),
            _request_id="bk023-embedding",
        )


class Responses:
    def create(self, **kwargs):
        record("generation", kwargs)
        action = scripted("generation", kwargs)
        markers = sorted(set(re.findall(r"EVID-[A-Za-z0-9-]+", kwargs["input"])))
        answer = "Synthetic evidence: " + ", ".join(markers)
        return SimpleNamespace(
            status=action.get("status", "completed"),
            output_text=None if action.get("malformed") else answer,
            model=kwargs["model"],
            usage=None
            if action.get("no_usage")
            else SimpleNamespace(input_tokens=1, output_tokens=1, total_tokens=2),
            _request_id="bk023-generation",
        )


class FakeOpenAI:
    def __init__(self, *, api_key, **kwargs):
        if api_key != "bk023-synthetic-only":
            raise AssertionError("Non-synthetic provider credential")
        self.embeddings = Embeddings()
        self.responses = Responses()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def network_installed():
    return _INSTALLED


def install_network(m):
    global _INSTALLED
    if _INSTALLED:
        return
    if m.get("profile") == "linux-prefork":
        from .systemic_linux_support import allowed_network

        allowed = allowed_network(m)
    else:
        allowed = {
            ("127.0.0.1", int(m["pg_port"])),
        }
        if m.get("profile") not in {"pg-only", "ci-pg", "r5-f07"}:
            allowed.add(("127.0.0.1", int(m["redis_port"])))

    def audit(event, args):
        if event in {"socket.connect", "socket.sendto"}:
            address = args[1] if event == "socket.connect" else args[-1]
            if (
                not isinstance(address, tuple)
                or address[:2] not in allowed
                and address[:2] not in {("127.0.0.1", p) for p in _TEST_PORTS}
            ):
                raise PermissionError(f"BK023 blocked egress: {address!r}")
        if event == "socket.getaddrinfo":
            host, port = args[:2]
            if (host, port) not in allowed and (host, port) not in {
                ("127.0.0.1", p) for p in _TEST_PORTS
            }:
                raise PermissionError(f"BK023 blocked DNS/egress: {host!r}")

    sys.addaudithook(audit)
    _INSTALLED = True


def install(m):
    # Guard is installed before importing the SDK and before Django/Celery.
    install_network(m)
    os.environ["OPENAI_API_KEY"] = "bk023-synthetic-only"
    import openai

    openai.OpenAI = FakeOpenAI
    # Exercise the same protection in EVERY process, before domain imports.
    with socket.socket() as probe:
        try:
            probe.connect(("203.0.113.1", 443))
        except PermissionError:
            pass
        else:
            raise AssertionError("External network guard failed")
