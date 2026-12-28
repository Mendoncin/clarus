"""Read and validate the release manifest and deterministic operational tar."""

import hashlib
import io
import json
import os
import re
import tarfile
from pathlib import Path

FORMAT = "clarus.release/2"
MEDIA_TYPE = "application/vnd.clarus.operations.v1.tar"
CONTRACT = "clarus.capture-source/bk-024/7"
CONTRACT_SHA256 = "565adb78a2d5da8eabacecae8d47373c210b3f468a9306101fff33b1f2744eab"
MAX_BUNDLE = 8 * 1024 * 1024

# Release changes to the operational surface require review of this list.
PATHS = frozenset(
    """
    ops/README.md
    ops/backup/README.md ops/backup/documents.py ops/backup/restore.py
    ops/caddy/Caddyfile ops/caddy/lab-tls.conf ops/compose.yaml
    ops/deploy/README.md ops/deploy/artifact.py ops/deploy/deployment.py ops/deploy/host.py
    ops/diagnose ops/postgres/bootstrap ops/postgres/bootstrap.sql
    ops/postgres/defaults.sql ops/postgres/grants.sql
    ops/secrets/distribute.py ops/secrets/maintenance.py ops/secrets/owner.py ops/secrets/read.py
    ops/systemd/check-phase ops/systemd/clarus-stack.service ops/systemd/prepare ops/systemd/stack
    ops/systemd/compose-version
    ops/timers/README.md ops/timers/run
    ops/timers/clarus-document-backup.service ops/timers/clarus-document-backup.timer
    ops/timers/clarus-analytics-cleanup.service ops/timers/clarus-analytics-cleanup.timer
    ops/timers/clarus-prepare-retention.service ops/timers/clarus-prepare-retention.timer
    ops/timers/clarus-sessions.service ops/timers/clarus-sessions.timer
    ops/timers/90-clarus-disabled.preset
    ops/valkey/prepare.py ops/valkey/valkey.conf
    """.split()
)
EXECUTABLE = frozenset(
    """
    ops/backup/documents.py ops/backup/restore.py ops/deploy/deployment.py ops/diagnose
    ops/postgres/bootstrap ops/systemd/check-phase ops/systemd/compose-version
    ops/systemd/prepare ops/systemd/stack ops/timers/run
    """.split()
)
MIGRATION = re.compile(
    r"backend/apps/([a-z][a-z0-9_]*)/migrations/(\d{4}_[a-z0-9_]+)\.py"
)
MIGRATION_NAME = re.compile(r"[a-z][a-z0-9_]*\.\d{4}_[a-z0-9_]+")
MODULE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+")
MIGRATION_PROBE = """
import hashlib, importlib.util, json, os
from pathlib import Path
os.environ.update(
    CLARUS_PROCESS_ROLE="migrate",
    DJANGO_SETTINGS_MODULE="config.settings.production",
    DJANGO_SECRET_KEY="isolated-migration-inventory",
    DB_NAME="inventory", DB_USER="inventory", DB_PASSWORD="inventory",
    DB_HOST="inventory.invalid", DB_PORT="5432",
)
import django
django.setup()
from django.db.migrations.loader import MigrationLoader
inventory = {}
for (app, name), migration in MigrationLoader(None).disk_migrations.items():
    module = migration.__class__.__module__
    source = Path(importlib.util.find_spec(module).origin)
    if source.suffix != ".py":
        raise ValueError("migration source is unavailable")
    inventory[f"{app}.{name}"] = {
        "module": module, "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    }
print(json.dumps(inventory, sort_keys=True))
"""


def image_migrations(run, reference, manifest):
    digest, labels = map(
        load_json,
        run(
            "docker",
            "image",
            "inspect",
            "--format",
            "{{json .RepoDigests}}\n{{json .Config.Labels}}",
            reference,
        ).splitlines(),
    )
    require(reference in (digest or []), "local OCI manifest digest differs")
    require(
        isinstance(labels, dict)
        and all(
            labels.get(label) == value
            for label, value in {
                "org.opencontainers.image.revision": manifest["commit"],
                "org.opencontainers.image.version": manifest["version"],
                "org.opencontainers.image.created": manifest["created"],
                "org.clarus.capture-contract": CONTRACT,
            }.items()
        ),
        "release and OCI labels differ",
    )
    return load_json(
        run(
            "docker",
            "run",
            "--rm",
            "--pull",
            "never",
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--entrypoint",
            "python",
            reference,
            "-B",
            "-c",
            MIGRATION_PROBE,
        )
    )


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def hex_value(value, digits=64):
    return (
        isinstance(value, str)
        and re.fullmatch(rf"[0-9a-f]{{{digits}}}", value) is not None
    )


def oci_digest(value):
    return (
        isinstance(value, str) and value.startswith("sha256:") and hex_value(value[7:])
    )


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def unique_map(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON field")
    return result


def load_json(raw):
    return json.loads(raw, object_pairs_hook=unique_map)


def third_party(compose):
    images = [
        line.strip().strip('"').strip("'")
        for line in re.findall(r"^\s+image:\s*(.+)$", compose.decode(), re.M)
        if not line.startswith('"${APP_REPOSITORY:')
    ]
    require(
        len(images) == len(set(images)) == 3
        and all(
            re.fullmatch(r"[a-z0-9./:_-]+@sha256:[0-9a-f]{64}", ref) for ref in images
        ),
        "third-party images must be pinned",
    )
    return sorted(images)


def make_tar(files):
    require(set(files) == PATHS, "operational file list differs from release allowlist")
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for path, (mode, content) in sorted(files.items()):
            require(
                mode == (0o755 if path in EXECUTABLE else 0o644),
                "unexpected release file mode",
            )
            entry = tarfile.TarInfo(path)
            entry.mode = mode
            entry.size = len(content)
            archive.addfile(entry, io.BytesIO(content))
    return out.getvalue()


def describe(files):
    return {
        name: {"mode": mode, "sha256": sha(raw)} for name, (mode, raw) in files.items()
    }


def validate_manifest(raw, expected_sha256):
    require(
        hex_value(expected_sha256) and sha(raw) == expected_sha256,
        "manifest trust reference mismatch",
    )
    value = load_json(raw)
    require(
        isinstance(value, dict)
        and set(value)
        == {
            "format",
            "commit",
            "tree",
            "contract",
            "image",
            "bundle",
            "migrations",
            "third_party",
            "version",
            "created",
        }
        and value["format"] == FORMAT,
        "unknown release manifest format",
    )
    require(
        all(hex_value(value[key], 40) for key in ("commit", "tree")),
        "invalid Git identity",
    )
    require(
        value["contract"] == {"version": CONTRACT, "sha256": CONTRACT_SHA256},
        "unexpected source contract",
    )
    require(
        isinstance(value["version"], str)
        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", value["version"]),
        "invalid version",
    )
    require(
        isinstance(value["created"], str)
        and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value["created"]),
        "invalid creation date",
    )
    require(oci_digest(value["image"]), "invalid OCI digest")
    migrations = value["migrations"]
    require(
        isinstance(migrations, dict)
        and migrations
        and all(
            MIGRATION_NAME.fullmatch(name)
            and isinstance(entry, dict)
            and set(entry) == {"module", "sha256"}
            and isinstance(entry["module"], str)
            and MODULE_NAME.fullmatch(entry["module"])
            and entry["module"].rsplit(".", 1)[-1] == name.split(".", 1)[1]
            and hex_value(entry["sha256"])
            for name, entry in migrations.items()
        ),
        "invalid migration inventory",
    )
    bundle = value["bundle"]
    require(
        isinstance(bundle, dict)
        and set(bundle) == {"media_type", "sha256", "size", "files"}
        and bundle["media_type"] == MEDIA_TYPE
        and hex_value(bundle["sha256"])
        and type(bundle["size"]) is int
        and 0 < bundle["size"] <= MAX_BUNDLE
        and isinstance(bundle["files"], dict)
        and set(bundle["files"]) == PATHS,
        "invalid bundle identity",
    )
    return value


def validate_tar(raw, manifest):
    bundle = manifest["bundle"]
    require(
        len(raw) == bundle["size"] and sha(raw) == bundle["sha256"],
        "bundle digest mismatch",
    )
    files = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        for entry in archive:
            require(
                entry.name in PATHS
                and entry.name not in files
                and entry.type == tarfile.REGTYPE,
                "unexpected tar path or entry type",
            )
            with archive.extractfile(entry) as stream:
                files[entry.name] = (entry.mode, stream.read())
    require(raw == make_tar(files), "noncanonical tar")
    require(describe(files) == bundle["files"], "bundle file digest mismatch")
    require(
        third_party(files["ops/compose.yaml"][1]) == manifest["third_party"],
        "third-party image mismatch",
    )
    return files


def read_release(directory, expected_sha256):
    with (directory / "manifest.json").open("rb") as stream:
        raw = stream.read(MAX_BUNDLE + 1)
    require(len(raw) <= MAX_BUNDLE, "manifest too large")
    manifest = validate_manifest(raw, expected_sha256)
    with (directory / "operations.tar").open("rb") as stream:
        bundle = stream.read(MAX_BUNDLE + 1)
    return manifest, validate_tar(bundle, manifest)


def extract(files, destination):
    # Parent must be private. mkdir, rather than replacing an existing tree,
    # reserves the identity even if a later write fails.
    destination.mkdir(mode=0o700)
    for name, (mode, raw) in sorted(files.items()):
        path = destination / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    for directory, _, _ in os.walk(destination, topdown=False):
        sync_directory(Path(directory))
    sync_directory(destination.parent)


def sync_directory(path):
    descriptor = os.open(path, os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def verify_extracted(files, destination):
    verify_files(describe(files), destination)


def verify_files(files, destination):
    require(set(files) == PATHS, "unexpected installed release inventory")
    require(
        destination.is_dir() and not destination.is_symlink(),
        "invalid extraction directory",
    )
    found = set()
    allowed_dirs = {str(parent) for name in files for parent in Path(name).parents}
    for entry in destination.rglob("*"):
        name = entry.relative_to(destination).as_posix()
        require(not entry.is_symlink(), "unexpected extracted symlink")
        if entry.is_dir():
            require(name in allowed_dirs, "unexpected extracted directory")
            continue
        require(name in files and entry.is_file(), "unexpected extracted release file")
        expected = files[name]
        require(
            entry.stat().st_size <= MAX_BUNDLE
            and entry.stat().st_mode & 0o7777 == expected["mode"]
            and sha(entry.read_bytes()) == expected["sha256"],
            "extracted release changed",
        )
        found.add(name)
    require(found == PATHS, "extracted release is incomplete")
