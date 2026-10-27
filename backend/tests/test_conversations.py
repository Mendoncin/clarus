from types import SimpleNamespace

import pytest
from apps.accounts.models import User
from apps.assistants.models import Assistant
from apps.conversations.models import Conversation, Message
from apps.conversations.turns import start_conversation
from apps.institutions.models import Institution
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError

pytestmark = pytest.mark.django_db


@pytest.fixture
def people():
    institutions = [
        Institution.objects.create(name=slug, slug=slug) for slug in ("a", "b")
    ]
    users = [
        User.objects.create_user(
            f"{index}@example.com", institution=institution, role=role
        )
        for index, (institution, role) in enumerate(
            [
                (institutions[0], "member"),
                (institutions[0], "admin"),
                (institutions[1], "member"),
            ]
        )
    ]
    assistants = [
        Assistant.objects.create(
            institution=institution, name="Assistant", system_prompt="private"
        )
        for institution in institutions
    ]
    return SimpleNamespace(
        institutions=institutions, users=users, assistants=assistants
    )


@pytest.fixture
def conversation(people):
    return start_conversation(
        user=people.users[0], assistant_id=people.assistants[0].pk
    )


def test_conversation_ownership_and_timestamps(conversation, people):
    assert conversation.institution_id == people.users[0].institution_id
    assert conversation.user_id == people.users[0].pk
    assert conversation.assistant_id == people.assistants[0].pk
    assert conversation.created_at <= conversation.updated_at
    conversation.clean()


@pytest.mark.parametrize("field", ["user", "assistant"])
def test_clean_rejects_foreign_owner(conversation, people, field):
    setattr(
        conversation,
        field,
        people.users[2] if field == "user" else people.assistants[1],
    )
    with pytest.raises(ValidationError) as error:
        conversation.clean()
    assert field in error.value.message_dict


def test_clean_rejects_internal_user(conversation):
    conversation.user = User.objects.create_user("internal@example.com")
    with pytest.raises(ValidationError):
        conversation.clean()


@pytest.mark.parametrize("field", ["user", "assistant", "institution"])
def test_history_protects_parents(conversation, field):
    with pytest.raises(ProtectedError):
        getattr(conversation, field).delete()
    assert Conversation.objects.filter(pk=conversation.pk).exists()


@pytest.mark.parametrize(
    "fields",
    [{"role": "system"}, {"content": ""}, {"sources": [{"document_id": 12}]}],
)
def test_message_database_constraints(conversation, fields):
    values = {"role": "user", "content": "text", "sources": []} | fields
    with pytest.raises(IntegrityError), transaction.atomic():
        Message.objects.create(conversation=conversation, **values)


def test_message_defaults_and_cascade(conversation):
    first = Message.objects.create(
        conversation=conversation, role="user", content="Olá"
    )
    second = Message.objects.create(
        conversation=conversation, role="assistant", content="Answer"
    )
    assert first.created_at and first.sources == second.sources == []
    assert "institution" not in {field.name for field in Message._meta.fields}
    conversation.delete()
    assert not Message.objects.filter(pk__in=[first.pk, second.pk]).exists()
