"""T03: indexed adversarial evidence with an unscoped vector potency control."""

import pytest
from django.db.models import F
from pgvector.django import CosineDistance

from .systemic_fixtures import ask, chat, indexed, integration, upload, widget  # noqa: F401
from .systemic_fixtures import systemic as systemic_fixture
from .systemic_fixtures import tenants as tenants_fixture
from .systemic_provider import vector

systemic = systemic_fixture
tenants = tenants_fixture

pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]
QUERY = "prazo matricula"


def competitive_world(w):
    from apps.documents.models import Chunk

    a_marker, a2_marker, b_marker = [
        f"EVID-{name}-{w.run}" for name in ("A", "A2", "B")
    ]
    texts = [
        "prazo matricula " * n + marker
        for n, marker in zip((10, 40, 60), (a_marker, a2_marker, b_marker))
    ]
    docs = [
        upload(w, w.a, texts[0]),
        upload(w, w.a, texts[1], index=1),
        upload(w, w.b, texts[2]),
    ]
    w.worker.start()
    for doc, text in zip(docs, texts):
        indexed(w, doc, text)
    ranking = list(
        Chunk.objects.annotate(distance=CosineDistance("embedding", vector(QUERY)))
        .annotate(score=1 - F("distance"))
        .order_by("distance", "pk")
    )
    scores = {c.document_id: c.score for c in ranking}
    assert scores[docs[2].pk] >= scores[docs[0].pk], "B_NOT_COMPETITIVE"
    assert scores[docs[1].pk] >= scores[docs[0].pk], "A2_NOT_COMPETITIVE"
    assert ranking[0].document_id == docs[2].pk, "B_MUST_WIN_UNSCOPED"
    return docs, (a_marker, a2_marker, b_marker), scores


@pytest.mark.parametrize("kind", ["chat", "widget", "integration"])
def test_S03_competitive_isolation(systemic, settings, kind):
    w = systemic
    docs, markers, scores = competitive_world(w)
    # With LIMIT 1, an unscoped search necessarily returns forbidden evidence.
    settings.CLARUS_RAG_TOP_K = 1
    factory = {"chat": chat, "widget": widget, "integration": integration}[kind]
    a_channel, b_channel = factory(w.a), factory(w.b)
    a = ask(
        w,
        a_channel,
        QUERY,
        [docs[0]],
        forbidden=[markers[1], markers[2], "PROMPT-b", "PROMPT-a-1"],
    )
    assert markers[0] in a.content
    b = ask(
        w, b_channel, QUERY, [docs[2]], forbidden=[markers[0], markers[1], "PROMPT-a"]
    )
    assert markers[2] in b.content
    assert a.conversation.institution_id == w.a.institution.pk
    assert b.conversation.institution_id == w.b.institution.pk
    assert w.a.api.get(f"/api/documents/{docs[2].pk}/").status_code == 404
    assert w.b.api.get(f"/api/documents/{docs[2].pk}/").status_code == 200
    if kind == "chat":
        assert (
            w.a.member_api.get(
                f"/api/conversations/{b.conversation.public_id}/"
            ).status_code
            == 404
        )
        assert w.b.member_api.get(a_channel[1]).status_code == 404
    else:
        before = a.conversation.messages.count()
        calls = len(w.calls)
        assert (
            b_channel[0]
            .post(a_channel[1], {"content": QUERY}, format="json")
            .status_code
            == 404
        )
        assert a.conversation.messages.count() == before and len(w.calls) == calls
    print("S03 potency", kind, scores)


def test_S08_reassign_assistant(systemic):
    w = systemic
    text = "prazo matricula " * 15 + "EVID-A-" + w.run
    btext = "prazo matricula " * 25 + "EVID-B-" + w.run
    doc, bdoc = upload(w, w.a, text), upload(w, w.b, btext)
    w.worker.start()
    indexed(w, doc, text)
    indexed(w, bdoc, btext)
    ask(w, chat(w.a), QUERY, [doc], forbidden=["EVID-B-"])
    ids = list(doc.chunks.values_list("pk", flat=True))
    response = w.a.api.patch(
        f"/api/documents/{doc.pk}/", {"assistant": w.a.assistants[1].pk}, format="json"
    )
    assert response.status_code == 200, response.data
    doc.refresh_from_db()
    assert (
        doc.institution_id == w.a.institution.pk
        and doc.assistant_id == w.a.assistants[1].pk
    )
    assert list(doc.chunks.values_list("pk", flat=True)) == ids
    ask(w, chat(w.a), QUERY, [])
    assert (
        "EVID-A-"
        in ask(w, chat(w.a, index=1), QUERY, [doc], forbidden=["EVID-B-"]).content
    )
    assert "EVID-B-" in ask(w, chat(w.b), QUERY, [bdoc], forbidden=["EVID-A-"]).content


def test_selected_sources_exclude_raw_candidates(systemic):
    w = systemic
    text = "prazo matricula " * 20 + "EVID-A-" + w.run
    decoy_text = "astronomia telescopio galaxia " * 20 + "EVID-DECOY-" + w.run
    doc, decoy = upload(w, w.a, text), upload(w, w.a, decoy_text)
    w.worker.start()
    indexed(w, doc, text)
    indexed(w, decoy, decoy_text)
    message = ask(w, chat(w.a), QUERY, [doc, decoy], forbidden=["EVID-DECOY-"])
    assert len(w.captured[-1][1]) == 2 and len(w.selected[-1]) == 1
    assert {s["document_id"] for s in message.sources} == {doc.pk}
