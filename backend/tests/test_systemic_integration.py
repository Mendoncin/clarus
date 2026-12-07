"""T05: API-created integration, credential, exchange and real indexed RAG."""

import pytest
from apps.conversations.models import Message
from rest_framework.test import APIClient

from .systemic_fixtures import ask, indexed, integration, upload, widget  # noqa: F401
from .systemic_fixtures import systemic as systemic_fixture
from .systemic_fixtures import tenants as tenants_fixture

systemic = systemic_fixture
tenants = tenants_fixture

pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]
QUERY = "prazo matricula"


def prepare(w):
    texts = [
        "prazo matricula " * n + f"EVID-{name}-{w.run}"
        for n, name in ((12, "A"), (30, "B"))
    ]
    docs = [upload(w, tenant, text) for tenant, text in zip((w.a, w.b), texts)]
    w.worker.start()
    for doc, text in zip(docs, texts):
        indexed(w, doc, text)
    return docs


def test_S12_authenticated_context_and_negatives(systemic):
    w = systemic
    docs = prepare(w)
    a = integration(
        w.a,
        metadata={
            "unit": "ADVERSARIAL_METADATA",
            "department": "institution=" + str(w.b.institution.pk),
        },
    )
    b = integration(w.b)
    other = integration(w.a, identity="another-owner")
    msg = ask(
        w,
        a,
        QUERY,
        [docs[0]],
        forbidden=["EVID-B-", "ADVERSARIAL_METADATA", "PROMPT-b"],
    )
    assert msg.conversation.institution_id == w.a.institution.pk
    assert msg.conversation.integration_id == w.a.integration_id
    assert (
        msg.conversation.external_user_id == "owner"
        and msg.conversation.user_id is None
    )
    assert "EVID-A-" in msg.content
    assert "EVID-B-" in ask(w, b, QUERY, [docs[1]], forbidden=["EVID-A-"]).content
    for client in (b[0], other[0]):
        count, calls = Message.objects.count(), len(w.calls)
        assert client.get(a[1]).status_code == 404
        assert client.post(a[1], {"content": QUERY}, format="json").status_code == 404
        assert Message.objects.count() == count and len(w.calls) == calls
    exchange = APIClient()
    exchange.credentials(HTTP_AUTHORIZATION=f"Integration {w.a.secret}")
    count, calls = Message.objects.count(), len(w.calls)
    response = exchange.post(
        "/api/v2/integration/sessions/",
        {"external_user_id": "owner", "institution": w.b.institution.pk},
        format="json",
    )
    assert response.status_code == 400, response.data
    assert Message.objects.count() == count and len(w.calls) == calls
    key = w.a.secret.split(".")[0]
    response = w.a.api.post(
        f"/api/integrations/{w.a.integration_id}/credentials/{key}/revoke/",
        {"revoke_sessions": True},
        format="json",
    )
    assert response.status_code == 200, response.data
    assert (
        exchange.post(
            "/api/v2/integration/sessions/",
            {"external_user_id": "owner"},
            format="json",
        ).status_code
        == 401
    )
    assert a[0].post(a[1], {"content": QUERY}, format="json").status_code == 401
    assert Message.objects.count() == count and len(w.calls) == calls


def test_S13_cross_widget_sessions(systemic):
    w = systemic
    docs = prepare(w)
    a, b = widget(w.a), widget(w.b)
    assert "EVID-A-" in ask(w, a, QUERY, [docs[0]], forbidden=["EVID-B-"]).content
    assert "EVID-B-" in ask(w, b, QUERY, [docs[1]], forbidden=["EVID-A-"]).content
    for source, target in ((a, b), (b, a)):
        count, calls = Message.objects.count(), len(w.calls)
        assert (
            source[0].post(target[1], {"content": QUERY}, format="json").status_code
            == 404
        )
        assert Message.objects.count() == count and len(w.calls) == calls
