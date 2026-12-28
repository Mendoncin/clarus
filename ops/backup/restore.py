#!/usr/bin/env python3
"""Read a generation independently and qualify a coordinated disposable restore."""

import argparse
import json
import re
import sys
from urllib.parse import urlsplit

sys.dont_write_bytecode = True

from documents import (  # noqa: E402
    ENVIRONMENTS,
    FORMAT,
    MAX_DOCUMENT,
    MAX_INVENTORY,
    PREFIX,
    checked_put,
    digest,
    inventory,
    read,
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def generation(reader, environment, recovery, generation_id):
    require(
        environment in ENVIRONMENTS and re.fullmatch(r"[0-9a-f]{32}", generation_id),
        "invalid generation reference",
    )
    root = f"documents/{environment}/{generation_id}/"
    completed = json.loads(read(reader, recovery, root + "completed.json", 4096)[0])
    raw = read(reader, recovery, root + "inventory.json", MAX_INVENTORY)[0]
    manifest = json.loads(raw)
    started = json.loads(read(reader, recovery, root + "started.json", 4096)[0])
    require(
        started["format"] == FORMAT
        and started["environment"] == environment
        and started["generation"] == generation_id
        and started["recovery"] == recovery
        and started["source"] != recovery
        and all(
            completed[key] == manifest[key] == value for key, value in started.items()
        )
        and completed["inventory_sha256"] == digest(raw)
        and completed["object_count"] == len(manifest["objects"]),
        "incoherent backup generation",
    )
    objects = {}
    for entry in manifest["objects"]:
        key = entry["key"]
        require(
            key.startswith(PREFIX)
            and key not in objects
            and entry["object"] == root + "objects/" + digest(key.encode())
            and type(entry["size"]) is int
            and 0 <= entry["size"] <= MAX_DOCUMENT
            and re.fullmatch(r"[a-f0-9]{64}", entry["sha256"]),
            "invalid recovery inventory entry",
        )
        objects[key] = entry
    return started, completed, objects


def restore_objects(
    reader,
    writer,
    recovery,
    destination,
    generation_info,
    *,
    isolated_source_name=False,
):
    started, _, objects = generation_info
    require(
        destination != recovery
        and (destination != started["source"] or isolated_source_name),
        "require separate restore bucket",
    )
    require(not inventory(writer, destination), "restore prefix must be empty")
    for entry in objects.values():
        raw, result = read(reader, recovery, entry["object"], entry["size"])
        require(
            len(raw) == entry["size"]
            and digest(raw) == entry["sha256"]
            and result.get("Metadata", {}) == entry["metadata"]
            and result.get("ContentType", "application/octet-stream")
            == entry["content_type"],
            "recovery object integrity mismatch",
        )
        checked_put(
            writer,
            destination,
            entry["key"],
            raw,
            Metadata=entry["metadata"],
            ContentType=entry["content_type"],
        )
        restored, headers = read(writer, destination, entry["key"], entry["size"])
        require(
            digest(restored) == entry["sha256"]
            and headers.get("Metadata", {}) == entry["metadata"],
            "restored object integrity mismatch",
        )


def qualify(point, restored, generation_info, verify_page):
    """Compare same-point bindings and run the application's full cursor traversal."""
    started, completed, objects = generation_info
    require(
        all(
            point[key] == restored[key]
            for key in (
                "environment",
                "database",
                "point",
                "dump_sha256",
                "release",
                "migrations",
                "bindings",
            )
        )
        and point["environment"] == started["environment"]
        and point["source"] == started["source"]
        and point["inventory_sha256"] == completed["inventory_sha256"]
        and point["generation"] == started["generation"],
        "database point, release or document generation differs",
    )
    bindings = point["bindings"]
    for binding in bindings:
        entry = objects.get(binding["key"])
        require(
            entry
            and entry["sha256"] == binding["sha256"]
            and entry["size"] == binding["size"]
            and all(
                entry["metadata"].get(k) == v for k, v in binding["metadata"].items()
            ),
            "persisted document binding is incompatible with backup",
        )
    cursor = verified = 0
    while True:
        page = verify_page(cursor)
        require(
            all(page[k] == 0 for k in ("missing", "divergent", "unavailable"))
            and type(page["verified"]) is int
            and page["verified"] >= 0
            and type(page["next_after"]) is int
            and type(page["complete"]) is bool,
            "document verification failed",
        )
        verified += page["verified"]
        require(
            verified <= len(bindings), "verification count exceeds restored bindings"
        )
        if page["complete"]:
            break
        require(
            page["next_after"] > cursor and page["verified"] > 0,
            "verification cursor stalled",
        )
        cursor = page["next_after"]
    require(verified == len(bindings), "not all restored bindings were verified")
    return {
        "result": "qualified-local",
        "documents_verified": verified,
        "objects_verified": len(objects),
    }


def main():
    import boto3
    from botocore.exceptions import BotoCoreError, ClientError

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--environment", choices=sorted(ENVIRONMENTS), required=True)
    parser.add_argument("--recovery", required=True)
    parser.add_argument("--destination", required=True)
    parser.add_argument("--generation", required=True)
    args = parser.parse_args()
    endpoint = urlsplit(args.endpoint)
    if (
        endpoint.scheme not in {"http", "https"}
        or endpoint.hostname not in {"127.0.0.1", "::1"}
        or not endpoint.port
        or endpoint.username
        or endpoint.path not in {"", "/"}
        or endpoint.query
        or endpoint.fragment
    ):
        parser.error("use an explicit loopback S3 simulation")
    try:
        client = boto3.client(
            "s3",
            endpoint_url=args.endpoint,
            aws_access_key_id="synthetic",
            aws_secret_access_key="synthetic",
            region_name="us-east-1",
        )
        info = generation(client, args.environment, args.recovery, args.generation)
        restore_objects(client, client, args.recovery, args.destination, info)
    except (ValueError, OSError, KeyError, TypeError, BotoCoreError, ClientError):
        parser.exit(1, "Disposable document restore refused.\n")
    print("Restored document bytes and metadata verified")


if __name__ == "__main__":
    main()
