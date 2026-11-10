"""BK-017: storage, channel boundaries, privacy and bounded history queries."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from apps.accounts.models import User
from apps.assistants.models import Assistant
from apps.conversations import turns
from apps.conversations.feedback import record_feedback
from apps.conversations.models import Conversation, Feedback, Message
from apps.institutions.models import Institution
from apps.integrations import credentials
from apps.integrations.models import Integration
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def authenticated(scheme, token):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"{scheme} {token}")
    return client


def target(conversation):
    Message.objects.create(
        conversation=conversation, role="user", content="PRIVATE QUESTION"
    )
    return Message.objects.create(
        conversation=conversation,
        role="assistant",
        content="PRIVATE ANSWER",
        sources=[{"document_id": 31, "document_name": "Manual", "chunk_ids": [9]}],
    )


@pytest.fixture
def env(setup_widget):
    e = setup_widget
    e.client = authenticated("Token", Token.objects.create(user=e.user).key)
    e.chat = Conversation.objects.create(
        institution=e.institution, assistant=e.assistant, user=e.user
    )
    e.widget_session, token = turns.start_visitor_session(assistant=e.assistant)
    e.widget = e.widget_session.conversation
    e.widget_client = authenticated("Widget", token)
    e.integration = Integration.objects.create(
        institution=e.institution, assistant=e.assistant, name="Portal", is_active=True
    )
    e.credential, e.secret = credentials.create_credential(e.integration)
    e.session, token = credentials.issue_session(
        credential=e.credential, external_user_id="employee", metadata={}
    )
    e.integration_client = authenticated("IntegrationSession", token)
    e.external = turns.start_as_external(session=e.session)
    e.channels = {}
    for name, conv, client, base in (
        ("chat", e.chat, e.client, f"/api/conversations/{e.chat.public_id}/messages/"),
        (
            "widget",
            e.widget,
            e.widget_client,
            f"/api/widget/{e.assistant.public_id}/messages/",
        ),
        (
            "integration",
            e.external,
            e.integration_client,
            f"/api/integration/conversations/{e.external.pk}/messages/",
        ),
    ):
        message = target(conv)
        e.channels[name] = SimpleNamespace(
            conversation=conv,
            message=message,
            client=client,
            url=f"{base}{message.pk if name == 'integration' else message.public_id}/feedback/",
            history=base,
        )
    e.foreign_institution = Institution.objects.create(
        name="Foreign", slug="foreign-feedback"
    )
    e.foreign_assistant = Assistant.objects.create(
        institution=e.foreign_institution, name="Foreign"
    )
    e.foreign_user = User.objects.create_user(
        "foreign-feedback@example.com", institution=e.foreign_institution, role="admin"
    )
    e.foreign_conversation = Conversation.objects.create(
        institution=e.foreign_institution,
        assistant=e.foreign_assistant,
        user=e.foreign_user,
    )
    e.foreign_message = target(e.foreign_conversation)
    e.member = User.objects.create_user(
        "feedback-member@example.com", institution=e.institution, role="member"
    )
    e.other_conversation = Conversation.objects.create(
        institution=e.institution, assistant=e.assistant, user=e.member
    )
    e.other_message = target(e.other_conversation)
    return e


@pytest.mark.parametrize("channel", ["chat", "widget", "integration"])
def test_replacement_idempotency_history_and_no_generation(env, channel):
    c = env.channels[channel]
    before = list(Message.objects.values())
    timestamp = c.conversation.updated_at
    response = c.client.put(
        c.url, {"rating": "positive", "comment": "  Claro\n\tútil  "}, format="json"
    )
    assert response.status_code == 201, response.data
    assert set(response.data) == {"rating", "comment", "created_at", "updated_at"}
    assert response.data["comment"] == "Claro\n\tútil"
    feedback = Feedback.objects.get(message=c.message)
    created_at = feedback.created_at
    initial_updated_at = feedback.updated_at
    for payload, comment in [
        ({"rating": "negative", "comment": "new"}, "new"),
        ({"rating": "negative", "comment": "new"}, "new"),
        ({"rating": "positive"}, ""),
        ({"rating": "positive", "comment": " \t\n "}, ""),
    ]:
        updated = c.client.put(c.url, payload, format="json")
        assert updated.status_code == 200
        feedback.refresh_from_db()
        assert feedback.comment == comment and feedback.created_at == created_at
        assert Feedback.objects.filter(message=c.message).count() == 1
    assert feedback.updated_at > initial_updated_at
    rows = c.client.get(c.history).data["results"]
    assert rows[0]["feedback"] is None
    assert rows[1]["feedback"] == {
        "rating": "positive",
        "comment": "",
        "updated_at": updated.data["updated_at"],
    }
    c.conversation.refresh_from_db()
    assert c.conversation.updated_at == timestamp
    assert list(Message.objects.values()) == before
    env.rag.assert_not_called()


INVALID = [
    {},
    {"rating": "neutral"},
    {"rating": True},
    {"rating": []},
    {"rating": {}},
    *[
        {"rating": "positive", "comment": v}
        for v in (None, 1, True, [], {}, "x" * 1001, "a\x00b", "a\x1fb", "a\x85b")
    ],
    *[
        {"rating": "positive", key: 1}
        for key in (
            "institution",
            "user",
            "session",
            "integration",
            "external_user_id",
            "conversation",
            "assistant",
            "role",
            "created_at",
            "updated_at",
            "feedback",
        )
    ],
]


@pytest.mark.parametrize("channel", ["chat", "widget", "integration"])
@pytest.mark.parametrize("payload", INVALID)
def test_strict_input(env, channel, payload):
    c = env.channels[channel]
    assert c.client.put(c.url, payload, format="json").status_code == 400
    assert not Feedback.objects.exists()
    env.rag.assert_not_called()


@pytest.mark.parametrize("channel", ["chat", "widget", "integration"])
def test_authorization_precedes_input_and_invalid_targets_are_indistinguishable(
    env, channel
):
    c = env.channels[channel]
    same_owner_other = Conversation.objects.create(
        institution=env.institution, assistant=env.assistant, user=env.user
    )

    def identifier(m):
        return m.pk if channel == "integration" else str(m.public_id)

    targets = [
        999999,
        identifier(c.conversation.messages.get(role="user")),
        identifier(env.other_message),
        identifier(env.foreign_message),
        identifier(target(same_owner_other)),
    ]
    targets.extend(
        identifier(v.message) for key, v in env.channels.items() if key != channel
    )
    bodies = []
    for message_id in targets:
        response = c.client.put(
            c.url.replace(
                f"/{identifier(c.message)}/feedback/", f"/{message_id}/feedback/"
            ),
            {"rating": "invalid"},
            format="json",
        )
        assert response.status_code == 404, response.data
        bodies.append(response.data)
    assert all(body == bodies[0] for body in bodies)
    assert not Feedback.objects.exists()


def test_internal_owner_member_inactive_history_and_method_restrictions(env):
    c = env.channels["chat"]
    env.assistant.is_active = False
    env.assistant.save()
    assert c.client.put(c.url, {"rating": "positive"}, format="json").status_code == 201
    member = authenticated("Token", Token.objects.create(user=env.member).key)
    own_url = f"/api/conversations/{env.other_conversation.public_id}/messages/{env.other_message.public_id}/feedback/"
    assert member.put(own_url, {"rating": "negative"}, format="json").status_code == 201
    assert (
        c.client.put(own_url, {"rating": "positive"}, format="json").status_code == 404
    )
    assert member.put(c.url, {"rating": "positive"}, format="json").status_code == 404
    for method in ("put", "patch"):
        assert (
            getattr(c.client, method)(
                f"/api/conversations/{env.chat.public_id}/", {}, format="json"
            ).status_code
            == 405
        )
    assert c.client.delete(c.url).status_code == 405
    env.institution.is_active = False
    env.institution.save()
    assert c.client.put(c.url, {"rating": "positive"}, format="json").status_code == 403


def test_internal_authentication_and_csrf(env):
    c = env.channels["chat"]
    for client in (
        APIClient(),
        authenticated("Token", "invalid"),
        env.widget_client,
        env.integration_client,
    ):
        assert (
            client.put(c.url, {"rating": "positive"}, format="json").status_code == 401
        )
    client = APIClient(enforce_csrf_checks=True)
    client.force_login(env.user)
    assert client.put(c.url, {"rating": "positive"}, format="json").status_code == 403
    client.cookies["csrftoken"] = "a" * 32
    assert (
        client.put(
            c.url, {"rating": "positive"}, format="json", HTTP_X_CSRFTOKEN="a" * 32
        ).status_code
        == 201
    )


@pytest.mark.parametrize(
    "change,status",
    [
        ("expired", 401),
        ("revoked", 401),
        ("unpublished", 404),
        ("assistant", 404),
        ("institution", 404),
        ("uuid", 404),
    ],
)
def test_widget_credential_and_availability(env, change, status):
    c = env.channels["widget"]
    if change == "expired":
        env.widget_session.expires_at = timezone.now() - timedelta(seconds=1)
        env.widget_session.save()
    elif change == "revoked":
        env.widget_session.revoked_at = timezone.now()
        env.widget_session.save()
    elif change == "unpublished":
        env.assistant.widget_enabled = False
        env.assistant.save()
    elif change == "assistant":
        env.assistant.is_active = False
        env.assistant.save()
    elif change == "institution":
        env.institution.is_active = False
        env.institution.save()
    else:
        c.url = c.url.replace(
            str(env.assistant.public_id), "00000000-0000-0000-0000-000000000001"
        )
    assert (
        c.client.put(c.url, {"rating": "positive"}, format="json").status_code == status
    )
    assert not Feedback.objects.exists()


def test_widget_wrong_channels_and_session(env):
    c = env.channels["widget"]
    _, token = turns.start_visitor_session(assistant=env.assistant)
    assert (
        authenticated("Widget", token)
        .put(c.url, {"rating": "positive"}, format="json")
        .status_code
        == 404
    )
    for client in (
        APIClient(),
        authenticated("Widget", "bad"),
        env.client,
        env.integration_client,
    ):
        assert (
            client.put(c.url, {"rating": "positive"}, format="json").status_code == 401
        )
    browser = APIClient()
    browser.force_login(env.user)
    assert browser.put(c.url, {"rating": "positive"}, format="json").status_code == 401


def test_integration_renewal_identity_integration_and_tenant_scope(env):
    c = env.channels["integration"]
    assert (
        c.client.put(
            c.url, {"rating": "positive", "comment": "history"}, format="json"
        ).status_code
        == 201
    )
    _, token = credentials.issue_session(
        credential=env.credential, external_user_id="employee", metadata={}
    )
    renewed = authenticated("IntegrationSession", token)
    assert renewed.get(c.history).data["results"][1]["feedback"]["comment"] == "history"
    assert renewed.put(c.url, {"rating": "negative"}, format="json").status_code == 200
    for institution, assistant in (
        (env.institution, env.assistant),
        (env.foreign_institution, env.foreign_assistant),
    ):
        integration = Integration.objects.create(
            institution=institution, assistant=assistant, name="Other", is_active=True
        )
        cred, _ = credentials.create_credential(integration)
        _, token = credentials.issue_session(
            credential=cred, external_user_id="employee", metadata={}
        )
        assert (
            authenticated("IntegrationSession", token)
            .put(c.url, {"rating": "positive"}, format="json")
            .status_code
            == 404
        )
    _, token = credentials.issue_session(
        credential=env.credential, external_user_id="other", metadata={}
    )
    assert (
        authenticated("IntegrationSession", token)
        .put(c.url, {"rating": "positive"}, format="json")
        .status_code
        == 404
    )
    assert Feedback.objects.count() == 1


@pytest.mark.parametrize(
    "change,status",
    [
        ("expired", 401),
        ("revoked", 401),
        ("integration", 404),
        ("assistant", 404),
        ("institution", 404),
    ],
)
def test_integration_unavailable(env, change, status):
    obj = {
        "expired": env.session,
        "revoked": env.session,
        "integration": env.integration,
        "assistant": env.assistant,
        "institution": env.institution,
    }[change]
    if change == "expired":
        obj.expires_at = timezone.now() - timedelta(seconds=1)
    elif change == "revoked":
        obj.revoked_at = timezone.now()
    else:
        obj.is_active = False
    obj.save()
    c = env.channels["integration"]
    assert (
        c.client.put(c.url, {"rating": "positive"}, format="json").status_code == status
    )
    assert not Feedback.objects.exists()


def test_integration_wrong_authentication(env):
    c = env.channels["integration"]
    for client in (
        APIClient(),
        env.client,
        env.widget_client,
        authenticated("Integration", env.secret),
        authenticated("IntegrationSession", "bad"),
    ):
        assert (
            client.put(c.url, {"rating": "positive"}, format="json").status_code == 401
        )


def test_model_validation_and_database_constraints(env):
    c = env.channels["chat"]
    for rating in ("positive", "negative"):
        feedback = Feedback(
            message=c.message,
            institution=env.institution,
            rating=rating,
            comment=" \n ",
        )
        feedback.full_clean()
        assert feedback.comment == ""
    for message, institution in (
        (env.chat.messages.get(role="user"), env.institution),
        (env.foreign_message, env.institution),
        (c.message, env.foreign_institution),
    ):
        feedback = Feedback(message=message, institution=institution, rating="positive")
        with pytest.raises(ValidationError):
            feedback.clean()
        with pytest.raises(ValidationError):
            feedback.save()
    feedback, created = record_feedback(
        conversation=env.chat,
        message_id=c.message.pk,
        rating="positive",
        comment=" " + "x" * 1000 + " ",
    )
    assert (
        created
        and feedback.created_at
        and feedback.updated_at
        and len(feedback.comment) == 1000
    )
    for updates in (
        {"rating": "invalid"},
        {"comment": "x" * 1001},
        {"comment": None},
        {"institution_id": 999999},
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            Feedback.objects.filter(pk=feedback.pk).update(**updates)
            connection.check_constraints()
    with pytest.raises(IntegrityError), transaction.atomic():
        Feedback.objects.bulk_create(
            [
                Feedback(
                    message=c.message, institution=env.institution, rating="positive"
                )
            ]
        )
    with pytest.raises(ProtectedError) as error:
        env.institution.delete()
    assert feedback in error.value.protected_objects
    c.message.delete()
    assert not Feedback.objects.exists()


def test_admin_reporting_privacy_filters_pagination_and_scope(env):
    for name, c in env.channels.items():
        record_feedback(
            conversation=c.conversation,
            message_id=c.message.pk,
            rating="negative" if name == "widget" else "positive",
            comment="Sensitive comment",
        )
    foreign, _ = record_feedback(
        conversation=env.foreign_conversation,
        message_id=env.foreign_message.pk,
        rating="positive",
    )
    response = env.client.get("/api/feedback/?page_size=2")
    assert (
        response.status_code == 200
        and response.data["count"] == 3
        and response.data["next"]
    )
    rows = env.client.get("/api/feedback/").data["results"]
    assert {row["channel"] for row in rows} == {"chat", "widget", "integration"}
    assert all(
        set(row)
        == {
            "id",
            "rating",
            "comment",
            "created_at",
            "updated_at",
            "assistant",
            "channel",
        }
        for row in rows
    )
    assert all(
        row["assistant"] == {"id": env.assistant.pk, "name": env.assistant.name}
        for row in rows
    )
    assert "PRIVATE" not in str(rows) and "employee" not in str(rows)
    assert env.client.get(f"/api/feedback/{foreign.pk}/").status_code == 404
    assert env.client.get("/api/feedback/?rating=negative").data["count"] == 1
    assert (
        env.client.get(f"/api/feedback/?assistant={env.assistant.pk}").data["count"]
        == 3
    )
    assert (
        env.client.get(f"/api/feedback/?assistant={env.foreign_assistant.pk}").data[
            "count"
        ]
        == 0
    )
    for query in (
        "rating=neutral",
        "rating=",
        "assistant=bad",
        "assistant=1.2",
        "assistant=" + "9" * 100,
    ):
        assert env.client.get("/api/feedback/?" + query).status_code == 400
    member = authenticated("Token", Token.objects.create(user=env.member).key)
    foreign_client = authenticated(
        "Token", Token.objects.create(user=env.foreign_user).key
    )
    assert member.get("/api/feedback/").status_code == 403
    assert member.get(f"/api/feedback/{rows[0]['id']}/").status_code == 403
    assert foreign_client.get("/api/feedback/").data["count"] == 1
    assert foreign_client.get(f"/api/feedback/{rows[0]['id']}/").status_code == 404
    for client in (env.widget_client, env.integration_client, APIClient()):
        assert client.get("/api/feedback/").status_code == 401
    assert env.client.post("/api/feedback/", {}, format="json").status_code == 405


@pytest.mark.parametrize("channel", ["chat", "widget", "integration"])
def test_history_query_count_does_not_grow_per_message(
    env, channel, django_assert_num_queries
):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    c = env.channels[channel]
    with CaptureQueriesContext(connection) as queries:
        assert c.client.get(c.history).status_code == 200
    count = len(queries)
    for i in range(12):
        message = target(c.conversation)
        if i % 2:
            record_feedback(
                conversation=c.conversation, message_id=message.pk, rating="positive"
            )
    with django_assert_num_queries(count):
        response = c.client.get(c.history)
        assert response.status_code == 200 and response.data["count"] == 26


@pytest.mark.parametrize("channel", ["chat", "widget", "integration"])
@pytest.mark.parametrize(
    "comment",
    [
        "",
        " \t\n ",
        " " + "x" * 1000 + " ",
        "Primeira linha\n\tOutra linha",
        "<script>alert('text only')</script>",
    ],
)
def test_normalized_comments_are_plain_text_and_not_logged(
    env, channel, comment, caplog
):
    c = env.channels[channel]
    response = c.client.put(
        c.url, {"rating": "positive", "comment": comment}, format="json"
    )
    assert response.status_code == 201 and response.data["comment"] == comment.strip()
    assert Feedback.objects.get(message=c.message).comment == comment.strip()
    if comment.strip():
        assert comment.strip() not in caplog.text
    env.rag.assert_not_called()


@pytest.mark.parametrize(
    "rating,comment",
    [
        ("invalid", ""),
        ("positive", None),
        ("negative", []),
        ("negative", "x" * 1001),
        ("positive", "\x00"),
    ],
)
def test_service_validates_independently_of_http(env, rating, comment):
    with pytest.raises(ValidationError):
        record_feedback(
            conversation=env.chat,
            message_id=env.channels["chat"].message.pk,
            rating=rating,
            comment=comment,
        )
    assert not Feedback.objects.exists()


def test_fresh_turn_serializers_do_not_query_feedback(env, django_assert_num_queries):
    from apps.conversations.serializers import MessageSerializer
    from apps.integrations.serializers import IntegrationMessageSerializer
    from apps.widget.serializers import WidgetMessageSerializer

    user_message = env.chat.messages.get(role="user")
    assistant_message = env.channels["chat"].message
    with django_assert_num_queries(0):
        for serializer in (
            MessageSerializer,
            WidgetMessageSerializer,
            IntegrationMessageSerializer,
        ):
            assert (
                serializer(user_message, context={"fresh_turn": True}).data["feedback"]
                is None
            )
            assert (
                serializer(assistant_message, context={"fresh_turn": True}).data[
                    "feedback"
                ]
                is None
            )


@pytest.mark.parametrize("channel", ["chat", "widget", "integration"])
def test_feedback_is_read_only_in_message_creation(env, channel):
    c = env.channels[channel]
    before = Message.objects.count()
    response = c.client.post(
        c.history,
        {"content": "Question", "feedback": {"rating": "positive"}},
        format="json",
    )
    if channel == "chat":
        assert response.status_code == 201
        assert Message.objects.count() == before + 2
        assert response.data["user_message"]["content"] == "Question"
        assert response.data["assistant_message"]["feedback"] is None
        env.rag.assert_called_once()
    else:
        assert response.status_code == 400
        assert Message.objects.count() == before
        env.rag.assert_not_called()
    assert not Feedback.objects.exists()
