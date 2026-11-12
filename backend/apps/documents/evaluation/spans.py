"""Literal code-point spans [start, end), independent of persistent IDs."""

from dataclasses import dataclass


class SpanError(ValueError):
    pass


def occurrences(text, quote):
    if not quote:
        raise SpanError("empty substring")
    result = []
    start = text.find(quote)
    while start != -1:
        result.append((start, start + len(quote)))
        start = text.find(quote, start + 1)
    return result


def resolve_anchor(text, quote, occurrence=None):
    matches = occurrences(text, quote)
    if not matches:
        raise SpanError("quote does not occur literally in processed_text")
    if occurrence is None:
        if len(matches) != 1:
            raise SpanError("ambiguous quote; explicit 1-based occurrence required")
        return matches[0]
    if type(occurrence) is not int or not 1 <= occurrence <= len(matches):
        raise SpanError("occurrence outside available 1-based matches")
    return matches[occurrence - 1]


@dataclass(frozen=True)
class ChunkReference:
    text: str
    # Ordering metadata, never a database identity. Gaps are permitted.
    position: int | None = None
    # Exact offsets are optional authoritative context from a future caller.
    start: int | None = None


def map_chunks(text, chunks):
    """Find the unique monotonic alignment, including overlapping substrings.

    Input order is logical unless all positions are supplied (then sort by position).
    Both starts and ends must advance. Every plausible alignment is considered,
    including future chunks as context; zero or multiple alignments fail closed.
    Exact starts, when supplied, must themselves match literally. No fuzzy matching,
    normalization, assumed overlap budget or arbitrary first-match choice.
    """
    refs = [ChunkReference(c) if isinstance(c, str) else c for c in chunks]
    if not refs:
        return []
    if any(r.position is not None for r in refs):
        if not all(type(r.position) is int and r.position >= 0 for r in refs):
            raise SpanError("positions must be supplied for every chunk")
        if len({r.position for r in refs}) != len(refs):
            raise SpanError("duplicate logical positions")
        refs.sort(key=lambda r: r.position)
    candidates = []
    for ref in refs:
        matches = occurrences(text, ref.text)
        if ref.start is not None:
            if type(ref.start) is not int or ref.start < 0:
                raise SpanError("invalid explicit start")
            matches = [span for span in matches if span[0] == ref.start]
        if not matches:
            raise SpanError("chunk is not a literal substring at its declared start")
        candidates.append(matches)
    # Dynamic programming counts paths capped at two; avoids combinatorial search.
    layers = [{span: (1, None) for span in candidates[0]}]
    for matches in candidates[1:]:
        layer = {}
        for span in matches:
            predecessors = [
                (previous, count)
                for previous, (count, _) in layers[-1].items()
                if previous[0] < span[0] and previous[1] < span[1]
            ]
            count = min(2, sum(count for _, count in predecessors))
            if count:
                layer[span] = (count, predecessors[0][0] if count == 1 else None)
        layers.append(layer)
    if sum(count for count, _ in layers[-1].values()) != 1:
        raise SpanError("chunk alignment missing or ambiguous; supply exact context")
    span = next(iter(layers[-1]))
    result = [span]
    for layer in reversed(layers[1:]):
        span = layer[span][1]
        result.append(span)
    return list(reversed(result))


def covered_length(anchor, spans):
    """Length of anchor intersected with interval union; no aggregate metric."""

    def valid(span):
        return (
            len(span) == 2
            and all(type(n) is int for n in span)
            and 0 <= span[0] <= span[1]
        )

    if not valid(anchor):
        raise SpanError("invalid anchor interval")
    intervals = []
    for span in spans:
        if not valid(span):
            raise SpanError("invalid chunk interval")
        start, end = max(anchor[0], span[0]), min(anchor[1], span[1])
        if start < end:
            intervals.append((start, end))
    total, previous_end = 0, anchor[0]
    for start, end in sorted(intervals):
        total += max(0, end - max(start, previous_end))
        previous_end = max(previous_end, end)
    return total
