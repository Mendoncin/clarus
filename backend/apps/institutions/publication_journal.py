"""Versioned local adapter for independently retained publication evidence.

The journal and latest-position witness MUST have rollback-independent retention.
Local files exercise the protocol; flock/fsync/hashes do not provide WORM,
origin authentication, exclusive failover or protection from a privileged owner.
Never creates, truncates, bootstraps or repairs trusted files. An uncertain append
fences subsequent operations until independent technical revalidation.
"""

import os
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import uuid4

from django.conf import settings

from . import external_evidence as evidence

SCHEMA = "clarus.release-journal.v1"
SCHEMA_V2 = "clarus.release-journal.v2"
POSITION_SCHEMA = "clarus.release-position.v1"
KEY_FIELDS = "kind institution month family"
CLAIM_FIELDS = KEY_FIELDS + " anchor_head attempt"
HEADER_FIELDS = "schema installation_id journal_id base_sha256 base_head legacy_sha256 legacy_claims"
EVENT_FIELDS = "seq previous event_id attempt type sha256"


@contextmanager
def _locked_file(path):
    if not path:
        raise evidence.ExternalEvidenceError("External evidence unavailable")
    descriptor = None
    try:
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
            try:
                yield stream
            finally:
                if os.name == "nt":
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    except (OSError, ValueError, KeyError, IndexError, TypeError, OverflowError):
        raise evidence.ExternalEvidenceError(
            "External evidence unavailable or inconsistent"
        ) from None
    finally:
        if descriptor is not None:
            os.close(descriptor)


def _read(stream):
    stream.seek(0)
    raw = stream.read()
    if not raw.endswith(b"\n"):
        raise ValueError("Incomplete external evidence")
    lines = [evidence.strict_json(line) for line in raw.splitlines()]
    if not lines:
        raise ValueError("Missing external evidence header")
    return lines


def validate_claims(claims):
    if type(claims) is not list:
        raise ValueError("Invalid legacy claims")
    keys, attempts = set(), set()
    for claim in claims:
        evidence.fields(claim, CLAIM_FIELDS)
        key = evidence.key(claim)
        evidence.hex_digest(claim["anchor_head"])
        evidence.uuid(claim["attempt"])
        if key in keys or claim["attempt"] in attempts:
            raise ValueError("Duplicate legacy claim")
        keys.add(key)
        attempts.add(claim["attempt"])


@contextmanager
def locked_journal():
    """Legacy diagnostic reader; v1 is never a new-draw authorization."""
    path = getattr(settings, "CLARUS_ANALYTICS_INTEGRITY_JOURNAL", "")
    expected = getattr(settings, "CLARUS_ANALYTICS_INTEGRITY_JOURNAL_ID", "")
    with _locked_file(path) as stream:
        header, *claims = _read(stream)
        if not expected or header != {"schema": SCHEMA, "journal_id": expected}:
            raise ValueError("Legacy journal identity mismatch")
        validate_claims(claims)
        yield stream, claims


def journal_findings(manifest, claims):
    """Legacy claims attest possible spend, never content or fresh continuity."""
    validate_claims(claims)
    return bool(
        {evidence.key(claim) for claim in claims}
        - set(evidence.entries(manifest["entries"]))
    )


def _accounting(event):
    """Validate original public cost/coverage; never infer it from current config."""
    from .cohort_privacy import profile_from_dict as cohort_profile
    from .privacy import profile_from_dict as old_profile

    key = evidence.key(event)
    profile = (
        cohort_profile(event["profile"], historical=True)
        if key[0] == "cohort"
        else old_profile(event["profile"])
    )
    cost = profile.cost(key[3]) if key[0] == "cohort" else profile.release_ratio
    coverage = (
        {"start": key[2], "end": key[2], "partition": profile.as_dict()["partition"]}
        if key[0] == "cohort"
        else "universal"
    )
    if (
        event["profile"] != profile.as_dict()
        or event["charge_ratio"] != str(cost)
        or event["coverage"] != coverage
        or (key[0] == "cohort" and profile.observation_days != 7)
        or (key[0] == "cohort" and key[2] < profile.effective_from)
    ):
        raise ValueError("Invalid external accounting evidence")


@dataclass
class Journal:
    stream: object
    position: object
    header: dict
    events: list
    intents: dict
    results: dict

    @property
    def latest(self):
        return self.events[-1]["sha256"] if self.events else evidence.sha(self.header)

    def append(self, value):
        event = {
            **value,
            "seq": len(self.events) + 1,
            "previous": self.latest,
            "event_id": str(uuid4()),
        }
        event["sha256"] = evidence.sha(event)
        # Two external effects, NOT an atomic distributed transaction. Failure
        # between them leaves an inconsistency, forbidding any subsequent draw.
        _append(self.stream, event)
        _append(
            self.position,
            {"seq": event["seq"], "event_sha256": event["sha256"]},
        )
        self.events.append(event)
        return event


def _append(stream, value):
    raw = evidence.canonical(value) + b"\n"
    stream.seek(0, os.SEEK_END)
    if stream.write(raw) != len(raw):
        raise ValueError("External evidence append incomplete")
    os.fsync(stream.fileno())


@contextmanager
def locked_evidence(anchor):
    """Consistent latest read under the same lock as append; no DB writes.

    Position is a required independently retained witness, not a minimum that
    can be reset by the app. Both exact tails must agree; no partial-prefix use.
    """
    path = getattr(settings, "CLARUS_ANALYTICS_INTEGRITY_JOURNAL", "")
    position_path = getattr(settings, "CLARUS_ANALYTICS_INTEGRITY_POSITION", "")
    with _locked_file(path) as stream:
        header, *events = _read(stream)
        evidence.fields(header, HEADER_FIELDS)
        for name in ("journal_id", "installation_id"):
            evidence.uuid(header[name])
            if header[name] != getattr(
                settings, "CLARUS_ANALYTICS_INTEGRITY_" + name.upper(), ""
            ):
                raise ValueError("External evidence identity mismatch")
        if (
            header["schema"] != SCHEMA_V2
            or header["journal_id"] != anchor["journal_id"]
            or header["base_sha256"]
            != settings.CLARUS_ANALYTICS_INTEGRITY_ANCHOR_SHA256
            or header["base_head"] != anchor["ledger_sha256"]
        ):
            raise ValueError("External evidence base mismatch; migration required")
        evidence.hex_digest(header["base_sha256"])
        evidence.hex_digest(header["base_head"])
        validate_claims(header["legacy_claims"])
        if header["legacy_sha256"] is None:
            if header["legacy_claims"]:
                raise ValueError("Legacy evidence binding missing")
        else:
            evidence.hex_digest(header["legacy_sha256"])
        with _locked_file(position_path) as position:
            pos_header, *receipts = _read(position)
            expected_header = {
                "schema": POSITION_SCHEMA,
                "installation_id": header["installation_id"],
                "journal_id": header["journal_id"],
                "header_sha256": evidence.sha(header),
            }
            if pos_header != expected_header:
                raise ValueError("External position identity mismatch")
            if len(events) != len(receipts):
                raise ValueError("External position incomplete or rolled back")
            previous = evidence.sha(header)
            base_keys = set(evidence.entries(anchor["entries"]))
            legacy_keys = {evidence.key(c) for c in header["legacy_claims"]}
            intents, results, event_ids, attempts = {}, {}, set(), set()
            for sequence, (event, receipt) in enumerate(zip(events, receipts), 1):
                event_type = event.get("type") if type(event) is dict else None
                extra = (
                    KEY_FIELDS + " profile charge_ratio coverage"
                    if event_type == "intent"
                    else "entry"
                    if event_type == "result"
                    else ""
                )
                evidence.fields(event, EVENT_FIELDS + " " + extra)
                evidence.integer(event["seq"])
                evidence.uuid(event["event_id"])
                evidence.uuid(event["attempt"])
                evidence.hex_digest(event["previous"])
                evidence.hex_digest(event["sha256"])
                if (
                    event_type not in {"intent", "result"}
                    or event["seq"] != sequence
                    or event["previous"] != previous
                    or event["event_id"] in event_ids
                    or event["sha256"]
                    != evidence.sha({k: v for k, v in event.items() if k != "sha256"})
                ):
                    raise ValueError("External event continuity invalid")
                evidence.fields(receipt, "seq event_sha256")
                evidence.integer(receipt["seq"])
                evidence.hex_digest(receipt["event_sha256"])
                if receipt != {"seq": sequence, "event_sha256": event["sha256"]}:
                    raise ValueError("External latest position mismatch")
                if event_type == "intent":
                    key = evidence.key(event)
                    _accounting(event)
                    if (
                        key in base_keys | legacy_keys | set(intents)
                        or event["attempt"] in attempts
                    ):
                        raise ValueError("External disclosure already consumed")
                    intents[key] = event
                    attempts.add(event["attempt"])
                else:
                    key = evidence.entry(event["entry"])
                    if (
                        key not in intents
                        or key in results
                        or intents[key]["attempt"] != event["attempt"]
                        or len(event["entry"]["snapshots"]) != 1
                    ):
                        raise ValueError("Invalid external result transition")
                    results[key] = event["entry"]
                previous = event["sha256"]
                event_ids.add(event["event_id"])
            yield Journal(stream, position, header, events, intents, results)


def external_view(manifest, anchor, journal):
    """Global continuity first, then conservative institutional quarantine.

    Every expected disclosure remains represented externally even if absent in
    PostgreSQL. Missing evidence never refunds it. No numeric synthetic release
    or budget reservation is manufactured; the entire tenant is held instead.
    """
    current = evidence.entries(manifest["entries"])
    expected = evidence.entries(anchor["entries"]) | journal.results
    pending = set(journal.intents) - set(journal.results)
    quarantined = {key[1] for key in pending}
    for claim in journal.header["legacy_claims"]:
        key = evidence.key(claim)
        if key not in expected:
            quarantined.add(key[1])
    for key, original in expected.items():
        row = current.get(key)
        if row is None:
            quarantined.add(key[1])
        elif row["release_sha256"] != original["release_sha256"]:
            raise ValueError("External release content mismatch")
    for key in current:
        if key not in expected:
            if key in pending:
                quarantined.add(key[1])
            else:
                raise ValueError("Local release lacks external provenance")
    snapshot_findings = {}
    for key in current.keys() & expected.keys():
        if current[key]["snapshots"] != expected[key]["snapshots"]:
            code = (
                "external_snapshot_missing"
                if not current[key]["snapshots"] and expected[key]["snapshots"]
                else "external_snapshot_mismatch"
            )
            snapshot_findings[key] = code
    return expected, quarantined, snapshot_findings


def consume_intent(*, manifest, anchor, kind, institution_id, month, family, profile):
    with locked_evidence(anchor) as journal:
        _, quarantined, snapshots = external_view(manifest, anchor, journal)
        if institution_id in quarantined or any(
            k[1] == institution_id for k in snapshots
        ):
            raise ValueError("Institution evidence quarantined; no new draw")
        value = {
            "type": "intent",
            "attempt": str(uuid4()),
            "kind": kind,
            "institution": institution_id,
            "month": month.isoformat(),
            "family": family,
            "profile": profile.as_dict(),
            "charge_ratio": str(
                profile.cost(family) if kind == "cohort" else profile.release_ratio
            ),
            "coverage": {
                "start": month.isoformat(),
                "end": month.isoformat(),
                "partition": profile.as_dict()["partition"],
            }
            if kind == "cohort"
            else "universal",
        }
        _accounting(value)
        key = evidence.key(value)
        if (
            key in evidence.entries(anchor["entries"])
            or key in journal.intents
            or any(evidence.key(c) == key for c in journal.header["legacy_claims"])
        ):
            raise ValueError("External intent already spent; never redraw")
        journal.append(value)
        return value["attempt"]


def inspect_evidence(manifest, anchor):
    """Explicit legacy diagnostic mode; publication never calls this fallback."""
    path = getattr(settings, "CLARUS_ANALYTICS_INTEGRITY_JOURNAL", "")
    with _locked_file(path) as stream:
        header, *claims = _read(stream)
        if type(header) is dict and header.get("schema") == SCHEMA:
            if header != {"schema": SCHEMA, "journal_id": anchor["journal_id"]}:
                raise ValueError("External legacy identity mismatch")
            validate_claims(claims)
            if manifest["ledger_sha256"] != anchor["ledger_sha256"]:
                raise ValueError("External legacy head mismatch")
            expected = evidence.entries(anchor["entries"])
            quarantined = {
                evidence.key(c)[1] for c in claims if evidence.key(c) not in expected
            }
            snapshots = {
                evidence.key(row): "external_snapshot_missing"
                if not row["snapshots"]
                else "external_snapshot_mismatch"
                for row in manifest["entries"]
                if row["snapshots"] != expected[evidence.key(row)]["snapshots"]
            }
            return expected, quarantined, snapshots, "legacy_unattested"
    with locked_evidence(anchor) as journal:
        return (*external_view(manifest, anchor, journal), "v2_position_compared")


def record_result(*, attempt, manifest, anchor, profile, charge_ratio):
    """Durable prepared content BEFORE commit; never claims commit occurred."""
    with locked_evidence(anchor) as journal:
        intent = next(
            (v for v in journal.intents.values() if v["attempt"] == attempt), None
        )
        if intent is None:
            raise ValueError("External intent unavailable")
        if intent["profile"] != profile or intent["charge_ratio"] != charge_ratio:
            raise ValueError("Prepared result accounting mismatch")
        key = evidence.key(intent)
        row = evidence.entries(manifest["entries"]).get(key)
        if row is None or len(row["snapshots"]) != 1:
            raise ValueError("Prepared result incomplete")
        if key in journal.results:
            if journal.results[key] != row:
                raise ValueError("External result already fixed")
            return
        # This function is reached only by the writer holding ledger_lock.
        journal.append({"type": "result", "attempt": attempt, "entry": row})
