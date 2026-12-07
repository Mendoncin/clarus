"""Potentially blocking HTTP upload in an independently supervised process."""

import os
import sys
import time
from pathlib import Path

from .systemic_provider import allow_test_port, install
from .systemic_support import manifest, preflight, publish_ready

m = manifest()
port, user_id, document_id, result_path = sys.argv[1:]
allow_test_port(int(port))
install(m)
preflight()

import django  # noqa: E402

django.setup()

from config.celery import app  # noqa: E402
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from rest_framework.authtoken.models import Token  # noqa: E402
from rest_framework.test import APIClient  # noqa: E402

app.conf.update(CELERY_BROKER_WRITE_URL=f"redis://127.0.0.1:{port}/0")
app.set_current()
app.set_default()
app.autodiscover_tasks(force=True)
from django.conf import settings  # noqa: E402

settings.ALLOWED_HOSTS = ["testserver"]
api = APIClient()
api.credentials(
    HTTP_AUTHORIZATION="Token " + Token.objects.get(user_id=int(user_id)).key
)
publish_ready(Path(result_path + ".started"), {"pid": os.getpid()})
started = time.monotonic()
response = api.post(
    f"/api/documents/{document_id}/file/",
    {
        "file": SimpleUploadedFile(
            "synthetic.txt", b"prazo matricula EVID-S21", content_type="text/plain"
        )
    },
    format="multipart",
)
publish_ready(
    Path(result_path),
    {
        "http": response.status_code,
        "seconds": time.monotonic() - started,
        "app": "config.celery:app",
        "transport_options": dict(app.conf.broker_transport_options),
    },
)
