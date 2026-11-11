"""Strict public evidence grammar. Checksums do not authenticate an authority."""

import hashlib
import json
import re
from datetime import UTC, date, datetime
from uuid import UUID


class ExternalEvidenceError(ValueError):
    """Sanitized external integrity failure for operational classification."""


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf8")


def sha(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def strict_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate evidence field")
            result[key] = value
        return result

    def invalid(value):
        raise ValueError("Nonfinite evidence number")

    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)


def fields(value, names):
    if type(value) is not dict or set(value) != set(names.split()):
        raise ValueError("Invalid evidence fields")


def integer(value, minimum=1):
    if type(value) is not int or value < minimum:
        raise ValueError("Invalid evidence integer")


def hex_digest(value):
    if type(value) is not str or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise ValueError("Invalid evidence digest")


def uuid(value):
    if type(value) is not str or str(UUID(value)) != value or UUID(value).version != 4:
        raise ValueError("Invalid evidence UUID")


def month(value):
    if type(value) is not str:
        raise ValueError("Invalid evidence month")
    parsed = date.fromisoformat(value)
    if parsed.day != 1 or parsed.isoformat() != value:
        raise ValueError("Invalid evidence month")


def key(value):
    integer(value["institution"])
    month(value["month"])
    if (value["kind"] == "v4" and value["family"] == "v4") or (
        value["kind"] == "cohort" and value["family"] in ("H", "F", "T")
    ):
        return tuple(value[k] for k in ("kind", "institution", "month", "family"))
    raise ValueError("Invalid disclosure identity")


def entry(value):
    fields(value, "kind institution month family release_sha256 snapshots")
    identity = key(value)
    hex_digest(value["release_sha256"])
    if type(value["snapshots"]) is not list:
        raise ValueError("Invalid snapshot evidence")
    versions = set()
    for snapshot in value["snapshots"]:
        fields(
            snapshot,
            "definitions_version payload_sha256 published_at"
            + (" policy_version" if identity[0] == "v4" else ""),
        )
        integer(snapshot["definitions_version"])
        hex_digest(snapshot["payload_sha256"])
        stamp = snapshot["published_at"]
        if type(stamp) is not str:
            raise ValueError("Invalid snapshot timestamp")
        parsed = datetime.fromisoformat(stamp)
        if (
            parsed.tzinfo is None
            or parsed.astimezone(UTC).isoformat().replace("+00:00", "Z") != stamp
        ):
            raise ValueError("Noncanonical snapshot timestamp")
        if identity[0] == "v4" and (
            type(snapshot["policy_version"]) is not str
            or not 0 < len(snapshot["policy_version"]) <= 64
        ):
            raise ValueError("Invalid snapshot policy")
        if snapshot["definitions_version"] in versions:
            raise ValueError("Duplicate snapshot evidence")
        versions.add(snapshot["definitions_version"])
    return identity


def entries(values):
    if type(values) is not list:
        raise ValueError("Invalid manifest entries")
    result = {}
    for value in values:
        identity = entry(value)
        if identity in result:
            raise ValueError("Duplicate disclosure evidence")
        result[identity] = value
    return result
