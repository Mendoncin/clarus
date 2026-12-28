"""Explicit operator initialization or snapshot adoption of a Clarus data disk."""

import json
import os
import re
import sys
import tempfile
import uuid
from pathlib import Path

from data_volume import MARKER, Refusal, Volume, locked_operation, require, run

STATE = Path("/var/lib/clarus-data-init")


def atomic_json(path, value):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        try:
            json.dump(value, out, sort_keys=True)
            out.flush()
            os.fsync(out.fileno())
            os.replace(temporary, path)
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            temporary.unlink(missing_ok=True)


def initialize(volume):
    mounted = volume.mounted()
    filesystem_uuid = volume.probe()
    if filesystem_uuid is not None:
        if mounted:
            volume.verify_marker(filesystem_uuid)
        else:
            volume.checked_mount(filesystem_uuid)
        return

    require(not mounted, 24, "volume already mounted")
    volume.prepare_target()
    # Absence of signatures is insufficient. Compare the entire expected capacity.
    require(
        run(
            "cmp", "-n", str(volume.size), volume.device, "/dev/zero", allowed=(0, 1, 2)
        ).returncode
        == 0,
        29,
        "volume is not entirely readable zeros; preserve and investigate",
    )

    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    record = STATE / (volume.volume_id + ".json")
    if record.exists():
        pending = json.loads(record.read_text())
        filesystem_uuid = str(uuid.UUID(pending["uuid"]))
        require(
            pending == volume.identity(filesystem_uuid), 26, "pending identity mismatch"
        )
    else:
        filesystem_uuid = str(uuid.uuid4())
        pending = volume.identity(filesystem_uuid)
        atomic_json(record, pending)

    # Recheck physical identity and absence of mounts/signatures before mkfs.
    # No force flag. Seed the identity as part of filesystem creation.
    require(not volume.mounted() and volume.probe() is None, 25, "device state changed")
    with tempfile.TemporaryDirectory(prefix="clarus-data-init-") as directory:
        atomic_json(Path(directory) / MARKER, pending)
        run(
            "mkfs.ext4",
            "-U",
            filesystem_uuid,
            "-E",
            "lazy_itable_init=0,lazy_journal_init=0,nodiscard",
            "-d",
            directory,
            volume.device,
        )
    require(volume.probe() == filesystem_uuid, 26, "created UUID mismatch")
    volume.checked_mount(filesystem_uuid)
    # Keep the durable record for diagnostics if the operation is interrupted.


def adopt(volume, previous):
    require(
        re.fullmatch(r"vol-(?:[0-9a-f]{8}|[0-9a-f]{17})", previous)
        and previous != volume.volume_id,
        21,
        "invalid previous volume ID",
    )
    require(not volume.mounted(), 24, "stop Docker and unmount before adoption")
    filesystem_uuid = volume.probe()
    require(filesystem_uuid is not None, 25, "snapshot filesystem missing")
    adopted = volume.identity(filesystem_uuid, previous=previous)
    try:
        marker = volume.read_marker(filesystem_uuid)
    except Refusal as error:
        if error.code != 26:
            raise
        marker = volume.read_marker(filesystem_uuid, previous)
    else:
        require(
            marker == adopted,
            26,
            "snapshot already has another identity",
        )
        volume.recover(filesystem_uuid, marker)
        print("Clarus data: adoption already verified")
        return
    if volume.recover(filesystem_uuid, marker, adopted=adopted) == adopted:
        print("Clarus data: interrupted adoption recovered and verified")
        return
    run("mount", "-t", "ext4", volume.device, str(volume.target))
    try:
        require(volume.mounted(), 24, "adoption mount did not become active")
        volume.verify_marker(filesystem_uuid, previous)
        atomic_json(volume.target / MARKER, adopted)
    finally:
        run("umount", str(volume.target))


def main():
    try:
        action, environment, volume_id, size, *args = sys.argv[1:]
        volume = Volume(environment, volume_id, size)
        if action == "init":
            require(
                args == [f"INIT {environment} {volume_id}"],
                21,
                "literal INIT confirmation required",
            )

            def operation():
                initialize(volume)
        else:
            require(
                action == "adopt"
                and len(args) == 2
                and args[1] == f"ADOPT {environment} {args[0]} {volume_id}",
                21,
                "literal ADOPT confirmation required",
            )

            def operation():
                adopt(volume, args[0])

        def manual():
            volume.locate(wait=False)
            operation()

        locked_operation(manual)
        print("Clarus data operation verified; start clarus-data.service before Docker")
    except (Refusal, OSError, ValueError, KeyError, TypeError) as error:
        print(f"Clarus data: {error}", file=sys.stderr)
        return getattr(error, "code", 20)
    return 0


if __name__ == "__main__":
    sys.exit(main())
