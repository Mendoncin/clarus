"""Run the private S3 flow against disposable PostgreSQL, Valkey and MotoServer."""

import argparse
import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def wait_until(condition, *, seconds=35):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            result = condition()
            if result:
                return result
        except (OSError, http.client.HTTPException):
            pass
        time.sleep(0.2)
    raise RuntimeError("A local proof condition did not converge.")


def stop(process, *, kill=False):
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGKILL if kill else signal.SIGTERM)
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)


def launch(stack, command, env, log):
    output = stack.enter_context(log.open("xb"))
    process = subprocess.Popen(
        command,
        cwd=ROOT,
        env=env,
        stdout=output,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    stack.callback(stop, process)
    return process


def request(port, method, path, *, token=None, body=None, content_type=None):
    headers = {"Host": "localhost"}
    if token:
        headers["Authorization"] = "Token " + token
    if body is not None:
        headers["Content-Type"] = content_type or "application/json"
        if isinstance(body, dict):
            body = json.dumps(body).encode()
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def run(args, stack, root):
    moto, web_port = free_port(), free_port()
    if web_port == moto:
        web_port = free_port()
    for name in ("web", "worker", "moto"):
        (root / name).mkdir(mode=0o700)

    env = {
        "PATH": os.environ.get("PATH", os.defpath),
        "PYTHONPATH": os.pathsep.join(
            str(ROOT / p) for p in ("backend", "deploy", "deploy/bk024-p5")
        ),
        "PYTHON_DOTENV_DISABLED": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "DJANGO_SETTINGS_MODULE": "p5_moto_settings",
        "DJANGO_SECRET_KEY": "p5-local-synthetic-django-secret",
        "DJANGO_ALLOWED_HOSTS": "localhost,clarus.local",
        "CLARUS_PUBLIC_BASE_URL": "https://clarus.local",
        "CLARUS_INSTITUTION_AI_RATE": "100/hour",
        "CLARUS_DOCUMENT_STORAGE": "filesystem",
        "CLARUS_P5_MOTO_ENDPOINT": f"http://127.0.0.1:{moto}",
        "DB_HOST": "127.0.0.1",
        "DB_PORT": str(args.pg_port),
        "DB_NAME": "clarus_local",
        "DB_USER": "clarus_app",
        "DB_PASSWORD": "p5-local-synthetic-app",
        "OPENAI_API_KEY": "clarus-local-fake-only",
        "MEDIA_ROOT": str(root / "web" / "media"),
        "TMPDIR": str(root / "web"),
        "CELERY_BROKER_URL": f"redis://:p5-local-synthetic-broker@127.0.0.1:{args.valkey_port}/0",
        "CACHE_URL": f"redis://:p5-local-synthetic-broker@127.0.0.1:{args.valkey_port}/1",
        "AWS_CONFIG_FILE": str(root / "absent-config"),
        "AWS_SHARED_CREDENTIALS_FILE": str(root / "absent-credentials"),
        "AWS_EC2_METADATA_DISABLED": "true",
        "AWS_DEFAULT_REGION": "us-east-1",
        "S3_IGNORE_SUBDOMAIN_BUCKETNAME": "true",
        "NO_PROXY": "127.0.0.1",
    }
    emulator = launch(
        stack,
        [args.moto_server, "-H", "127.0.0.1", "-p", str(moto)],
        dict(env, TMPDIR=str(root / "moto")),
        root / "moto.log",
    )
    wait_until(lambda: request(moto, "GET", "/")[0] in (200, 403))
    os.environ.clear()
    os.environ.update(env)
    for path in reversed(env["PYTHONPATH"].split(os.pathsep)):
        sys.path.insert(0, path)

    import django

    django.setup()
    from apps.accounts.models import User
    from apps.assistants.models import Assistant
    from apps.documents.models import Document, DocumentFile, StorageCleanup
    from apps.documents.source_storage import selected_s3
    from apps.institutions.models import Institution
    from config.celery import app
    from django.core.management import call_command
    from django.db import connection
    from django.utils import timezone
    from docx import Document as Docx
    from redis import Redis
    from rest_framework.authtoken.models import Token
    from tests.test_document_processing import pdf_bytes

    with connection.cursor() as cursor:
        cursor.execute("SELECT current_user, current_database()")
        assert cursor.fetchone() == ("clarus_app", "clarus_local")
    broker = stack.enter_context(
        Redis.from_url(env["CELERY_BROKER_URL"], socket_timeout=5)
    )
    assert broker.dbsize() == 0, "A fresh, exclusive synthetic broker is required."
    storage = selected_s3()
    storage._client.create_bucket(Bucket=storage.bucket)

    def worker(number):
        directory = root / "worker" / str(number)
        directory.mkdir(mode=0o700)
        (directory / "preexisting").write_text("synthetic fixture")
        worker_env = dict(
            env, MEDIA_ROOT=str(directory / "media"), TMPDIR=str(directory)
        )
        node = f"p5-worker-{number}@localhost"
        command = [
            sys.executable,
            "-m",
            "celery",
            "-A",
            "config",
            "worker",
            "-l",
            "INFO",
            "--pool=prefork",
            "--concurrency=1",
            "--without-gossip",
            "--without-mingle",
            "--hostname",
            node,
        ]
        log = root / f"worker-{number}.log"
        result = launch(stack, command, worker_env, log)
        wait_until(
            lambda: (
                result.poll() is None
                and app.control.ping(destination=[node], timeout=0.5)
            )
        )
        return result

    launch(
        stack,
        [
            sys.executable,
            "-m",
            "gunicorn",
            "--bind",
            f"127.0.0.1:{web_port}",
            "config.wsgi:application",
        ],
        env,
        root / "web.log",
    )
    wait_until(lambda: request(web_port, "GET", "/health/")[0] == 200)
    first = worker(1)

    def tenant(slug):
        inst = Institution.objects.create(name=slug, slug=slug)
        assistant = Assistant.objects.create(institution=inst, name="Assistant")
        user = User.objects.create_user(
            slug + "@example.invalid", institution=inst, role="admin"
        )
        return inst, assistant, Token.objects.create(user=user).key

    def create(assistant, token):
        status, result = request(
            web_port,
            "POST",
            "/api/documents/",
            token=token,
            body={"name": "Synthetic source", "assistant": assistant.pk},
        )
        assert status == 201
        return json.loads(result)["id"]

    def send(document_id, token, body, mime, extension):
        expected = (
            (
                f'--proof\r\nContent-Disposition: form-data; name="file"; filename="synthetic.{extension}"'
                f"\r\nContent-Type: {mime}\r\n\r\n"
            ).encode()
            + body
            + b"\r\n--proof--\r\n"
        )
        return request(
            web_port,
            "POST",
            f"/api/documents/{document_id}/file/",
            token=token,
            body=expected,
            content_type="multipart/form-data; boundary=proof",
        )

    def indexed(document_id):
        doc = Document.objects.get(pk=document_id)
        if (
            doc.status == Document.Status.FAILED
            or doc.index_status == Document.IndexStatus.FAILED
        ):
            raise RuntimeError(
                f"Document pipeline failed with {doc.processing_error or doc.index_status}."
            )
        return doc if doc.index_status == Document.IndexStatus.DONE else None

    run_id = uuid4().hex[:8]
    participants = [tenant(f"p5-proof-{run_id}-{slug}") for slug in ("a", "b")]
    documents = []
    for inst, assistant, token in participants:
        marker = f"Synthetic storage proof for {inst.slug}."
        docx = Docx()
        docx.add_paragraph(marker)
        buf = BytesIO()
        docx.save(buf)
        formats = (
            ("txt", "text/plain", marker.encode()),
            ("pdf", "application/pdf", pdf_bytes(marker)),
            (
                "docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                buf.getvalue(),
            ),
        )
        ids = []
        for extension, mime, body in formats:
            doc_id = create(assistant, token)
            assert send(doc_id, token, body, mime, extension)[0] == 201
            doc = wait_until(lambda: indexed(doc_id))
            assert marker in doc.processed_text
            assert doc.chunks.filter(
                institution_id=inst.pk, text__contains=marker
            ).exists()
            assert request(
                web_port, "GET", f"/api/documents/{doc_id}/file/", token=token
            ) == (200, body)
            ids.append(doc_id)
        state, data = request(
            web_port,
            "POST",
            "/api/conversations/",
            token=token,
            body={"assistant": assistant.pk},
        )
        assert state == 201
        state, data = request(
            web_port,
            "POST",
            f"/api/conversations/{json.loads(data)['id']}/messages/",
            token=token,
            body={"content": marker},
        )
        assert state == 201
        rag = json.loads(data)
        assert rag["assistant_message"]["content"] == "Resposta sintética local."
        assert rag["assistant_message"]["sources"]
        assert {
            item["document_id"] for item in rag["assistant_message"]["sources"]
        } <= set(ids)
        documents.append(ids)
    print(
        "MotoServer, HTTP, Celery prefork, TXT/PDF/DOCX and scoped RAG passed for two institutions."
    )

    inst, assistant, token = participants[0]
    foreign = documents[1][0]
    foreign_path = f"/api/documents/{foreign}/file/"
    assert request(web_port, "GET", foreign_path, token=token)[0] == 404
    assert request(web_port, "DELETE", foreign_path, token=token)[0] == 404
    assert send(foreign, token, b"synthetic", "text/plain", "txt")[0] == 404

    stop(first, kill=True)
    assert first.returncode == -signal.SIGKILL
    recovered = create(assistant, token)
    assert (
        send(recovered, token, b"Recovered synthetic source.", "text/plain", "txt")[0]
        == 201
    )
    # Simulate loss before a consumer claim, then prove recovery from the database.
    delivery = broker.rpop("celery")
    assert delivery is not None and broker.llen("celery") == 0
    assert Document.objects.get(pk=recovered).processing_attempt == 0
    time.sleep(1.25)
    call_command(
        "reconcile_jobs", pending_seconds=1, index_seconds=1, institution_id=inst.pk
    )
    assert broker.llen("celery") == 1
    second = worker(2)
    doc = wait_until(lambda: indexed(recovered))
    assert (doc.processing_attempt, doc.processing_generation, doc.recovery_count) == (
        1,
        0,
        1,
    )
    assert (
        request(web_port, "POST", f"/api/documents/{recovered}/process/", token=token)[
            0
        ]
        == 202
    )
    doc = wait_until(lambda: indexed(recovered))
    assert (doc.processing_attempt, doc.processing_generation) == (2, 1)
    print(
        "SIGKILL, lost publication, P4 reconciliation and administrative reprocessing passed."
    )

    crash_doc = create(assistant, token)
    crash_script = """
import os
from unittest.mock import patch
import django
django.setup()
from apps.documents.models import DocumentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient
token = input()
api = APIClient(HTTP_HOST="localhost", HTTP_AUTHORIZATION="Token " + token)
with patch.object(DocumentFile, "save", side_effect=lambda **kw: os._exit(91)):
    api.post("/api/documents/" + os.environ["CLARUS_P5_CRASH_DOC"] + "/file/",
             {"file": SimpleUploadedFile("crash.txt", b"Lost synthetic source.", "text/plain")},
             format="multipart")
"""
    crash = subprocess.run(
        [sys.executable, "-c", crash_script],
        input=token + "\n",
        text=True,
        env=dict(env, CLARUS_P5_CRASH_DOC=str(crash_doc)),
        cwd=ROOT,
        capture_output=True,
        timeout=20,
    )
    assert crash.returncode == 91, crash.returncode
    assert not DocumentFile.objects.filter(document_id=crash_doc).exists()
    orphan = StorageCleanup.objects.get(document_id=crash_doc)
    assert (
        storage._client.head_object(Bucket=storage.bucket, Key=orphan.key)[
            "ContentLength"
        ]
        > 0
    )
    StorageCleanup.objects.filter(pk=orphan.pk).update(
        due_at=timezone.now() - timedelta(seconds=1)
    )
    assert (
        request(web_port, "DELETE", f"/api/documents/{recovered}/", token=token)[0]
        == 204
    )
    call_command("cleanup_document_objects")
    assert StorageCleanup.objects.filter(pk=orphan.pk, absence_seen=True).exists()
    StorageCleanup.objects.filter(pk=orphan.pk).update(
        due_at=timezone.now() - timedelta(seconds=1)
    )
    call_command("cleanup_document_objects")
    assert not StorageCleanup.objects.exists()
    stop(second)
    for number in ("1", "2"):
        directory = root / "worker" / number
        # Celery may leave multiprocessing IPC directories after SIGKILL.
        assert {entry.name for entry in directory.iterdir() if entry.is_file()} == {
            "preexisting"
        }
        assert (directory / "preexisting").read_text() == "synthetic fixture"
        assert not (directory / "media").exists()
    print(
        "Crash after PUT, durable orphan cleanup, committed deletion and temporary-file cleanup passed."
    )
    stop(emulator)
    assert (
        request(
            web_port, "GET", f"/api/documents/{documents[0][0]}/file/", token=token
        )[0]
        == 503
    )
    print("An unreachable MotoServer returned a sanitized storage failure.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-port", type=int, required=True)
    parser.add_argument("--valkey-port", type=int, required=True)
    parser.add_argument("--moto-server", required=True)
    args = parser.parse_args()
    if not all(1024 < port < 65536 for port in (args.pg_port, args.valkey_port)):
        parser.error("Use dedicated high loopback ports.")
    with tempfile.TemporaryDirectory(prefix="clarus-bk024-p5-proof-") as name:
        root = Path(name)
        with ExitStack() as stack:
            try:
                run(args, stack, root)
            except Exception:
                for name in ("web.log", "worker-1.log", "worker-2.log"):
                    log = root / name
                    if log.exists():
                        print(log.read_text()[-8000:], file=sys.stderr)
                raise


if __name__ == "__main__":
    main()
