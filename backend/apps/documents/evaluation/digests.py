"""Portable SHA-256 identities. Array order is significant; object order is not."""

import hashlib
import json


def canonical_bytes(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def content_digest(value, excluded_field):
    """Exclude only the named top-level field, never nested content/digests."""
    return sha256(
        canonical_bytes({k: v for k, v in value.items() if k != excluded_field})
    )


def case_digest(case):
    return content_digest(case, "case_digest")


def dataset_digest(dataset):
    return content_digest(dataset, "dataset_digest")


def corpus_digest(manifest):
    return content_digest(manifest, "corpus_digest")
