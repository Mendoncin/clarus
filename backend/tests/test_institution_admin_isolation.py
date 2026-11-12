"""Security improvements and existing resource consumers under the new panel."""

import pytest
from apps.conversations.models import Conversation, Message, WidgetSession
from apps.documents.models import Document
from apps.institutions.models import Institution
from apps.integrations.models import Integration
from django.utils import timezone
from rest_framework.test import APIClient

from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture

pytestmark = pytest.mark.django_db


def test_assistant_member_read_confidentiality_and_admin_patch_compatibility(
    institution_env,
):
    a, b = institution_env
    admin = a.api.get(f"/api/assistants/{a.assistant.pk}/").json()
    assert admin["system_prompt"] == "SECRET" and admin["widget_allowed_origins"]
    expected = {
        "id",
        "public_id",
        "name",
        "description",
        "is_active",
        "created_at",
        "updated_at",
    }
    for response in (
        a.member_api.get(f"/api/assistants/{a.assistant.pk}/").json(),
        a.member_api.get("/api/assistants/").json()["results"][0],
    ):
        assert set(response) == expected
    prompt = "  Preserve\n  whitespace  \n" * 1000
    response = a.api.patch(
        f"/api/assistants/{a.assistant.pk}/",
        {
            "system_prompt": prompt,
            "widget_enabled": False,
            "is_active": True,
            "institution": b.institution.pk,
        },
        format="json",
    )
    assert response.status_code == 200 and response.json()["system_prompt"] == prompt
    a.assistant.refresh_from_db()
    assert (
        a.assistant.institution_id == a.institution.pk
        and not a.assistant.widget_enabled
    )
    for query in (
        {"fields": "system_prompt,widget_allowed_origins"},
        {"role": "admin"},
        {"expand": "assistant"},
    ):
        assert (
            set(a.member_api.get(f"/api/assistants/{a.assistant.pk}/", query).json())
            == expected
        )
    assert a.member_api.get(f"/api/assistants/{b.assistant.pk}/").status_code == 404
    assert (
        not a.member_api.get("/api/assistants/", {"institution_id": b.institution.pk})
        .json()["results"][0]
        .get("system_prompt")
    )
    for field in (
        "system_prompt",
        "widget_enabled",
        "widget_allowed_origins",
        "widget_primary_color",
        "widget_greeting",
    ):
        assert field in admin
        assert field in a.api.get("/api/assistants/").json()["results"][0]
    own = Conversation.objects.create(
        institution=a.institution, assistant=a.assistant, user=a.member
    )
    assert a.member_api.get(f"/api/conversations/{own.public_id}/").json()[
        "assistant"
    ] == {
        "id": a.assistant.pk,
        "name": a.assistant.name,
    }
    assert (
        a.member_api.patch(
            f"/api/assistants/{a.assistant.pk}/",
            {"system_prompt": "attack"},
            format="json",
        ).status_code
        == 403
    )
    assert (
        a.api.patch(
            f"/api/assistants/{b.assistant.pk}/", {"name": "attack"}, format="json"
        ).status_code
        == 404
    )


@pytest.mark.parametrize("value", ["", "banana", "READY", "pending,ready"])
def test_document_invalid_status(institution_env, value):
    assert (
        institution_env[0].api.get("/api/documents/", {"status": value}).status_code
        == 400
    )


@pytest.mark.parametrize(
    "value", ["", "abc", "0", "-1", "1.5", "9" * 10000, str(2**63), "١"]
)
def test_document_invalid_assistant_filter_fails_safely(institution_env, value):
    assert (
        institution_env[0].api.get("/api/documents/", {"assistant": value}).status_code
        == 400
    )


def test_combined_document_filters_and_member_read_scope(institution_env):
    a, b = institution_env
    own = Document.objects.create(
        institution=a.institution, assistant=a.assistant, name="Own"
    )
    Document.objects.create(
        institution=a.institution, assistant=a.assistant, name="Failed", status="failed"
    )
    Document.objects.create(
        institution=b.institution, assistant=b.assistant, name="Foreign"
    )
    for api in (a.api, a.member_api):
        data = api.get(
            "/api/documents/", {"status": "pending", "assistant": a.assistant.pk}
        ).json()
        assert [item["id"] for item in data["results"]] == [own.pk]
        assert (
            api.get("/api/documents/", {"assistant": b.assistant.pk}).json()["results"]
            == []
        )
    before = Document.objects.count()
    assert (
        a.api.post(
            "/api/documents/",
            {"assistant": b.assistant.pk, "name": "Foreign"},
            format="json",
        ).status_code
        == 400
    )
    assert Document.objects.count() == before


def test_no_admin_override_for_any_conversation_owner(institution_env):
    a, _ = institution_env
    internal = Conversation.objects.create(
        institution=a.institution, assistant=a.assistant, user=a.member
    )
    widget = WidgetSession.objects.create(
        institution=a.institution,
        assistant=a.assistant,
        token_hash="b" * 64,
        expires_at=timezone.now(),
    )
    public = Conversation.objects.create(
        institution=a.institution, assistant=a.assistant, widget_session=widget
    )
    integration = Integration.objects.create(
        institution=a.institution, assistant=a.assistant, name="External"
    )
    external = Conversation.objects.create(
        institution=a.institution,
        assistant=a.assistant,
        integration=integration,
        external_user_id="SECRET",
    )
    for conv in (internal, public, external):
        Message.objects.create(conversation=conv, role="user", content="PRIVATE")
        assert a.api.get(f"/api/conversations/{conv.public_id}/").status_code == 404
        assert (
            a.api.get(f"/api/conversations/{conv.public_id}/messages/").status_code
            == 404
        )
        assert (
            a.api.get(
                f"/api/v2/integration/conversations/{conv.pk}/messages/"
            ).status_code
            == 401
        )
    assert a.api.get("/api/conversations/").json()["results"] == []
    for path in ("/api/institution/summary/", "/api/institution/users/"):
        assert APIClient().get(path).status_code == 401
        assert a.member_api.get(path).status_code == 403
        Institution.objects.filter(pk=a.institution.pk).update(is_active=False)
        assert a.api.get(path).status_code == 403
        Institution.objects.filter(pk=a.institution.pk).update(is_active=True)
