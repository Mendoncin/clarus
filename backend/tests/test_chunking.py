import unicodedata

import pytest
from apps.documents.chunking import (
    CHUNK_MAX_CHARS,
    CHUNK_OVERLAP_CHARS,
    chunk_text,
)


@pytest.mark.parametrize("text", ["", " ", "\n\t"])
def test_empty(text):
    assert chunk_text(text) == []


def test_short():
    assert chunk_text("  Hello\nworld.  ") == ["Hello\nworld."]


@pytest.mark.parametrize(
    "text",
    [
        ("A paragraph. " * 50 + "\n\n") * 20,
        "line\n" * 2000,
        "Sentence. " * 2000,
        "word " * 5000,
        "https://example.com/" + "x" * 15000,
        "a" * 1499 + "q\u0301" + "z" * 4000,
    ],
)
def test_invariants_and_determinism(text):
    chunks = chunk_text(text)
    assert len(chunks) > 1
    assert all(0 < len(chunk) <= CHUNK_MAX_CHARS for chunk in chunks)
    assert all(chunk == chunk.strip() for chunk in chunks)
    assert chunks == chunk_text(text) == chunk_text(text)
    assert all(not unicodedata.combining(chunk[0]) for chunk in chunks)
    assert all(chunk in text for chunk in chunks)


def test_overlap_and_complete_coverage():
    text = " ".join(f"word{i:05d}" for i in range(1000))
    chunks = chunk_text(text)
    previous_end = 0
    for index, chunk in enumerate(chunks):
        start = text.index(chunk)
        if index:
            assert 0 < previous_end - start <= CHUNK_OVERLAP_CHARS
            assert text[start - 1].isspace()
        assert start + len(chunk) > previous_end
        previous_end = start + len(chunk)
    assert previous_end == len(text)


def test_hard_cut_and_combining_boundary():
    text = "a" * 1499 + "q\u0301" + "z" * 1800
    chunks = chunk_text(text)
    assert "q\u0301" in "".join(chunks)
    assert all(not unicodedata.combining(chunk[0]) for chunk in chunks)
    assert max(map(len, chunks)) <= 1500
    assert CHUNK_OVERLAP_CHARS < CHUNK_MAX_CHARS


def test_paragraph_preference():
    first = "a " * 400
    second = "b " * 400
    chunks = chunk_text(first + "\n\n" + second)
    assert chunks[0] == first.strip()
