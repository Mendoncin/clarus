"""Deterministic code-point splitting. Algorithm changes require a full reindex."""

import unicodedata

CHUNK_MAX_CHARS = 1500
CHUNK_OVERLAP_CHARS = 200
_SEPARATORS = ("\n\n", "\n", ". ", " ")


def chunk_text(text: str) -> list[str]:
    text = text.strip()
    chunks = []
    start = previous_end = 0
    while start < len(text):
        end = min(start + CHUNK_MAX_CHARS, len(text))
        if end < len(text):
            # Greedily take the last boundary at the first usable level. Search
            # beyond the previous chunk so overlap can never prevent progress.
            for separator in _SEPARATORS:
                boundary = text.rfind(separator, max(start, previous_end), end)
                if boundary != -1:
                    end = boundary + len(separator)
                    break
            safe_end = end
            while safe_end > max(start, previous_end) and unicodedata.combining(
                text[safe_end]
            ):
                safe_end -= 1
            if safe_end > max(start, previous_end):
                end = safe_end
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end == len(text):
            break
        overlap_start = max(start + 1, end - CHUNK_OVERLAP_CHARS)
        # Move forward, never exceeding the overlap budget or losing new text.
        for index in range(overlap_start, end):
            if text[index].isspace():
                overlap_start = index + 1
                break
        while overlap_start < end and unicodedata.combining(text[overlap_start]):
            overlap_start += 1
        start, previous_end = overlap_start, end
    return chunks
