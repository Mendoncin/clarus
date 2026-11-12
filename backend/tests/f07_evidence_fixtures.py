"""Simulated provisioning authority, separate from all disposable DB restores.

Called explicitly ONCE for the initial base, never to authorize a restored DB.
The files are mutable test artifacts, not physically immutable trusted storage.
"""

import hashlib
from uuid import uuid4

from apps.institutions import external_evidence as evidence
from apps.institutions.ledger_integrity import build_manifest
from apps.institutions.publication_journal import POSITION_SCHEMA, SCHEMA_V2


def provision(tmp_path, settings, *, legacy_raw=None):
    assert not any(
        (tmp_path / name).exists()
        for name in ("base.json", "journal.jsonl", "position.jsonl")
    )
    journal_id, installation_id = str(uuid4()), str(uuid4())
    settings.CLARUS_ANALYTICS_INTEGRITY_JOURNAL_ID = journal_id
    settings.CLARUS_ANALYTICS_INTEGRITY_INSTALLATION_ID = installation_id
    anchor = build_manifest()
    raw = evidence.canonical(anchor)
    anchor_path = tmp_path / "base.json"
    anchor_path.write_bytes(raw)
    pin = hashlib.sha256(raw).hexdigest()
    header = {
        "schema": SCHEMA_V2,
        "journal_id": journal_id,
        "installation_id": installation_id,
        "base_sha256": pin,
        "base_head": anchor["ledger_sha256"],
        "legacy_sha256": hashlib.sha256(legacy_raw).hexdigest() if legacy_raw else None,
        "legacy_claims": [evidence.strict_json(x) for x in legacy_raw.splitlines()[1:]]
        if legacy_raw
        else [],
    }
    journal_path = tmp_path / "journal.jsonl"
    journal_path.write_bytes(evidence.canonical(header) + b"\n")
    position_path = tmp_path / "position.jsonl"
    position_path.write_bytes(
        evidence.canonical(
            {
                "schema": POSITION_SCHEMA,
                "installation_id": installation_id,
                "journal_id": journal_id,
                "header_sha256": evidence.sha(header),
            }
        )
        + b"\n"
    )
    values = {
        "ANCHOR": str(anchor_path),
        "ANCHOR_SHA256": pin,
        "JOURNAL": str(journal_path),
        "POSITION": str(position_path),
        "JOURNAL_ID": journal_id,
        "INSTALLATION_ID": installation_id,
    }
    for suffix, value in values.items():
        setattr(settings, "CLARUS_ANALYTICS_INTEGRITY_" + suffix, value)
    return values
