"""P1 T01: real API/storage/domain/PG; C2 except explicitly labelled S-02."""

from io import BytesIO

import pytest
import redis
from django.core.files.uploadedfile import SimpleUploadedFile
from docx import Document as Docx

from .systemic_fixtures import ask, chat, indexed, poll, upload  # noqa: F401
from .systemic_fixtures import systemic as systemic_fixture
from .systemic_fixtures import tenants as tenants_fixture
from .test_document_processing import pdf_bytes

systemic = systemic_fixture
tenants = tenants_fixture

pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]
QUERY = "prazo matricula"


def test_S01_pipeline_and_preindex(systemic):
    w = systemic
    marker = "EVID-A-" + w.run
    text = "prazo matricula " * 120 + marker
    doc = upload(w, w.a, text, raw=(text.replace(" ", "\t", 1) + "\r\n").encode())
    assert not doc.chunks.exists() and w.worker.process is None
    client = redis.Redis.from_url(w.app.conf.broker_url)
    try:
        assert client.llen(w.worker.queue) == 1, "upload did not publish to Redis"
    finally:
        client.close()
    channel = chat(w.a)
    ask(w, channel, QUERY, [])
    assert not doc.chunks.exists()
    w.worker.start()
    indexed(w, doc, text)
    message = ask(w, channel, QUERY, [doc])
    assert marker in message.content
    assert message.conversation.institution_id == w.a.institution.pk
    assert message.conversation.user.institution_id == w.a.institution.pk


def test_S02_eager_pipeline(systemic):
    """Diagnostic variant: does not prove Redis delivery or a subprocess."""
    w = systemic
    w.app.conf.update(CELERY_TASK_ALWAYS_EAGER=True)
    text = "prazo matricula " * 12 + "EVID-A-" + w.run
    doc = upload(w, w.a, text)
    indexed(w, doc, text)
    message = ask(w, chat(w.a), QUERY, [doc])
    assert "EVID-A-" in message.content and w.worker.process is None


@pytest.mark.parametrize("extension", ["pdf", "docx"])
def test_S06_formats(systemic, extension):
    w = systemic
    text = "prazo matricula " * 5 + "EVID-A-" + w.run
    if extension == "pdf":
        raw = pdf_bytes(text)
    else:
        document = Docx()
        document.add_paragraph(text)
        stream = BytesIO()
        document.save(stream)
        raw = stream.getvalue()
    doc = upload(w, w.a, text, extension=extension, raw=raw)
    w.worker.start()
    indexed(w, doc, text)
    assert "EVID-A-" in ask(w, chat(w.a), QUERY, [doc]).content


def test_S05_corrupt_file(systemic):
    w = systemic
    invalid = upload(w, w.a, "", extension="pdf", raw=b"%PDF-1.7\ntruncated")
    text = "prazo matricula " * 10 + "EVID-B-" + w.run
    good = upload(w, w.b, text)
    w.worker.start()
    indexed(w, good, text)

    def failed():
        invalid.refresh_from_db()
        return invalid.status == "failed"

    poll(failed, stage="corrupted PDF terminal", worker=w.worker)
    assert invalid.processing_error == "corrupted_file"
    assert not invalid.chunks.exists()
    embeddings = [
        r
        for r in w.worker.rows()
        if r["pid"] == w.worker.process.pid and r["kind"] == "embedding"
    ]
    assert len(embeddings) == 1 and embeddings[0]["input"] == [text]
    ask(w, chat(w.a), QUERY, [])
    assert "EVID-B-" in ask(w, chat(w.b), QUERY, [good]).content


def test_S07_reprocess_replace_preserves_history(systemic):
    w = systemic
    old_text = "prazo matricula " * 10 + "EVID-OLD-" + w.run
    doc = upload(w, w.a, old_text)
    w.worker.start()
    indexed(w, doc, old_text)
    channel = chat(w.a)
    historical = ask(w, channel, QUERY, [doc])
    old_sources = historical.sources
    first_ids = set(doc.chunks.values_list("pk", flat=True))
    generation = doc.processing_generation
    assert w.a.api.post(f"/api/documents/{doc.pk}/process/").status_code == 202
    poll(
        lambda: (
            doc.chunks.exists()
            and not first_ids.intersection(doc.chunks.values_list("pk", flat=True))
        ),
        stage="reprocess new index",
        worker=w.worker,
    )
    indexed(w, doc, old_text)
    assert doc.processing_generation == generation + 1
    w.worker.stop()
    assert w.a.api.post(f"/api/documents/{doc.pk}/process/").status_code == 202
    assert w.a.api.delete(f"/api/documents/{doc.pk}/file/").status_code == 204
    new_text = "prazo matricula " * 14 + "EVID-NEW-" + w.run
    response = w.a.api.post(
        f"/api/documents/{doc.pk}/file/",
        {
            "file": SimpleUploadedFile(
                "new.txt", new_text.encode(), content_type="text/plain"
            )
        },
        format="multipart",
    )
    assert response.status_code == 201
    w.worker.start()
    indexed(w, doc, new_text)
    new = ask(w, channel, QUERY, [doc], forbidden=["EVID-OLD-"])
    assert "EVID-NEW-" in new.content
    assert not first_ids.intersection(doc.chunks.values_list("pk", flat=True))
    historical.refresh_from_db()
    assert historical.sources == old_sources
