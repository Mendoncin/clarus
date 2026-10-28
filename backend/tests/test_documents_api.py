from html.parser import HTMLParser
from types import SimpleNamespace

import pytest
from apps.accounts.models import User
from apps.assistants.models import Assistant
from apps.documents.models import Document
from apps.institutions.models import Institution
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db
URL = "/api/documents/"


def authenticated_client(user):
    api = APIClient()
    token = Token.objects.create(user=user)
    api.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
    return api


@pytest.fixture
def tenants():
    result = []
    for slug in ["a", "b"]:
        institution = Institution.objects.create(name=slug, slug=slug)
        admin = User.objects.create_user(
            f"admin-{slug}@example.com", institution=institution, role="admin"
        )
        member = User.objects.create_user(
            f"member-{slug}@example.com", institution=institution, role="member"
        )
        assistants = [
            Assistant.objects.create(
                institution=institution,
                name=f"Assistant-{slug}-{index}",
                is_active=index == 0,
            )
            for index in range(2)
        ]
        documents = [
            Document.objects.create(
                institution=institution, assistant=assistant, name="Shared name"
            )
            for assistant in assistants
        ]
        result.append(
            SimpleNamespace(
                institution=institution,
                admin=admin,
                assistants=assistants,
                documents=documents,
                api=authenticated_client(admin),
                member_api=authenticated_client(member),
            )
        )
    return result


def detail(document):
    return f"{URL}{document.pk}/"


def snapshot():
    return list(Document.objects.order_by("id").values())


@pytest.mark.parametrize("role", ["admin", "member"])
def test_scoped_reads_for_both_tenants(tenants, role):
    for tenant in tenants:
        api = tenant.api if role == "admin" else tenant.member_api
        response = api.get(URL)
        assert response.status_code == 200
        assert [row["id"] for row in response.json()["results"]] == [
            doc.pk for doc in tenant.documents
        ]
        for doc in tenant.documents:
            response = api.get(detail(doc))
            assert response.status_code == 200
            assert response.json() == {
                "id": doc.pk,
                "name": doc.name,
                "description": "",
                "assistant": doc.assistant_id,
                "status": "pending",
                "processing_error": "",
                "processed_at": None,
                "file": None,
                "created_at": doc.created_at.isoformat().replace("+00:00", "Z"),
                "updated_at": doc.updated_at.isoformat().replace("+00:00", "Z"),
            }


def test_creation_ignores_ownership_and_status_input(tenants):
    a, b = tenants
    foreign_before = list(Document.objects.filter(institution=b.institution).values())
    response = a.api.post(
        URL,
        {
            "name": "Guide",
            "description": "Description",
            "assistant": a.assistants[1].pk,
            "institution": b.institution.pk,
            "status": "ready",
            "id": 999999,
            "created_at": "2000-01-01T00:00:00Z",
            "updated_at": "2000-01-01T00:00:00Z",
        },
        format="json",
    )
    assert response.status_code == 201
    doc = Document.objects.get(pk=response.json()["id"])
    assert doc.institution == a.institution and doc.assistant == a.assistants[1]
    assert doc.name == "Guide" and doc.description == "Description"
    assert doc.status == "pending" and doc.pk != 999999
    assert doc.created_at.year != 2000 and doc.updated_at.year != 2000
    assert "institution" not in response.json()
    assert (
        list(Document.objects.filter(institution=b.institution).values())
        == foreign_before
    )


def test_patch_moves_within_tenant_without_changing_ownership_or_status(tenants):
    a, b = tenants
    doc = a.documents[0]
    Document.objects.filter(pk=doc.pk).update(status="processing")
    created = doc.created_at
    response = a.api.patch(
        detail(doc),
        {
            "name": "Renamed",
            "description": "Changed",
            "assistant": a.assistants[1].pk,
            "institution": b.institution.pk,
            "status": "ready",
        },
        format="json",
    )
    assert response.status_code == 200
    doc.refresh_from_db()
    assert doc.name == "Renamed" and doc.description == "Changed"
    assert doc.assistant == a.assistants[1] and doc.institution == a.institution
    assert doc.status == "processing" and doc.created_at == created


@pytest.mark.parametrize("method", ["post", "patch"])
def test_foreign_assistant_and_nonexistent_pk_have_same_error_semantics(
    tenants, method
):
    a, b = tenants
    before = snapshot()
    url = URL if method == "post" else detail(a.documents[0])
    responses = []
    for pk in [b.assistants[0].pk, 999999]:
        response = getattr(a.api, method)(
            url,
            {"name": "Must not persist", "description": "Attack", "assistant": pk},
            format="json",
        )
        assert response.status_code == 400
        assert set(response.json()) == {"assistant"}
        assert response.data["assistant"][0].code == "does_not_exist"
        responses.append(response.json()["assistant"][0].replace(str(pk), "<pk>"))
        assert snapshot() == before
    assert responses[0] == responses[1]


@pytest.mark.parametrize("method", ["get", "patch", "delete"])
@pytest.mark.parametrize("target", ["foreign", "missing"])
def test_admin_foreign_and_missing_document_is_404(tenants, method, target):
    a, b = tenants
    before = snapshot()
    url = detail(b.documents[0]) if target == "foreign" else f"{URL}999999/"
    assert (
        getattr(a.api, method)(url, {"name": "Attack"}, format="json").status_code
        == 404
    )
    assert snapshot() == before


def test_member_foreign_read_is_404(tenants):
    a, b = tenants
    assert a.member_api.get(detail(b.documents[0])).status_code == 404


def test_hard_delete_only_removes_target(tenants):
    a, _ = tenants
    doc = a.documents[0]
    remaining = list(Document.objects.exclude(pk=doc.pk).order_by("id").values())
    response = a.api.delete(detail(doc))
    assert response.status_code == 204 and response.content == b""
    assert snapshot() == remaining


@pytest.mark.parametrize("method", ["patch", "delete"])
@pytest.mark.parametrize("target", ["own", "foreign", "missing"])
def test_member_write_denial_precedes_object_lookup(tenants, method, target):
    a, b = tenants
    url = {
        "own": detail(a.documents[0]),
        "foreign": detail(b.documents[0]),
        "missing": f"{URL}999999/",
    }[target]
    before = snapshot()
    assert (
        getattr(a.member_api, method)(
            url, {"name": "Attack"}, format="json"
        ).status_code
        == 403
    )
    assert snapshot() == before


def test_member_post_and_admin_put_denied(tenants):
    a, _ = tenants
    before = snapshot()
    payload = {"name": "Attack", "assistant": a.assistants[0].pk}
    assert a.member_api.post(URL, payload).status_code == 403
    assert a.api.put(detail(a.documents[0]), payload).status_code == 405
    assert snapshot() == before


@pytest.mark.parametrize("token", [None, "invalid"])
def test_authentication_required(token):
    api = APIClient()
    if token:
        api.credentials(HTTP_AUTHORIZATION=f"Token {token}")
    assert api.get(URL).status_code == 401


@pytest.mark.parametrize("superuser", [False, True])
def test_internal_user_without_institution_denied(superuser):
    user = User.objects.create_user(
        "operator@example.com", is_staff=True, is_superuser=superuser
    )
    assert authenticated_client(user).get(URL).status_code == 403


def test_inactive_institution_blocks_all_operations(tenants):
    a, b = tenants
    assert a.api.get(URL).status_code == 200
    Institution.objects.filter(pk=a.institution.pk).update(is_active=False)
    before = snapshot()
    for method, url in [
        ("get", URL),
        ("post", URL),
        ("get", detail(a.documents[0])),
        ("patch", detail(a.documents[0])),
        ("delete", detail(a.documents[0])),
        ("head", detail(a.documents[0])),
        ("options", detail(a.documents[0])),
        ("options", detail(b.documents[0])),
    ]:
        assert (
            getattr(a.api, method)(url, {"name": "Attack"}, format="json").status_code
            == 403
        )
    assert snapshot() == before


@pytest.mark.parametrize("role", ["admin", "member"])
def test_head_scoped_and_options_does_not_disclose_objects(tenants, role):
    a, b = tenants
    api = a.api if role == "admin" else a.member_api
    options = []
    for url, expected in [
        (detail(a.documents[0]), 200),
        (detail(b.documents[0]), 404),
        (f"{URL}999999/", 404),
    ]:
        response = api.head(url)
        assert response.status_code == expected and response.content == b""
        response = api.options(url)
        assert response.status_code == 200
        assert set(response.json()) == {"name", "description", "renders", "parses"}
        options.append(response.json())
    assert options[0] == options[1] == options[2]


class AssistantChoicesParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_assistant = False
        self.values = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "select":
            self.in_assistant = attrs.get("name") == "assistant"
        elif tag == "option" and self.in_assistant and attrs.get("value"):
            self.values.add(int(attrs["value"]))

    def handle_endtag(self, tag):
        if tag == "select":
            self.in_assistant = False


def test_browsable_api_assistant_choices_are_scoped(tenants):
    a, b = tenants
    response = a.api.get(URL, HTTP_ACCEPT="text/html")
    assert response.status_code == 200
    html = response.content.decode()
    parser = AssistantChoicesParser()
    parser.feed(html)
    assert parser.values == {assistant.pk for assistant in a.assistants}
    for assistant in b.assistants:
        assert assistant.name not in html


def test_protected_assistant_delete_conflict_and_release(tenants):
    a, _ = tenants
    assistant = a.assistants[0]
    before = snapshot()
    assistant_before = Assistant.objects.values().get(pk=assistant.pk)
    url = f"/api/assistants/{assistant.pk}/"
    response = a.api.delete(url)
    assert response.status_code == 409
    assert response.json() == {
        "detail": "Assistant cannot be deleted while protected references remain."
    }
    assert snapshot() == before
    assert Assistant.objects.values().get(pk=assistant.pk) == assistant_before
    assert a.api.delete(detail(a.documents[0])).status_code == 204
    assert a.api.delete(url).status_code == 204
    assert not Assistant.objects.filter(pk=assistant.pk).exists()


@pytest.mark.parametrize("protected", [False, True])
def test_foreign_assistant_delete_remains_404_regardless_of_documents(
    tenants, protected
):
    a, b = tenants
    assistant = b.assistants[0]
    if not protected:
        assistant.documents.all().delete()
    before = snapshot()
    assert a.api.delete(f"/api/assistants/{assistant.pk}/").status_code == 404
    assert Assistant.objects.filter(pk=assistant.pk).exists()
    assert snapshot() == before
