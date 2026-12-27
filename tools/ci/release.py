#!/usr/bin/env python3
"""Build an unpublished operations release directly from a Git commit."""

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ops/deploy"))
from artifact import (  # noqa: E402
    CONTRACT,
    CONTRACT_SHA256,
    FORMAT,
    MEDIA_TYPE,
    MIGRATION,
    PATHS,
    describe,
    extract,
    hex_value,
    image_migrations,
    json_bytes,
    make_tar,
    oci_digest,
    read_release,
    require,
    sha,
    third_party,
    validate_manifest,
)

POLICIES = {
    "deploy/postgres/grants.sql": "ops/postgres/grants.sql",
    "deploy/postgres/defaults.sql": "ops/postgres/defaults.sql",
}
CONTRACT_PATH = "backend/tests/fixtures/bk024_capture_v7.json"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def build(commit, repository, image, version, created, destination):
    require(hex_value(commit, 40), "pass a full Git commit ID")
    require(
        git("cat-file", "-t", commit).strip() == b"commit",
        "release source must be a commit",
    )
    tree = git("rev-parse", commit + "^{tree}").decode().strip()
    require(
        oci_digest(image) and re.fullmatch(r"[a-z0-9./:_-]+", repository),
        "invalid OCI reference",
    )
    files, project_migrations = {}, {}
    for item in git("ls-tree", "-rz", commit).split(b"\0"):
        if not item:
            continue
        header, name = item.decode().split("\t", 1)
        mode, kind, object_id = header.split()
        if name.startswith("ops/") or name in POLICIES:
            path = POLICIES.get(name, name)
            require(
                kind == "blob" and mode in {"100644", "100755"},
                "unsupported operational Git entry",
            )
            require(path in PATHS and path not in files, "unexpected Git release path")
            files[path] = (int(mode[-3:], 8), git("cat-file", "blob", object_id))
        if MIGRATION.fullmatch(name):
            require(kind == "blob" and mode == "100644", "invalid migration entry")
            module = name.removeprefix("backend/").removesuffix(".py").replace("/", ".")
            project_migrations[module] = sha(git("cat-file", "blob", object_id))
    contract = git("show", f"{commit}:{CONTRACT_PATH}")
    require(
        sha(contract.replace(b"\r\n", b"\n")) == CONTRACT_SHA256,
        "candidate contract changed",
    )
    import json

    for name, expected in json.loads(contract)["files"].items():
        source = git("show", f"{commit}:{name}").replace(b"\r\n", b"\n")
        require(sha(source) == expected, "protected source changed")
    identity = {
        "commit": commit,
        "tree": tree,
        "version": version,
        "created": created,
        "image": image,
    }
    migrations = image_migrations(
        lambda *args: subprocess.check_output(args), repository + "@" + image, identity
    )
    require(
        {
            entry["module"]: entry["sha256"]
            for entry in migrations.values()
            if entry["module"].startswith("apps.")
        }
        == project_migrations,
        "image project migrations differ from the committed sources",
    )
    return write_release(files, migrations, identity, destination)


def write_release(files, migrations, identity, destination):
    bundle = make_tar(files)
    manifest = {
        "format": FORMAT,
        **identity,
        "contract": {"version": CONTRACT, "sha256": CONTRACT_SHA256},
        "bundle": {
            "media_type": MEDIA_TYPE,
            "sha256": sha(bundle),
            "size": len(bundle),
            "files": describe(files),
        },
        "migrations": migrations,
        "third_party": third_party(files["ops/compose.yaml"][1]),
    }
    raw = json_bytes(manifest)
    reference = sha(raw)
    validate_manifest(raw, reference)
    destination.mkdir(mode=0o700)
    (destination / "operations.tar").write_bytes(bundle)
    (destination / "manifest.json").write_bytes(raw)
    return reference


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("build")
    for key in ("commit", "repository", "image", "version", "created"):
        create.add_argument("--" + key, required=True)
    create.add_argument("destination", type=Path)
    verify = commands.add_parser("verify")
    verify.add_argument("release", type=Path)
    verify.add_argument("--manifest-sha256", required=True)
    verify.add_argument("--extract", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "build":
            print(
                build(
                    args.commit,
                    args.repository,
                    args.image,
                    args.version,
                    args.created,
                    args.destination,
                )
            )
        else:
            _, files = read_release(args.release, args.manifest_sha256)
            if args.extract:
                extract(files, args.extract)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Release refused: {error}\n")


if __name__ == "__main__":
    main()
