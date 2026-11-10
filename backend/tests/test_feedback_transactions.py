"""Real PostgreSQL uniqueness races and populated migration preservation."""

from threading import Barrier

import pytest
from apps.conversations.feedback import record_feedback
from apps.conversations.models import Conversation, Feedback, Message
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from .f06_migration_fixtures import pre_uuid_values
from .test_document_processing_concurrency import _join, _start
from .test_feedback import env as feedback_fixture

env = feedback_fixture

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("existing", [False, True])
def test_concurrent_writes_have_one_row_without_uniqueness_race(env, existing):
    assert connection.vendor == "postgresql"
    message = env.channels["chat"].message
    if existing:
        record_feedback(conversation=env.chat, message_id=message.pk, rating="positive")
    barrier = Barrier(2, timeout=5)

    def write(rating):
        conversation = Conversation.objects.get(pk=env.chat.pk)
        barrier.wait()
        feedback, created = record_feedback(
            conversation=conversation,
            message_id=message.pk,
            rating=rating,
            comment=rating,
        )
        return feedback.pk, created

    workers = [_start(lambda: write("positive")), _start(lambda: write("negative"))]
    results = [_join(worker) for worker in workers]
    assert results[0][0] == results[1][0]
    assert sum(created for _, created in results) == (0 if existing else 1)
    assert Feedback.objects.filter(message=message).count() == 1
    feedback = Feedback.objects.get(message=message)
    assert (
        feedback.rating in Feedback.Rating.values
        and feedback.comment == feedback.rating
    )


def test_populated_forward_and_feedback_only_reverse(env):
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    before = [
        (
            "conversations",
            "0003_remove_conversation_conversations_single_owner_and_more",
        )
    ]
    conversations = pre_uuid_values(Conversation.objects.order_by("pk"))
    messages = pre_uuid_values(Message.objects.order_by("pk"))
    try:
        executor.migrate(before)
        assert "conversations_feedback" not in connection.introspection.table_names()
        MigrationExecutor(connection).migrate(latest)
        assert pre_uuid_values(Conversation.objects.order_by("pk")) == conversations
        assert pre_uuid_values(Message.objects.order_by("pk")) == messages
        record_feedback(
            conversation=env.chat,
            message_id=env.channels["chat"].message.pk,
            rating="positive",
        )
        assert Feedback.objects.count() == 1
        MigrationExecutor(connection).migrate(before)
        assert "conversations_feedback" not in connection.introspection.table_names()
        assert pre_uuid_values(Conversation.objects.order_by("pk")) == conversations
        assert pre_uuid_values(Message.objects.order_by("pk")) == messages
        MigrationExecutor(connection).migrate(latest)
        assert Feedback.objects.count() == 0
    finally:
        MigrationExecutor(connection).migrate(latest)
