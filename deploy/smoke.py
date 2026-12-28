"""Run inside the Compose API container with `python - < deploy/smoke.py`."""

import http.client
import json
import os
import time
from uuid import uuid4

import django

django.setup()

from apps.accounts.models import User  # noqa: E402
from apps.assistants.models import Assistant  # noqa: E402
from apps.documents.models import Document  # noqa: E402
from apps.institutions.models import Institution  # noqa: E402
from config.celery import app  # noqa: E402
from django.conf import settings  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.db import connection  # noqa: E402
from rest_framework.authtoken.models import Token  # noqa: E402


def request(
    method,
    path,
    *,
    host="clarus.local",
    token=None,
    scheme="Token",
    body=None,
    content_type=None,
):
    headers = {"Host": host}
    if token:
        headers["Authorization"] = f"{scheme} {token}"
    if content_type:
        headers["Content-Type"] = content_type
    connection = http.client.HTTPConnection("127.0.0.1", 8000, timeout=5)
    try:
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def smoke_integration(assistant_id, admin_token):
    options = {"token": admin_token, "content_type": "application/json"}
    status, body = request(
        "POST",
        "/api/integrations/",
        body=json.dumps({"assistant": assistant_id, "name": "BK-024 integration"}),
        **options,
    )
    assert status == 201, f"Integration creation returned {status}"
    path = f"/api/integrations/{json.loads(body)['id']}/"
    status, _ = request("PATCH", path, body='{"is_active": true}', **options)
    assert status == 200, f"Integration activation returned {status}"
    status, body = request("POST", path + "credentials/", body="{}", **options)
    assert status == 201, f"Integration credential creation returned {status}"
    credential = json.loads(body)
    status, body = request(
        "POST",
        "/api/v2/integration/sessions/",
        token=credential["credential"],
        scheme="Integration",
        body='{"external_user_id": "bk024-probe"}',
        content_type="application/json",
    )
    assert status == 201, f"Integration session exchange returned {status}"
    session_token = json.loads(body)["token"]
    status, _ = request(
        "POST",
        path + f"credentials/{credential['key_id']}/revoke/",
        body='{"revoke_sessions": true}',
        **options,
    )
    assert status == 200, f"Integration revocation returned {status}"
    status, _ = request(
        "GET",
        "/api/v2/integration/conversations/",
        token=session_token,
        scheme="IntegrationSession",
    )
    assert status == 401, f"Revoked integration session returned {status}"


def main():
    assert settings.SETTINGS_MODULE == "local_settings"
    assert settings.DATABASES["default"]["HOST"] == "postgres"
    assert not app.conf.task_always_eager
    assert "POSTGRES_PASSWORD" not in os.environ
    assert "CLARUS_OWNER_PASSWORD" not in os.environ
    with connection.cursor() as cursor:
        cursor.execute("SELECT session_user, current_user")
        assert cursor.fetchone() == ("clarus_app", "clarus_app")
    call_command("readiness")
    assert request("GET", "/health/", host="probe.invalid")[0] == 200
    assert request("HEAD", "/health/", host="10.23.45.67:8000") == (200, b"")
    assert request("POST", "/health/")[0] == 405
    assert request("GET", "/api/me/", host="probe.invalid")[0] == 400

    slug = f"bk024-smoke-{uuid4().hex}"
    institution = Institution.objects.create(name="BK-024 Smoke", slug=slug)
    user = User.objects.create_user(
        f"{slug}@example.invalid", institution=institution, role="admin"
    )
    token = Token.objects.create(user=user).key
    assistant = Assistant.objects.create(
        institution=institution, name="Smoke assistant"
    )
    status, body = request(
        "POST",
        "/api/documents/",
        token=token,
        body=json.dumps({"name": "Smoke upload", "assistant": assistant.pk}),
        content_type="application/json",
    )
    assert status == 201, f"Document creation returned {status}"
    document_id = json.loads(body)["id"]
    path = f"/api/documents/{document_id}/"
    marker = "Clarus BK-024 synthetic processing marker."
    multipart = (
        '--smoke\r\nContent-Disposition: form-data; name="file"; filename="smoke.txt"\r\n'
        f"Content-Type: text/plain\r\n\r\n{marker}\r\n--smoke--\r\n"
    ).encode()
    status, _ = request(
        "POST",
        path + "file/",
        token=token,
        body=multipart,
        content_type="multipart/form-data; boundary=smoke",
    )
    assert status == 201, f"Upload returned {status}"

    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        status, body = request("GET", path, token=token)
        assert status == 200, f"Document polling returned {status}"
        state = json.loads(body)["status"]
        if state == Document.Status.READY:
            # Extraction and indexing run as separate Celery tasks.
            chunks = list(
                Document.objects.get(pk=document_id).chunks.order_by("position")
            )
            if chunks:
                break
        assert state != Document.Status.FAILED, "Worker reported FAILED"
        time.sleep(0.25)
    else:
        raise AssertionError(
            "Document did not reach READY with chunks within 30 seconds"
        )

    assert marker in chunks[0].text
    assert all(len(chunk.embedding) == 1536 for chunk in chunks)
    print(
        f"Document READY with {len(chunks)} persisted chunk(s); worker used the broker."
    )

    status, body = request(
        "POST",
        "/api/conversations/",
        token=token,
        body=json.dumps({"assistant": assistant.pk}),
        content_type="application/json",
    )
    assert status == 201, f"Conversation creation returned {status}"
    messages = f"/api/conversations/{json.loads(body)['id']}/messages/"
    status, body = request(
        "POST",
        messages,
        token=token,
        body=json.dumps({"content": marker}),
        content_type="application/json",
    )
    assert status == 201, f"Retrieval turn returned {status}"
    turn = json.loads(body)
    assert turn["status"] == "answered"
    assert turn["assistant_message"]["sources"] == [
        {"document_id": document_id, "document_name": "Smoke upload"}
    ]
    feedback = messages + f"{turn['assistant_message']['id']}/feedback/"
    for rating, expected in [("positive", 201), ("negative", 200)]:
        status, _ = request(
            "PUT",
            feedback,
            token=token,
            body=json.dumps({"rating": rating}),
            content_type="application/json",
        )
        assert status == expected, f"Feedback returned {status}"
    for endpoint in ("summary", "analytics", "analytics/cohorts"):
        status, _ = request("GET", f"/api/institution/{endpoint}/", token=token)
        assert status == 200, f"Institution {endpoint} returned {status}"
    smoke_integration(assistant.pk, token)
    print(
        "Retrieval, Feedback, institutional analytics and integration revocation verified as clarus_app."
    )


if __name__ == "__main__":
    main()
