"""Bounded commands invoked by the outside supervisor, never a broker replayer."""

import hashlib
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

from .systemic_provider import install
from .systemic_support import configure, preflight

m = configure("/run/bk023/manifest.json")
install(m)
preflight()

import django  # noqa: E402

django.setup()

import redis  # noqa: E402
from django.core.management import call_command  # noqa: E402

from .systemic_linux_support import checked_kill, process_identity  # noqa: E402

root = Path(m["root"])
command = sys.argv[1]
if command == "controls":
    import socket
    import sys as system

    import celery
    import django as framework
    import kombu
    import openai

    try:
        socket.create_connection(("203.0.113.1", 443), timeout=0.1)
    except PermissionError:
        blocked = True
    else:
        raise AssertionError("external network allowed")
    try:
        Path("/src/backend/.bk023-write-probe").write_text("must fail")
    except OSError:
        readonly = True
    else:
        raise AssertionError("code mount writable")
    from .systemic_provider import FakeOpenAI

    assert openai.OpenAI is FakeOpenAI
    assert not Path("/src/docs").exists() and not Path("/src/.git").exists()
    assert not Path("/src/backend/.env").exists()
    print(
        json.dumps(
            {
                "egress_blocked": blocked,
                "code_readonly": readonly,
                "host_evidence_and_git_not_mounted": True,
                "python": system.version.split()[0],
                "django": framework.get_version(),
                "celery": celery.__version__,
                "kombu": kombu.__version__,
                "redis_py": redis.__version__,
                "openai": openai.__version__,
                "uid": os.getuid(),
            }
        )
    )
elif command == "setup":
    from celery import signals

    from .systemic_fixtures import upload
    from .test_documents_api import tenants

    call_command("migrate", verbosity=0)
    factory = getattr(tenants, "__wrapped__", None) or tenants._get_wrapped_function()
    a, b = factory()
    text = "prazo matricula " * 120 + "EVID-S43"

    def published(sender=None, headers=None, **kwargs):
        with (root / "publications.jsonl").open("a") as stream:
            stream.write(
                json.dumps(
                    {"task": sender, "id": headers["id"], "retries": headers["retries"]}
                )
                + "\n"
            )

    signals.after_task_publish.connect(published, weak=False)
    doc = upload(SimpleNamespace(run=m["run"]), a, text)
    (root / "document.json").write_text(
        json.dumps({"id": doc.pk, "institution": doc.institution_id, "text": text})
    )
    print(json.dumps({"created": doc.pk}))
elif command == "status":
    from apps.documents.models import Document

    data = json.loads((root / "document.json").read_text())
    doc = Document.objects.get(pk=data["id"])
    with redis.Redis.from_url(os.environ["BK023_BROKER"], socket_timeout=5) as client:
        entries = []
        for tag, raw in client.hgetall("unacked").items():
            message, exchange, routing = json.loads(raw)
            assert routing == m["queue"], "foreign message"
            entries.append(
                {
                    "tag": tag.decode(),
                    "id": message["headers"]["id"],
                    "body_sha256": hashlib.sha256(message["body"].encode()).hexdigest(),
                    "reserved_at": client.zscore("unacked_index", tag),
                    "redelivered": bool(
                        message.get("redelivered")
                        or message.get("properties", {})
                        .get("delivery_info", {})
                        .get("redelivered")
                    ),
                }
            )
        now = client.time()
        result = {
            "unacked": entries,
            "queue_depth": client.llen(m["queue"]),
            "redis_time": now[0] + now[1] / 1e6,
            "document": {
                "status": doc.status,
                "generation": doc.processing_generation,
                "attempt": doc.processing_attempt,
                "text_present": bool(doc.processed_text),
                "chunks": doc.chunks.count(),
            },
        }
    print(json.dumps(result))
elif command == "kill":
    main = json.loads(sys.argv[2])
    target = json.loads(sys.argv[3])
    checked_kill(main, target, group=sys.argv[4] == "group")
    print(
        json.dumps(
            {"signal": "SIGKILL", "target": target, "group": sys.argv[4] == "group"}
        )
    )
elif command == "foreign-kill-control":
    from .systemic_support import EnvironmentRejected

    own = process_identity(os.getpid())
    try:
        checked_kill(own, own, group=False)
    except EnvironmentRejected:
        print(json.dumps({"foreign_pid_rejected_before_kill": True}))
    else:
        raise AssertionError("unsafe PID accepted")
elif command == "verify":
    import struct

    from apps.documents.chunking import chunk_text
    from apps.documents.indexing import search_chunks
    from apps.documents.models import Document

    from .systemic_provider import vector

    data = json.loads((root / "document.json").read_text())
    doc = Document.objects.get(pk=data["id"])
    rows = list(doc.chunks.order_by("position"))
    assert (
        doc.status == "ready"
        and doc.processing_generation == 0
        and doc.processing_attempt == 1
    )
    assert [r.position for r in rows] == list(range(len(rows)))
    assert [r.text for r in rows] == chunk_text(data["text"])
    assert all(r.institution_id == data["institution"] for r in rows)
    assert all(
        struct.pack("1536f", *r.embedding) == struct.pack("1536f", *vector(r.text))
        for r in rows
    )
    found = search_chunks(
        institution_id=doc.institution_id,
        assistant_id=doc.assistant_id,
        query="prazo matricula",
        limit=50,
    )
    assert {r.pk for r in found} == {r.pk for r in rows}
    print(
        json.dumps(
            {"integrity": "passed", "chunks": len(rows), "generation": 0, "attempt": 1}
        )
    )
elif command == "recover":
    call_command(
        "index_documents",
        document_id=json.loads((root / "document.json").read_text())["id"],
    )
else:
    raise ValueError("unsupported driver command")
