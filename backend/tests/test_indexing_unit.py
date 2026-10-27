from unittest.mock import patch

import pytest
from apps.documents import indexing, tasks
from apps.documents.embeddings import EmbeddingError, TransientEmbeddingError


@pytest.mark.parametrize("institution", [None, True, False, "1", 1.5, 0, -1])
def test_invalid_institution(institution):
    with pytest.raises(ValueError):
        indexing.search_chunks(institution_id=institution, query="query")


def test_missing_or_positional_institution():
    with pytest.raises(TypeError):
        indexing.search_chunks(query="query")
    with pytest.raises(TypeError):
        indexing.search_chunks(1, query="query")


def test_empty_query_has_no_provider_or_db_call():
    assert indexing.search_chunks(institution_id=1, query=" \n ") == []


@pytest.mark.parametrize(
    "error,failures,calls",
    [
        (TransientEmbeddingError, 2, 3),
        (TransientEmbeddingError, 10, 4),
        (EmbeddingError, 10, 1),
        (RuntimeError, 10, 1),
    ],
)
def test_task_retry_policy(settings, error, failures, calls):
    settings.CELERY_TASK_EAGER_PROPAGATES = False
    failure = error("failed")
    with patch.object(
        indexing, "index_document", side_effect=[failure] * failures + [None]
    ) as run:
        result = tasks.index_document.apply(args=[17, 3], throw=False)
    assert run.call_count == calls
    assert all(call.args == (17, 3) for call in run.call_args_list)
    if failures < calls:
        assert result.successful()
    else:
        assert result.failed()
        with pytest.raises(error):
            result.get(propagate=True)
