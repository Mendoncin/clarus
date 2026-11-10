"""External durable intent fence. No DB flag can replace this evidence.

Provision the append-only journal outside database restore boundaries. A claim
is fsynced BEFORE any draw; even a rolled-back attempt permanently burns its key.
This deliberately sacrifices availability after an ambiguous attempt. The app
never truncates, rewrites, removes or administratively clears a claim.
"""

import json
import os
from contextlib import contextmanager
from uuid import uuid4

from django.conf import settings

SCHEMA = "clarus.release-journal.v1"


@contextmanager
def locked_journal():
    path = getattr(settings, "CLARUS_ANALYTICS_INTEGRITY_JOURNAL", "")
    expected = getattr(settings, "CLARUS_ANALYTICS_INTEGRITY_JOURNAL_ID", "")
    if not path or not expected:
        raise ValueError("External durable journal unavailable")
    descriptor = None
    locked = False
    try:
        # Never creates the trusted journal. Its header/identity are provisioned
        # by the future external authority. Append mode prevents overwrites.
        descriptor = os.open(
            path, os.O_RDWR | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
        )
        with os.fdopen(descriptor, "r+b", buffering=0) as stream:
            descriptor = None
            if os.name == "nt":
                import msvcrt

                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            locked = True
            try:
                stream.seek(0)
                raw = stream.read()
                if not raw.endswith(b"\n"):
                    raise ValueError
                lines = raw.splitlines()
                header = json.loads(lines[0])
                if header != {"schema": SCHEMA, "journal_id": expected}:
                    raise ValueError
                claims = [json.loads(line) for line in lines[1:]]
                yield stream, claims
            finally:
                if locked:
                    if os.name == "nt":
                        stream.seek(0)
                        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        raise ValueError(
            "External durable journal unavailable or inconsistent"
        ) from None
    finally:
        if descriptor is not None:
            os.close(descriptor)


def journal_findings(manifest, claims):
    keys = {
        (e["kind"], e["institution"], e["month"], e["family"])
        for e in manifest["entries"]
    }
    seen = set()
    for claim in claims:
        key = (claim["kind"], claim["institution"], claim["month"], claim["family"])
        if key in seen or key not in keys:
            return True
        seen.add(key)
    return False


def consume_intent(*, manifest, kind, institution_id, month, family):
    with locked_journal() as (stream, claims):
        if journal_findings(manifest, claims):
            raise ValueError(
                "External spent intent missing from ledger; publication fenced"
            )
        key = {
            "kind": kind,
            "institution": institution_id,
            "month": month.isoformat(),
            "family": family,
        }
        if any(all(claim.get(k) == v for k, v in key.items()) for claim in claims):
            raise ValueError("External intent already spent; never redraw")
        claim = {
            **key,
            "anchor_head": manifest["ledger_sha256"],
            "attempt": str(uuid4()),
        }
        raw = (json.dumps(claim, sort_keys=True) + "\n").encode()
        stream.seek(0, os.SEEK_END)
        if stream.write(raw) != len(raw):
            raise OSError("External intent write incomplete")
        os.fsync(stream.fileno())
