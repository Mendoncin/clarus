import pytest
from django.urls import resolve, reverse

from .test_conversations import conversation as conversation_fixture
from .test_conversations import people as people_fixture
from .test_documents_api import authenticated_client

conversation = conversation_fixture
people = people_fixture


@pytest.mark.parametrize(
    "name,args,path",
    [
        ("accounts:token", [], "/api/auth/token/"),
        ("accounts:logout", [], "/api/auth/logout/"),
        ("accounts:me", [], "/api/me/"),
        ("assistants:assistant-list", [], "/api/assistants/"),
        ("assistants:assistant-detail", [1], "/api/assistants/1/"),
        ("documents:document-list", [], "/api/documents/"),
        ("documents:document-detail", [1], "/api/documents/1/"),
        ("documents:document-file", [1], "/api/documents/1/file/"),
        ("documents:document-process", [1], "/api/documents/1/process/"),
        ("conversations:conversation-list", [], "/api/conversations/"),
        ("conversations:conversation-detail", [1], "/api/conversations/1/"),
        ("conversations:conversation-messages", [1], "/api/conversations/1/messages/"),
    ],
)
def test_url_contract(name, args, path):
    assert reverse(name, args=args) == path
    assert resolve(path).view_name == name


@pytest.mark.django_db
@pytest.mark.parametrize(
    "suffix,methods",
    [
        ("", ["put", "patch", "delete"]),
        ("detail", ["post", "put", "patch", "delete"]),
        ("messages", ["put", "patch", "delete"]),
    ],
)
def test_unsupported_methods(conversation, suffix, methods):
    url = "/api/conversations/"
    if suffix:
        url += f"{conversation.pk}/"
    if suffix == "messages":
        url += "messages/"
    api = authenticated_client(conversation.user)
    for method in methods:
        assert getattr(api, method)(url, {}, format="json").status_code == 405


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"content": None},
        {"content": 12},
        {"content": True},
        {"content": []},
        {"content": {}},
        {"content": ""},
        {"content": " \n\t"},
        {"content": "x" * 4001},
    ],
)
def test_question_serializer_rejects_invalid_types(payload):
    from apps.conversations.serializers import MessageCreateSerializer

    serializer = MessageCreateSerializer(data=payload)
    assert not serializer.is_valid()
    assert "content" in serializer.errors


def test_question_serializer_keeps_literal_input():
    from apps.conversations.serializers import MessageCreateSerializer

    content = "  Pergunta\n "
    serializer = MessageCreateSerializer(data={"content": content})
    assert serializer.is_valid()
    assert serializer.validated_data["content"] == content


@pytest.mark.parametrize(
    "extra",
    [{"feedback": {"rating": "positive"}}, {"feedback": None}, {"unknown": "ignored"}],
)
def test_message_create_preserves_bk013_unknown_field_compatibility(extra):
    from apps.conversations.serializers import MessageCreateSerializer

    serializer = MessageCreateSerializer(data={"content": "Minha pergunta", **extra})
    assert serializer.is_valid(), serializer.errors
    assert serializer.validated_data == {"content": "Minha pergunta"}
