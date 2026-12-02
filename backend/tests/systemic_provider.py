"""Deterministic synthetic SDK boundary, shared by pytest and Celery."""

import hashlib
import json
import math
import os
import re
import socket
import struct
import sys
from pathlib import Path
from types import SimpleNamespace

CALLS = []
_INSTALLED = False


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
    CALLS.append(row)
    root = Path(os.environ["MEDIA_ROOT"]).parent
    with (root / f"provider-{os.getpid()}.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=True) + "\n")


class Embeddings:
    def create(self, *, input, **kwargs):
        record("embedding", {"input": input, **kwargs})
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
        markers = sorted(set(re.findall(r"EVID-[A-Za-z0-9-]+", kwargs["input"])))
        answer = "Synthetic evidence: " + ", ".join(markers)
        return SimpleNamespace(
            status="completed",
            output_text=answer,
            model=kwargs["model"],
            usage=SimpleNamespace(input_tokens=1, output_tokens=1, total_tokens=2),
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
    allowed = {("127.0.0.1", int(m["pg_port"])), ("127.0.0.1", int(m["redis_port"]))}

    def audit(event, args):
        if event in {"socket.connect", "socket.sendto"}:
            address = args[1] if event == "socket.connect" else args[-1]
            if not isinstance(address, tuple) or address[:2] not in allowed:
                raise PermissionError(f"BK023 blocked egress: {address!r}")
        if event == "socket.getaddrinfo":
            host, port = args[:2]
            if (host, port) not in allowed:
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
