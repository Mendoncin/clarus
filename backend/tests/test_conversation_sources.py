from unittest.mock import patch

import pytest
from apps.conversations.models import Conversation, Message
from apps.conversations.turns import ask
from apps.documents import indexing
from apps.documents.models import Chunk, Document
from apps.documents.rag import ANSWERED, RAGResult, RAGSource

from .test_conversations import conversation as conversation_fixture
from .test_conversations import people as people_fixture
from .test_documents_api import authenticated_client

pytestmark = pytest.mark.django_db
conversation = conversation_fixture
people = people_fixture


def test_snapshot_survives_real_reindex_and_document_api_delete(conversation, people):
    document = Document.objects.create(
        institution_id=conversation.institution_id,
        assistant=conversation.assistant,
        name="Regimento",
        status="ready",
        processed_text="Original evidence",
        processing_attempt=1,
    )
    with patch.object(
        indexing,
        "embed_texts",
        side_effect=lambda texts: [[1.0] + [0.0] * 1535 for _ in texts],
    ):
        indexing.index_document(document.pk, 1)
        old_ids = list(document.chunks.values_list("pk", flat=True))
        assert old_ids
        result = RAGResult(
            ANSWERED,
            "Answer",
            (RAGSource(document.pk, document.name, tuple(old_ids)),),
            None,
            None,
        )
        with patch("apps.conversations.turns.answer_question", return_value=result):
            _, response = ask(
                user=conversation.user, conversation_id=conversation.pk, question="q"
            )
        snapshot = Message.objects.values().get(pk=response.pk)
        indexing.index_document(document.pk, 1)
        assert document.chunks.exists()
        assert not Chunk.objects.filter(pk__in=old_ids).exists()
        assert Message.objects.values().get(pk=response.pk) == snapshot
    api = authenticated_client(people.users[1])
    assert api.delete(f"/api/documents/{document.pk}/").status_code == 204
    assert not Document.objects.filter(pk=document.pk).exists()
    assert not Chunk.objects.filter(document_id=document.pk).exists()
    assert Conversation.objects.filter(pk=conversation.pk).exists()
    assert Message.objects.values().get(pk=response.pk) == snapshot
