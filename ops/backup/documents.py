#!/usr/bin/env python3
"""Copy private document generations using a write-only recovery identity."""

import argparse
import base64
import fcntl
import hashlib
import json
import os
import re
import tempfile
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

PREFIX = "d/s3/"
FORMAT = "clarus.document-backup/1"
MAX_DOCUMENT = 20 * 1024 * 1024
MAX_INVENTORY = 64 * 1024 * 1024
ENVIRONMENTS = {"staging", "production"}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, path)
            directory = os.open(path.parent, os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            temporary.unlink(missing_ok=True)


def inventory(client, bucket):
    objects = {}
    for page in client.get_paginator("list_objects_v2").paginate(
        Bucket=bucket, Prefix=PREFIX
    ):
        for item in page.get("Contents", ()):
            key = item["Key"]
            if key in objects or not 0 <= item["Size"] <= MAX_DOCUMENT:
                raise ValueError("invalid source inventory")
            objects[key] = (
                item["ETag"],
                item["Size"],
                item["LastModified"].isoformat(),
            )
    return objects


def checked_put(client, bucket, key, data, **headers):
    checksum = base64.b64encode(hashlib.sha256(data).digest()).decode("ascii")
    result = client.put_object(
        Bucket=bucket,
        Key=key,
        Body=data,
        IfNoneMatch="*",
        ChecksumAlgorithm="SHA256",
        ChecksumSHA256=checksum,
        **headers,
    )
    if result.get("ChecksumSHA256") != checksum:
        raise ValueError("missing or different upload checksum")


def read(client, bucket, key, limit, **conditions):
    result = client.get_object(Bucket=bucket, Key=key, **conditions)
    with closing(result["Body"]) as body:
        data = body.read(limit + 1)
        if len(data) > limit or len(data) != result["ContentLength"]:
            raise ValueError("invalid object size")
    return data, result


def copy(client, environment, source, recovery, state):
    if (
        environment not in ENVIRONMENTS
        or not source
        or not recovery
        or source == recovery
    ):
        raise ValueError("invalid backup identity")
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (state / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return copy_generation(client, environment, source, recovery, state)


def copy_generation(client, environment, source, recovery, state):
    generation = uuid.uuid4().hex
    root = f"documents/{environment}/{generation}/"
    header = {
        "format": FORMAT,
        "environment": environment,
        "source": source,
        "recovery": recovery,
        "generation": generation,
        "started_at": now(),
    }
    directory = state / generation
    directory.mkdir(mode=0o700)
    started = encode(header)
    atomic_write(directory / "started.json", started)
    checked_put(client, recovery, root + "started.json", started)

    listed = inventory(client, source)
    atomic_write(directory / "source.json", encode(listed))
    objects = []
    for key, (etag, size, modified) in sorted(listed.items()):
        data, result = read(client, source, key, size, IfMatch=etag)
        if (
            len(data) != size
            or result["ETag"] != etag
            or result["LastModified"].isoformat() != modified
        ):
            raise ValueError("source changed during copy")
        metadata = result.get("Metadata", {})
        content_sha256 = digest(data)
        if (
            not re.fullmatch(r"[0-9a-f]{32}", metadata.get("clarus-owner", ""))
            or metadata.get("clarus-sha256") != content_sha256
        ):
            raise ValueError("document source metadata or digest mismatch")
        content_type = result.get("ContentType", "application/octet-stream")
        destination = root + "objects/" + digest(key.encode())
        checked_put(
            client,
            recovery,
            destination,
            data,
            Metadata=metadata,
            ContentType=content_type,
        )
        objects.append(
            dict(
                key=key,
                object=destination,
                size=size,
                sha256=content_sha256,
                metadata=metadata,
                content_type=content_type,
                etag=etag,
                modified=modified,
            )
        )
        with (directory / "acknowledged.jsonl").open("ab") as progress:
            progress.write(encode(objects[-1]))
            progress.flush()
            os.fsync(progress.fileno())
    if inventory(client, source) != listed:
        raise ValueError("source inventory changed during copy")
    manifest = {**header, "objects": objects}
    raw = encode(manifest)
    if len(raw) > MAX_INVENTORY:
        raise ValueError("generation exceeds supported inventory size")
    atomic_write(directory / "inventory.json", raw)
    checked_put(client, recovery, root + "inventory.json", raw)
    completion = {
        **header,
        "completed_at": now(),
        "inventory_sha256": digest(raw),
        "object_count": len(objects),
    }
    finished = encode(completion)
    checked_put(client, recovery, root + "completed.json", finished)
    atomic_write(directory / "completed.json", finished)
    atomic_write(state / "last-completed.json", finished)
    return completion


def main():
    import boto3
    from botocore.exceptions import BotoCoreError, ClientError

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        # Require an explicitly configured executor role session. The service
        # disables IMDS. Trust policies, not this client, enforce AWS permissions.
        profile = os.environ["CLARUS_BACKUP_PROFILE"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", profile):
            raise ValueError("invalid backup profile")
        environment = os.environ["CLARUS_ENV"]
        source = os.environ["CLARUS_DOCUMENTS_BUCKET"]
        recovery = os.environ["CLARUS_RECOVERY_BUCKET"]
        if (
            environment not in ENVIRONMENTS
            or not re.fullmatch(rf"clarus-{environment}-[a-z0-9-]+-documents", source)
            or recovery != source.removesuffix("-documents") + "-recovery"
        ):
            raise ValueError("backup buckets do not match the environment")
        session = boto3.Session(profile_name=profile)
        copy(session.client("s3"), environment, source, recovery, args.state)
    except (BotoCoreError, ClientError, OSError, ValueError, KeyError):
        parser.exit(1, "Document backup failed. Check private executor evidence.\n")
    print("Document backup completed")


if __name__ == "__main__":
    main()
