import hashlib
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from apps.assistants.generation import GenerationError, TransientGenerationError
from apps.assistants.models import Assistant
from apps.assistants.serializers import AssistantSerializer
from apps.assistants.widget_config import normalize_origins
from apps.conversations import turns
from apps.conversations.models import Conversation, Message, WidgetSession
from apps.conversations.widget_sessions import InvalidWidgetSession
from apps.documents.embeddings import EmbeddingError
from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER
from apps.institutions.models import Institution
from apps.widget.serializers import WidgetMessageSerializer
from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone
from rest_framework.authtoken.models import Token

pytestmark = pytest.mark.django_db


def url(assistant, suffix="messages"):
    return f"/api/widget/{assistant.public_id}/{suffix}/"


def create_session(env):
    response = env.client.post(url(env.assistant, "sessions"), {}, format="json")
    assert response.status_code == 201
    return response.data["token"]


def authorize(env, token):
    env.client.credentials(HTTP_AUTHORIZATION=f"Widget {token}")


def test_creation_hash_scope_ttl_and_one_time_response(setup_widget, caplog):
    env = setup_widget
    before = timezone.now()
    token = create_session(env)
    session = WidgetSession.objects.get()
    conversation = Conversation.objects.get()
    assert session.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert session.token_hash != token and len(token) == 43
    assert (
        before + timedelta(hours=24)
        <= session.expires_at
        <= timezone.now() + timedelta(hours=24)
    )
    assert conversation.user_id is None and conversation.widget_session == session
    assert conversation.institution == session.institution == env.institution
    assert conversation.assistant == session.assistant == env.assistant
    conversation.full_clean()
    session.full_clean()
    authorize(env, token)
    history = env.client.get(url(env.assistant))
    assert history.status_code == 200 and history.data["results"] == []
    assert token not in str(history.data) and session.token_hash not in str(
        history.data
    )
    turn = env.client.post(url(env.assistant), {"content": " Q "}, format="json")
    assert turn.status_code == 201
    assert token not in str(turn.data) and token not in caplog.text
    assert set(turn.data) == {"status", "user_message", "assistant_message"}
    assert turn.data["assistant_message"]["sources"] == [
        {"document_name": "<b>Manual</b>"}
    ]
    assert turn.data["user_message"]["sources"] == []
    assert set(turn.data["assistant_message"]) == {
        "id",
        "role",
        "content",
        "created_at",
        "sources",
        "feedback",
    }
    assert Message.objects.get(role="user").content == " Q "
    env.rag.assert_called_once_with(assistant=env.assistant, question=" Q ")
    assert Message.objects.get(role="assistant").sources == [
        {"document_id": 9, "document_name": "<b>Manual</b>", "chunk_ids": [10]}
    ]
    history = env.client.get(url(env.assistant))
    assert [m["id"] for m in history.data["results"]] == list(
        map(str, Message.objects.order_by("id").values_list("public_id", flat=True))
    )
    assert token not in caplog.text


@pytest.mark.parametrize(
    "state", ["unpublished", "assistant_inactive", "institution_inactive", "missing"]
)
def test_publication_same_404_on_every_surface(setup_widget, state):
    env = setup_widget
    token = create_session(env)
    if state == "unpublished":
        env.assistant.widget_enabled = False
        env.assistant.save()
    elif state == "assistant_inactive":
        env.assistant.is_active = False
        env.assistant.save()
    elif state == "institution_inactive":
        env.institution.is_active = False
        env.institution.save()
    else:
        env.assistant.public_id = uuid.uuid4()
    authorize(env, token)
    for method, suffix in [
        ("get", "messages"),
        ("post", "messages"),
        ("post", "sessions"),
    ]:
        response = getattr(env.client, method)(
            url(env.assistant, suffix), {"content": "Q"}, format="json"
        )
        assert response.status_code == 404
        assert response.data == {
            "detail": "Widget unavailable.",
            "code": "widget_unavailable",
        }
    assert env.client.get(f"/widget/{env.assistant.public_id}/").status_code == 404
    assert WidgetSession.objects.count() == Conversation.objects.count() == 1
    assert not Message.objects.exists()
    env.rag.assert_not_called()


@pytest.mark.parametrize(
    "credential",
    [
        None,
        "",
        "Widget",
        "Widget bad",
        "Widget " + "a" * 43,
        "Token " + "a" * 43,
        "Bearer " + "a" * 43,
        "Widget a b",
    ],
)
def test_invalid_auth_never_falls_through(setup_widget, credential):
    env = setup_widget
    if credential is not None:
        env.client.credentials(HTTP_AUTHORIZATION=credential)
    for method in ("get", "post"):
        response = getattr(env.client, method)(
            url(env.assistant), {"content": "Q"}, format="json"
        )
        assert response.status_code == 401
        assert response["WWW-Authenticate"] == "Widget"
        assert response.data["code"] == "session_invalid"
    assert not Message.objects.exists()


@pytest.mark.parametrize("invalid", ["expired", "revoked"])
def test_expiration_revocation_and_service_revalidation(setup_widget, invalid):
    env = setup_widget
    token = create_session(env)
    session = WidgetSession.objects.get()
    if invalid == "expired":
        session.expires_at = timezone.now() - timedelta(seconds=1)
    else:
        session.revoked_at = timezone.now()
    session.save()
    authorize(env, token)
    for method in ("get", "post"):
        response = getattr(env.client, method)(
            url(env.assistant), {"content": "Q"}, format="json"
        )
        assert response.status_code == 401
        assert response.data["code"] == (
            "session_expired" if invalid == "expired" else "session_invalid"
        )
    with pytest.raises(InvalidWidgetSession):
        turns.ask_as_visitor(session=session, question="Q")
    assert not Message.objects.exists()


@pytest.mark.parametrize("same_institution", [True, False])
def test_wrong_assistant_route_is_safe_404(setup_widget, same_institution):
    env = setup_widget
    token = create_session(env)
    institution = (
        env.institution
        if same_institution
        else Institution.objects.create(name="Other", slug="other")
    )
    other = Assistant.objects.create(
        name="Other", institution=institution, widget_enabled=True
    )
    authorize(env, token)
    for method in ("get", "post"):
        response = getattr(env.client, method)(
            url(other), {"content": "Q"}, format="json"
        )
        assert response.status_code == 404
        assert response.data["code"] == "widget_unavailable"
    assert not Message.objects.exists()


def test_cross_session_and_internal_api_isolation(setup_widget):
    env = setup_widget
    a = create_session(env)
    a_conversation = Conversation.objects.get()
    b = create_session(env)
    b_conversation = Conversation.objects.exclude(pk=a_conversation.pk).get()
    Message.objects.create(conversation=b_conversation, role="user", content="B only")
    authorize(env, a)
    response = env.client.get(
        url(env.assistant), {"conversation": b_conversation.pk, "user": env.user.pk}
    )
    assert response.data["results"] == []
    rejected = env.client.post(
        url(env.assistant),
        {"content": "Q", "conversation_id": b_conversation.pk},
        format="json",
    )
    assert rejected.status_code == 400
    assert (
        env.client.post(
            url(env.assistant), {"content": "A only"}, format="json"
        ).status_code
        == 201
    )
    assert list(a_conversation.messages.values_list("content", flat=True)) == [
        "A only",
        "Grounded answer",
    ]
    assert list(b_conversation.messages.values_list("content", flat=True)) == ["B only"]
    assert env.client.get("/api/conversations/").status_code == 401
    assert (
        env.client.get(
            f"/api/conversations/{a_conversation.public_id}/messages/"
        ).status_code
        == 401
    )
    authorize(env, b)
    assert [
        m["content"] for m in env.client.get(url(env.assistant)).data["results"]
    ] == ["B only"]
    env.client.credentials(
        HTTP_AUTHORIZATION="Token " + Token.objects.create(user=env.user).key
    )
    assert env.client.get(url(env.assistant)).status_code == 401
    assert env.client.get("/api/conversations/").data["results"] == []
    assert (
        env.client.get(
            f"/api/conversations/{a_conversation.public_id}/messages/"
        ).status_code
        == 404
    )
    env.client.credentials()
    env.client.force_login(env.user)
    assert env.client.get(url(env.assistant)).status_code == 401


def test_session_creation_atomic_rollback(setup_widget, monkeypatch):
    monkeypatch.setattr(
        Conversation.objects, "create", Mock(side_effect=DatabaseError("insert failed"))
    )
    with pytest.raises(DatabaseError):
        turns.start_visitor_session(assistant=setup_widget.assistant)
    assert not WidgetSession.objects.exists() and not Conversation.objects.exists()


@pytest.mark.parametrize("both", [False, True])
def test_database_requires_exactly_one_owner(setup_widget, both):
    env = setup_widget
    session, _ = turns.start_visitor_session(assistant=env.assistant)
    Conversation.objects.all().delete()
    with pytest.raises(IntegrityError), transaction.atomic():
        Conversation.objects.create(
            institution=env.institution,
            assistant=env.assistant,
            user=env.user if both else None,
            widget_session=session if both else None,
        )
    valid = Conversation.objects.create(
        institution=env.institution, assistant=env.assistant, user=env.user
    )
    valid.full_clean()
    valid = Conversation.objects.create(
        institution=env.institution, assistant=env.assistant, widget_session=session
    )
    valid.full_clean()


@pytest.mark.parametrize(
    "change",
    ["institution", "assistant", "session_assistant_institution", "user", "neither"],
)
def test_clean_rejects_inconsistent_widget_ownership(setup_widget, change):
    env = setup_widget
    session, _ = turns.start_visitor_session(assistant=env.assistant)
    conversation = session.conversation
    other_institution = Institution.objects.create(name="Other", slug="other")
    other = Assistant.objects.create(institution=other_institution, name="Other")
    if change == "institution":
        conversation.institution = other_institution
    elif change == "assistant":
        conversation.assistant = other
    elif change == "session_assistant_institution":
        Assistant.objects.filter(pk=env.assistant.pk).update(
            institution=other_institution
        )
    elif change == "user":
        conversation.user = env.user
    else:
        conversation.widget_session = None
    with pytest.raises(ValidationError):
        conversation.clean()


@pytest.mark.parametrize("content", ["", " \n ", 123, None, "x" * 4001])
def test_invalid_question_no_persistence(setup_widget, content):
    env = setup_widget
    authorize(env, create_session(env))
    assert (
        env.client.post(
            url(env.assistant), {"content": content}, format="json"
        ).status_code
        == 400
    )
    assert not Message.objects.exists()
    env.rag.assert_not_called()


@pytest.mark.parametrize(
    "error,status,code",
    [
        (EmbeddingError, 503, "retrieval_unavailable"),
        (GenerationError, 502, "generation_failed"),
        (TransientGenerationError, 503, "generation_unavailable"),
    ],
)
def test_sanitized_failure_keeps_user(setup_widget, error, status, code):
    env = setup_widget
    authorize(env, create_session(env))
    env.rag.side_effect = error("private provider secret")
    before = Conversation.objects.get().updated_at
    response = env.client.post(url(env.assistant), {"content": " Q "}, format="json")
    assert response.status_code == status and response.data["code"] == code
    assert "private" not in str(response.data)
    assert list(Message.objects.values_list("role", "content")) == [("user", " Q ")]
    assert Conversation.objects.get().updated_at > before


def test_insufficient_context_normal_201(setup_widget):
    env = setup_widget
    env.rag.return_value = SimpleNamespace(
        answer=INSUFFICIENT_CONTEXT_ANSWER, sources=[]
    )
    authorize(env, create_session(env))
    response = env.client.post(url(env.assistant), {"content": "Q"}, format="json")
    assert (
        response.status_code == 201
        and response.data["status"] == "insufficient_context"
    )
    assert response.data["assistant_message"]["sources"] == []


@pytest.mark.django_db(transaction=True)
def test_visitor_turn_commits_outside_rag_and_assistant_insert_failure(
    setup_widget, monkeypatch
):
    env = setup_widget
    session, _ = turns.start_visitor_session(assistant=env.assistant)

    def answer(**kwargs):
        from django.db import connection

        assert not connection.in_atomic_block
        assert Message.objects.get().role == "user"
        return SimpleNamespace(answer="Answer", sources=[])

    env.rag.side_effect = answer
    create = Message.objects.create

    def insert(**kwargs):
        if kwargs["role"] == "assistant":
            raise DatabaseError("insert failed")
        return create(**kwargs)

    monkeypatch.setattr(Message.objects, "create", insert)
    with pytest.raises(DatabaseError):
        turns.ask_as_visitor(session=session, question="Q")
    assert list(Message.objects.values_list("role", flat=True)) == ["user"]


def test_html_public_config_csp_and_no_session(setup_widget):
    env = setup_widget
    env.assistant.widget_greeting = '</script><script>alert("greeting")</script>'
    env.assistant.save()
    response = env.client.get(f"/widget/{env.assistant.public_id}/")
    assert response.status_code == 200 and not WidgetSession.objects.exists()
    assert "X-Frame-Options" not in response
    policy = response["Content-Security-Policy"]
    for directive in [
        "default-src 'none'",
        "script-src 'self'",
        "style-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors https://host.example",
    ]:
        assert directive in policy
    assert "no-store" in response["Cache-Control"]
    html = response.content.decode()
    assert "SECRET PROMPT" not in html and "token" not in html
    assert '</script><script>alert("greeting")</script>' not in html
    assert "\\u003C/script\\u003E" in html
    env.assistant.widget_allowed_origins = []
    env.assistant.save()
    assert (
        "frame-ancestors 'none'"
        in env.client.get(f"/widget/{env.assistant.public_id}/")[
            "Content-Security-Policy"
        ]
    )
    env.client.force_login(env.user)
    chat = env.client.get("/chat/")
    assert (
        chat["X-Frame-Options"] == "DENY"
        and "frame-ancestors 'none'" in chat["Content-Security-Policy"]
    )
    assert env.client.get("/admin/login/")["X-Frame-Options"] == "DENY"


@pytest.mark.parametrize(
    "value,expected",
    [
        (["HTTPS://EXAMPLE.COM/", "https://example.com"], ["https://example.com"]),
        (["https://BÜCHER.example"], ["https://xn--bcher-kva.example"]),
        (["https://example.com:8443"], ["https://example.com:8443"]),
        (["https://example.com:443/"], ["https://example.com"]),
        (["https://[::1]:8443"], ["https://[::1]:8443"]),
    ],
)
def test_normalize_origins(value, expected):
    assert normalize_origins(value) == expected


@pytest.mark.parametrize(
    "origin",
    [
        "*",
        "https://*.example.com",
        "https://a.example/path",
        "https://a.example?q=1",
        "https://a.example?",
        "https://a.example#",
        "https://a.example#f",
        "https://user:pass@a.example",
        "ftp://a.example",
        "http://example.com",
        "http://localhost",
        "https://a.example:0",
        "https://a.example:65536",
        "https://a.example:",
        "https://a.example\\evil",
        "https://a.example\n",
        "https://a.example/%2F",
        "https://bad_host",
        "https://a.example;evil",
        "https://[::1]evil",
        "https://[::1]:443evil",
    ],
)
def test_origin_rejected_consistently(setup_widget, origin):
    with pytest.raises(ValidationError):
        normalize_origins([origin])
    assistant = setup_widget.assistant
    serializer = AssistantSerializer(
        assistant, data={"widget_allowed_origins": [origin]}, partial=True
    )
    assert not serializer.is_valid()
    assistant.widget_allowed_origins = [origin]
    with pytest.raises(ValidationError):
        assistant.full_clean()


def test_dev_loopback_opt_in_and_production_fail_closed(settings):
    values = ["http://localhost:8081/", "http://127.0.0.1:8082", "http://[::1]:8083"]
    settings.DEBUG = True
    settings.CLARUS_WIDGET_ALLOW_HTTP_LOOPBACK = True
    assert normalize_origins(values) == [v.rstrip("/") for v in values]
    with pytest.raises(ValidationError):
        normalize_origins(["http://external.example"])
    settings.DEBUG = False
    for value in values:
        with pytest.raises(ValidationError):
            normalize_origins([value])
    with pytest.raises(ValidationError):
        normalize_origins([f"https://host{i}.example" for i in range(11)])


def test_branding_validation_and_member_permissions(setup_widget):
    env = setup_widget
    for field, value in [
        ("widget_primary_color", "red"),
        ("widget_primary_color", "#abc"),
        ("widget_greeting", "x" * 501),
    ]:
        serializer = AssistantSerializer(
            env.assistant, data={field: value}, partial=True
        )
        assert not serializer.is_valid()
    env.user.role = "member"
    env.user.save()
    env.client.force_authenticate(env.user)
    response = env.client.patch(
        f"/api/assistants/{env.assistant.pk}/", {"widget_enabled": False}, format="json"
    )
    assert response.status_code == 403
    env.assistant.refresh_from_db()
    assert env.assistant.widget_enabled
    env.user.role = "admin"
    env.user.save()
    public_id = env.assistant.public_id
    assert (
        env.client.patch(
            f"/api/assistants/{env.assistant.pk}/",
            {"public_id": str(uuid.uuid4()), "widget_enabled": False},
            format="json",
        ).status_code
        == 200
    )
    env.assistant.refresh_from_db()
    assert not env.assistant.widget_enabled and env.assistant.public_id == public_id


def test_public_source_serializer_is_explicit():
    message = Message(
        id=1,
        role="assistant",
        content="Answer",
        sources=[
            {
                "document_name": "<img src=x>",
                "document_id": 10,
                "chunk_ids": [2],
                "private": "hidden",
            }
        ],
    )
    assert WidgetMessageSerializer(message).data["sources"] == [
        {"document_name": "<img src=x>"}
    ]


def test_admin_origin_validation_matches_api_and_normalizes(setup_widget):
    from apps.assistants.forms import AssistantAdminForm

    env = setup_widget
    for origin in [
        "https://a.example\n",
        "https://*.example",
        "http://example.com",
        "https://a.example/path",
    ]:
        form = AssistantAdminForm(
            data={
                "name": "Public",
                "institution": env.institution.pk,
                "widget_allowed_origins": origin,
            },
            instance=env.assistant,
        )
        assert not form.is_valid() and "widget_allowed_origins" in form.errors
    form = AssistantAdminForm(
        data={
            "name": "Public",
            "institution": env.institution.pk,
            "widget_allowed_origins": "HTTPS://EXAMPLE.COM/,https://example.com",
        },
        instance=env.assistant,
    )
    assert form.is_valid(), form.errors
    assert form.cleaned_data["widget_allowed_origins"] == ["https://example.com"]
    assert "public_id" not in form.fields


def test_schema_widget_auth_fields_and_statuses():
    from drf_spectacular.generators import SchemaGenerator
    from drf_spectacular.validation import validate_schema

    schema = SchemaGenerator().get_schema(request=None, public=True)
    validate_schema(schema)
    session = schema["paths"]["/api/widget/{public_id}/sessions/"]["post"]
    assert not session.get("security") and "requestBody" not in session
    assert set(session["responses"]) == {"201", "404", "429"}
    messages = schema["paths"]["/api/widget/{public_id}/messages/"]
    for method in ("get", "post"):
        assert messages[method]["security"] == [{"widgetAuth": []}]
    assert set(messages["post"]["responses"]) == {
        "201",
        "400",
        "401",
        "404",
        "429",
        "502",
        "503",
    }
    assert set(messages["get"]["responses"]) == {"200", "401", "404", "429"}
    assert "PaginatedWidgetMessageList" in str(messages["get"]["responses"]["200"])
    components = schema["components"]["schemas"]
    assert set(components["WidgetMessage"]["properties"]) == {
        "id",
        "role",
        "content",
        "created_at",
        "sources",
        "feedback",
    }
    assert set(components["WidgetSource"]["properties"]) == {"document_name"}
    assert set(components["WidgetSession"]["properties"]) == {"token", "expires_at"}
    assert set(components["WidgetQuestionRequest"]["properties"]) == {"content"}
    scheme = schema["components"]["securitySchemes"]["widgetAuth"]
    assert scheme["type"] == "apiKey" and scheme["name"] == "Authorization"
    assert "Widget <token>" in scheme["description"]


def test_public_access_keeps_request_user_anonymous(setup_widget, monkeypatch):
    from apps.widget.authentication import HasWidgetSession

    original = HasWidgetSession.has_permission
    seen = []

    def check(self, request, view):
        seen.append(
            request.user.is_anonymous and isinstance(request.auth, WidgetSession)
        )
        return original(self, request, view)

    monkeypatch.setattr(HasWidgetSession, "has_permission", check)
    env = setup_widget
    authorize(env, create_session(env))
    assert env.client.get(url(env.assistant)).status_code == 200
    assert seen == [True]


def test_orphan_session_and_inconsistent_ownership_fail_closed(setup_widget):
    env = setup_widget
    token = create_session(env)
    session = WidgetSession.objects.get()
    conversation = session.conversation
    other = Assistant.objects.create(
        institution=env.institution, name="Other", widget_enabled=True
    )
    Conversation.objects.filter(pk=conversation.pk).update(assistant=other)
    authorize(env, token)
    assert env.client.get(url(env.assistant)).status_code == 401
    with pytest.raises(InvalidWidgetSession):
        turns.ask_as_visitor(session=session, question="Q")
    conversation.delete()
    assert env.client.get(url(env.assistant)).status_code == 401
    env.rag.assert_not_called()


def test_no_credentials_accepted_from_query_or_body(setup_widget):
    env = setup_widget
    token = create_session(env)
    assert env.client.get(url(env.assistant), {"token": token}).status_code == 401
    assert (
        env.client.post(
            url(env.assistant), {"token": token, "content": "Q"}, format="json"
        ).status_code
        == 401
    )
    assert not Message.objects.exists()


def test_public_html_has_exact_public_config_and_rejects_corrupt_origins(setup_widget):
    import json
    import re

    env = setup_widget
    html = env.client.get(f"/widget/{env.assistant.public_id}/").content.decode()
    config = json.loads(
        re.search(
            r'<script id="widget-config" type="application/json">(.*?)</script>',
            html,
            re.S,
        )[1]
    )
    assert set(config) == {"public_id", "name", "greeting", "primary_color"}
    env.assistant.widget_allowed_origins = ["https://host.example; script-src *"]
    env.assistant.save()
    response = env.client.get(f"/widget/{env.assistant.public_id}/")
    assert response.status_code == 404 and response["X-Frame-Options"] == "DENY"
