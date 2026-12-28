"""Clarus data disk protocol v1. Boot verifies, recovers and mounts known data."""

import fcntl
import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

MARKER = ".clarus-volume-v1"
TARGET = Path("/srv/clarus")
SYS_DEV_BLOCK = Path("/sys/dev/block")
LOCK_FILE = Path("/run/lock/clarus-data.lock")
_operation_lock_fd = None


class Refusal(Exception):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def require(condition, code, message):
    if not condition:
        raise Refusal(code, message)


def run(*args, allowed=(0,)):
    result = subprocess.run(
        args,
        text=True,
        stdout=subprocess.PIPE,
        env={**os.environ, "LC_ALL": "C"},
        # Keep the same open file description locked if the Python process
        # dies while the filesystem utility is still running.
        pass_fds=() if _operation_lock_fd is None else (_operation_lock_fd,),
    )
    require(result.returncode in allowed, 20, f"{args[0]} failed ({result.returncode})")
    return result


class Volume:
    def __init__(self, environment, volume_id, size_gib):
        require(environment in ("staging", "production"), 21, "invalid environment")
        require(
            re.fullmatch(r"vol-(?:[0-9a-f]{8}|[0-9a-f]{17})", volume_id),
            21,
            "invalid EBS ID",
        )
        self.environment = environment
        self.volume_id = volume_id
        self.serial = volume_id.replace("-", "")
        self.size = int(size_gib) * 2**30
        self.link = Path(
            "/dev/disk/by-id/nvme-Amazon_Elastic_Block_Store_" + self.serial
        )
        self.target = TARGET

    def locate(self, wait=True):
        for _ in range(90 if wait else 1):
            if self.link.is_block_device():
                break
            if wait:
                time.sleep(2)
        require(self.link.is_block_device(), 22, "expected EBS volume absent")
        self.device = str(self.link.resolve(strict=True))
        self.inspect()

    def inspect(self):
        require(
            self.link.resolve(strict=True) == Path(self.device), 23, "device changed"
        )
        info = json.loads(
            run(
                "lsblk",
                "--json",
                "--bytes",
                "--paths",
                "--output",
                "PATH,TYPE,SERIAL,MAJ:MIN,MOUNTPOINTS,RO,SIZE",
                self.device,
            ).stdout
        )
        disks = info["blockdevices"]
        require(len(disks) == 1, 23, "ambiguous block device")
        disk = disks[0]
        require(
            disk["path"] == self.device
            and disk["serial"] == self.serial
            and disk["type"] == "disk"
            and not disk.get("children")
            and not disk["ro"]
            and disk["size"] == self.size,
            23,
            "serial, size, whole-disk or write compatibility mismatch",
        )
        self.major_minor = disk["maj:min"]
        holders = SYS_DEV_BLOCK / self.major_minor / "holders"
        require(
            holders.is_dir() and not any(holders.iterdir()), 23, "device has holders"
        )
        self.mounts = [name for name in disk["mountpoints"] if name]

    def mounted(self, readonly=False):
        self.inspect()
        result = run(
            "findmnt",
            "--json",
            "--mountpoint",
            str(self.target),
            "--output",
            "MAJ:MIN,FSTYPE,OPTIONS",
            allowed=(0, 1),
        )
        if result.returncode == 1:
            require(not self.mounts, 24, "volume in use elsewhere")
            return False
        mounts = json.loads(result.stdout)["filesystems"]
        require(
            len(mounts) == 1
            and mounts[0]["maj:min"] == self.major_minor
            and mounts[0]["fstype"] == "ext4"
            and self.mounts == [str(self.target)],
            24,
            "mountpoint occupied or volume in use elsewhere",
        )
        require(
            ("ro" if readonly else "rw") in mounts[0]["options"].split(","),
            24,
            "unexpected mount mode",
        )
        return True

    def probe(self):
        signatures = json.loads(run("wipefs", "--json", self.device).stdout)[
            "signatures"
        ]
        result = run("blkid", "-p", "-o", "export", self.device, allowed=(0, 2))
        if result.returncode == 2:
            require(not signatures, 25, "unrecognized or damaged signature")
            return None
        fields = dict(
            line.split("=", 1) for line in result.stdout.splitlines() if "=" in line
        )
        require(
            fields.get("TYPE") == "ext4"
            and {s["type"] for s in signatures} == {"ext4"}
            and "PTTYPE" not in fields
            and fields.get("UUID"),
            25,
            "incompatible filesystem or partition table",
        )
        return str(uuid.UUID(fields["UUID"]))

    def identity(self, filesystem_uuid, volume_id=None, previous=None):
        return {
            "version": 1,
            "environment": self.environment,
            "volume_id": volume_id or self.volume_id,
            "uuid": filesystem_uuid,
            "previous_volume_id": previous,
        }

    def verify_marker(self, filesystem_uuid, volume_id=None):
        path = self.target / MARKER
        require(path.is_file() and not path.is_symlink(), 26, "volume identity missing")
        marker = json.loads(path.read_text())
        require(isinstance(marker, dict), 26, "invalid volume identity")
        previous = marker.get("previous_volume_id")
        require(
            previous is None
            or isinstance(previous, str)
            and re.fullmatch(r"vol-(?:[0-9a-f]{8}|[0-9a-f]{17})", previous),
            26,
            "invalid previous identity",
        )
        require(
            marker == self.identity(filesystem_uuid, volume_id, previous),
            26,
            "volume identity, environment or UUID mismatch",
        )
        return marker

    def prepare_target(self):
        require(not self.target.is_symlink(), 24, "mountpoint is a symlink")
        self.target.mkdir(parents=True, exist_ok=True)
        require(
            not any(self.target.iterdir()), 24, "mountpoint has underlying contents"
        )

    def clean(self):
        # Read-only verification of the superblock state and all ext4 metadata.
        header = run("dumpe2fs", "-h", self.device).stdout
        require(
            re.search(r"^Filesystem state:\s+clean$", header, re.M)
            and not re.search(
                r"^Filesystem features:.*\bneeds_recovery\b", header, re.M
            ),
            27,
            "filesystem is not clean; offline recovery required",
        )
        result = run("e2fsck", "-f", "-n", self.device, allowed=tuple(range(256)))
        # Only the uncorrected-errors flag alone warrants controlled preen.
        # I/O, operational, usage, cancellation and combined errors stay closed.
        require(
            result.returncode in (0, 4),
            20,
            f"read-only filesystem check could not complete ({result.returncode})",
        )
        require(
            result.returncode == 0,
            27,
            f"read-only filesystem check failed ({result.returncode})",
        )

    def read_marker(self, filesystem_uuid, volume_id=None):
        # No journal replay before proving ownership, including on dirty snapshots.
        require(not self.mounted(), 24, "identity check requires an unmounted volume")
        require(self.probe() == filesystem_uuid, 26, "filesystem UUID changed")
        self.prepare_target()
        run("mount", "-t", "ext4", "-o", "ro,noload", self.device, str(self.target))
        try:
            require(
                self.mounted(readonly=True), 24, "read-only mount did not become active"
            )
            marker = self.verify_marker(filesystem_uuid, volume_id)
        finally:
            run("umount", str(self.target))
        return marker

    def recover(self, filesystem_uuid, marker, *, adopted=None):
        """Preen only an unmounted ext4 whose marker was verified read-only."""
        require(not self.mounted(), 24, "recovery requires an unmounted volume")
        require(self.probe() == filesystem_uuid, 26, "filesystem UUID changed")
        try:
            self.clean()
            return marker
        except Refusal as error:
            if error.code != 27:
                raise
            print(
                f"Clarus data: {error}; attempting controlled ext4 recovery", flush=True
            )

        # Recheck immediately before the only repair operation. -p allows only
        # repairs that e2fsck considers safe without an operator; -f also checks
        # inconsistencies found by the preceding full read-only check.
        require(not self.mounted(), 24, "recovery requires an unmounted volume")
        require(self.probe() == filesystem_uuid, 26, "filesystem UUID changed")
        result = run("e2fsck", "-p", "-f", self.device, allowed=tuple(range(256)))
        require(
            result.returncode in (0, 1),
            27,
            f"e2fsck preen returned {result.returncode}; offline intervention required",
        )
        require(not self.mounted(), 24, "volume mounted during recovery")
        require(
            self.probe() == filesystem_uuid,
            26,
            "filesystem UUID changed during recovery",
        )
        self.clean()
        try:
            recovered = self.read_marker(filesystem_uuid, marker["volume_id"])
        except Refusal as error:
            if error.code != 26 or adopted is None:
                raise
            recovered = self.read_marker(filesystem_uuid, adopted["volume_id"])
        require(
            recovered == marker or recovered == adopted,
            26,
            "volume identity changed during recovery",
        )
        print(
            f"Clarus data: ext4 recovery verified (e2fsck {result.returncode})",
            flush=True,
        )
        return recovered

    def checked_mount(self, filesystem_uuid, volume_id=None):
        marker = self.read_marker(filesystem_uuid, volume_id)
        self.recover(filesystem_uuid, marker)
        return marker

    def mount(self):
        mounted = self.mounted()
        filesystem_uuid = self.probe()
        require(
            filesystem_uuid is not None,
            28,
            "no recognized filesystem; use authorized init only for a proven zero volume",
        )
        if mounted:
            self.verify_marker(filesystem_uuid)
            return
        self.checked_mount(filesystem_uuid)
        run("mount", "-t", "ext4", self.device, str(self.target))
        try:
            require(self.mounted(), 24, "mount did not become active")
            self.verify_marker(filesystem_uuid)
        except BaseException:
            run("umount", str(self.target))
            raise


def locked_operation(operation):
    global _operation_lock_fd
    require(os.geteuid() == 0, 21, "root operator required")
    with open(LOCK_FILE, "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        _operation_lock_fd = lock.fileno()
        try:
            operation()
        finally:
            _operation_lock_fd = None


def main():
    try:
        require(len(sys.argv) == 4, 21, "unexpected mount arguments")
        volume = Volume(*sys.argv[1:])

        def boot():
            volume.locate()
            volume.mount()

        locked_operation(boot)
        print("Clarus data mount verified")
    except (Refusal, OSError, ValueError, KeyError, TypeError) as error:
        print(f"Clarus data: {error}", file=sys.stderr)
        return getattr(error, "code", 20)
    return 0


if __name__ == "__main__":
    sys.exit(main())
