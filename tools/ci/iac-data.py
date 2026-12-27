"""Safe RV2-01 regressions. Default uses files; --loop needs a private mount namespace.

Only newly created sparse images are used. The loop mode attaches each image to
a new loop device and verifies its backing file before any command or cleanup.
"""

import argparse
import hashlib
import importlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, mock_open, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra/modules/host"))
disk = importlib.import_module("data_volume")
manual = importlib.import_module("init_data")
REAL_RUN = disk.run
LOOP = False
VOLUME = "vol-0123456789abcdef0"
OTHER = "vol-0123456789abcdef1"
SIZE = 32 * 2**20


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ImageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="clarus-rv201-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.image = self.root / "disk.img"
        with self.image.open("wb") as image:
            image.truncate(SIZE)
        self.volume = disk.Volume("staging", VOLUME, 1)
        self.volume.size = SIZE
        self.volume.target = self.root / "mount"
        self.volume.target.mkdir()
        self.device = str(self.image)
        self.mount_options = None
        self.marker_before = None
        self.commands = []
        self.arguments = []
        self.fail_command = None
        self.physical_serial = self.volume.serial
        self.other_mount = None
        self.preen_status = None
        self.read_check_status = None
        self.preen_results = []
        self.change_marker_on_rw = False
        if LOOP:
            self.device = REAL_RUN(
                "losetup", "--find", "--show", "--nooverlap", str(self.image)
            ).stdout.strip()
            self.addCleanup(self.detach)
            self.owned_loop()
        self.volume.device = self.device
        self.volume.link = Path(self.device)
        # Run the real inspect() in both modes. Loop mode uses actual lsblk
        # geometry, holders and mounts, synthesizing only NVMe type/serial.
        self.addCleanup(patch.stopall)
        if not LOOP:
            sys_dev_block = self.root / "sys-dev-block"
            (sys_dev_block / "7:999" / "holders").mkdir(parents=True)
            patch.object(disk, "SYS_DEV_BLOCK", sys_dev_block).start()
        patch.object(disk, "run", self.run_command).start()
        patch.object(manual, "run", self.run_command).start()
        patch.object(manual, "STATE", self.root / "records").start()

    def owned_loop(self):
        self.assertRegex(self.device, r"^/dev/loop[0-9]+$")
        backing = REAL_RUN(
            "losetup", "--noheadings", "--output", "BACK-FILE", self.device
        ).stdout.strip()
        self.assertEqual(Path(backing).resolve(), self.image.resolve())

    def detach(self):
        self.owned_loop()
        if (
            subprocess.run(["mountpoint", "-q", str(self.volume.target)]).returncode
            == 0
        ):
            REAL_RUN("umount", str(self.volume.target))
        REAL_RUN("losetup", "-d", self.device)

    def run_command(self, *args, allowed=(0,)):
        command = args[0]
        self.commands.append(command)
        self.arguments.append(args)
        if command == "lsblk":
            self.assertEqual(args[-1], self.device)
            if LOOP:
                self.owned_loop()
                result = REAL_RUN(*args, allowed=allowed)
                info = json.loads(result.stdout)
                info["blockdevices"][0].update(type="disk", serial=self.physical_serial)
            else:
                info = {
                    "blockdevices": [
                        {
                            "path": self.device,
                            "type": "disk",
                            "serial": self.physical_serial,
                            "maj:min": "7:999",
                            "size": self.image.stat().st_size,
                            "ro": False,
                            "mountpoints": [
                                self.other_mount
                                or (
                                    str(self.volume.target)
                                    if self.mount_options
                                    else None
                                )
                            ],
                        }
                    ]
                }
            return subprocess.CompletedProcess(args, 0, json.dumps(info))
        if command == "e2fsck" and "-n" in args and self.read_check_status is not None:
            return subprocess.CompletedProcess(args, self.read_check_status, "")
        if command == "e2fsck" and "-p" in args:
            self.assertFalse(self.volume.mounted())
            if self.preen_status is not None:
                self.preen_results.append(self.preen_status)
                return subprocess.CompletedProcess(args, self.preen_status, "")
        if self.fail_command == command:
            self.fail_command = None
            raise disk.Refusal(20, "injected interruption")
        if command in ("mount", "umount", "findmnt"):
            self.assertEqual(
                args[-1] if command != "findmnt" else args[3], str(self.volume.target)
            )
            if LOOP:
                self.owned_loop()
                result = REAL_RUN(*args, allowed=allowed)
                if (
                    command == "mount"
                    and "ro,noload" not in args
                    and self.change_marker_on_rw
                ):
                    self.tamper_marker()
                return result
            if command == "findmnt":
                values = {
                    "filesystems": [
                        {
                            "maj:min": "7:999",
                            "fstype": "ext4",
                            "options": self.mount_options,
                        }
                    ]
                }
                return subprocess.CompletedProcess(
                    args, 0 if self.mount_options else 1, json.dumps(values)
                )
            if command == "mount":
                self.assertEqual(args[-2], self.device)
                self.mount_options = "ro" if "ro,noload" in args else "rw"
                # Read contents of the actual ext4 file without a kernel mount.
                marker = self.volume.target / disk.MARKER
                subprocess.run(
                    ["debugfs", "-R", f"dump /{disk.MARKER} {marker}", self.device],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=True,
                )
                self.marker_before = marker.read_bytes() if marker.exists() else None
                if self.mount_options == "rw" and self.change_marker_on_rw:
                    self.tamper_marker()
            else:
                marker = self.volume.target / disk.MARKER
                if (
                    self.mount_options == "rw"
                    and marker.exists()
                    and marker.read_bytes() != self.marker_before
                ):
                    REAL_RUN("debugfs", "-w", "-R", f"rm /{disk.MARKER}", self.device)
                    REAL_RUN(
                        "debugfs",
                        "-w",
                        "-R",
                        f"write {marker} /{disk.MARKER}",
                        self.device,
                    )
                for path in self.volume.target.iterdir():
                    path.unlink()
                self.mount_options = None
            return subprocess.CompletedProcess(args, 0, "")
        self.assertIn(
            command, {"mkfs.ext4", "wipefs", "blkid", "cmp", "e2fsck", "dumpe2fs"}
        )
        self.assertIn(self.device, args)
        if LOOP:
            self.owned_loop()
        else:
            self.assertEqual(self.device, str(self.image))
        result = REAL_RUN(*args, allowed=allowed)
        if command == "e2fsck" and "-p" in args:
            self.preen_results.append(result.returncode)
        return result

    def tamper_marker(self):
        marker = self.volume.target / disk.MARKER
        value = json.loads(marker.read_text())
        value["volume_id"] = "vol-0123456789abcdef2"
        marker.write_text(json.dumps(value))

    def switch_identity(self, volume_id):
        self.volume.volume_id = volume_id
        self.volume.serial = volume_id.replace("-", "")
        self.physical_serial = self.volume.serial

    def preen_calls(self):
        return [args for args in self.arguments if args[0] == "e2fsck" and "-p" in args]

    def payload(self):
        payload = self.root / "payload"
        payload.write_bytes(b"recoverable synthetic payload" * 100)
        REAL_RUN("debugfs", "-w", "-R", f"write {payload} /payload", self.device)
        return payload

    def assert_payload(self, payload):
        if LOOP:
            self.assertEqual(sha(payload), sha(self.volume.target / "payload"))
        else:
            dump = self.root / "recovered"
            REAL_RUN("debugfs", "-R", f"dump /payload {dump}", self.device)
            self.assertEqual(sha(payload), sha(dump))

    def pending_journal(self):
        REAL_RUN("debugfs", "-w", "-R", "feature needs_recovery", self.device)
        self.assertIn("needs_recovery", REAL_RUN("dumpe2fs", "-h", self.device).stdout)

    def crash_snapshot(self):
        if LOOP:
            self.volume.mount()
            # Copy a mounted disposable filesystem as a crash-consistent snapshot.
            REAL_RUN("sync", "-f", str(self.volume.target))
            snapshot = self.root / "snapshot.img"
            shutil.copyfile(self.image, snapshot)
            self.unmount()
            self.detach()
            os.replace(snapshot, self.image)
            self.device = REAL_RUN(
                "losetup", "--find", "--show", "--nooverlap", str(self.image)
            ).stdout.strip()
            self.volume.device = self.device
            self.volume.link = Path(self.device)
            self.owned_loop()
        else:
            # Exercise the same recovery on real ext4 journal metadata in a file.
            self.pending_journal()

    def refused(self, operation, code=None):
        before = sha(self.image)
        with self.assertRaises(disk.Refusal) as error:
            operation()
        if code is not None:
            self.assertEqual(error.exception.code, code)
        self.assertEqual(sha(self.image), before)

    def unmount(self):
        self.run_command("umount", str(self.volume.target))

    def test_new_and_reexecute(self):
        self.refused(self.volume.mount, 28)
        self.assertNotIn("mkfs.ext4", self.commands)
        manual.initialize(self.volume)
        fs = self.volume.probe()
        self.assertEqual(self.commands.count("mkfs.ext4"), 1)
        manual.initialize(self.volume)
        self.volume.mount()
        self.volume.mount()
        self.unmount()
        self.volume.mount()
        self.unmount()
        self.assertEqual(fs, self.volume.probe())
        self.assertEqual(self.commands.count("mkfs.ext4"), 1)

    def test_persistence(self):
        manual.initialize(self.volume)
        fs = self.volume.probe()
        payload = self.root / "payload"
        payload.write_bytes(b"isolated persistence fixture" * 100)
        if LOOP:
            self.volume.mount()
            shutil.copyfile(payload, self.volume.target / "payload")
            self.unmount()
        else:
            REAL_RUN("debugfs", "-w", "-R", f"write {payload} /payload", self.device)
        for _ in range(3):
            self.volume.mount()
            if LOOP:
                self.assertEqual(sha(payload), sha(self.volume.target / "payload"))
            self.unmount()
            if not LOOP:
                dump = self.root / "dump"
                REAL_RUN("debugfs", "-R", f"dump /payload {dump}", self.device)
                self.assertEqual(sha(payload), sha(dump))
            self.assertEqual(fs, self.volume.probe())

    def test_unrecognized_data_at_end(self):
        with self.image.open("r+b") as image:
            image.seek(SIZE - 100)
            image.write(b"arbitrary existing data")
        self.refused(self.volume.mount, 28)
        self.refused(lambda: manual.initialize(self.volume), 29)
        self.assertNotIn("mkfs.ext4", self.commands)

    def test_damaged_superblock(self):
        manual.initialize(self.volume)
        with self.image.open("r+b") as image:
            image.seek(1024)
            image.write(bytes(1024))
        self.refused(self.volume.mount)
        self.refused(lambda: manual.initialize(self.volume))
        self.assertEqual(self.commands.count("mkfs.ext4"), 1)

    def test_foreign_ext4_and_environment(self):
        REAL_RUN("mkfs.ext4", "-q", self.device)
        self.refused(self.volume.mount, 26)
        self.refused(lambda: manual.initialize(self.volume), 26)

    def test_wrong_volume_identity(self):
        manual.initialize(self.volume)
        self.switch_identity(OTHER)
        before = len(self.arguments)
        self.refused(self.volume.mount, 26)
        self.refused(lambda: manual.initialize(self.volume), 26)
        self.assertFalse(
            any(
                args[0] == "mount" and "ro,noload" not in args
                for args in self.arguments[before:]
            )
        )
        self.switch_identity(VOLUME)
        self.volume.environment = "production"
        self.refused(self.volume.mount, 26)

    def test_interrupted_before_format(self):
        self.fail_command = "mkfs.ext4"
        self.refused(lambda: manual.initialize(self.volume), 20)
        record = manual.STATE / (VOLUME + ".json")
        identity = json.loads(record.read_text())
        self.refused(self.volume.mount, 28)
        manual.initialize(self.volume)
        self.assertEqual(identity["uuid"], self.volume.probe())

    def test_interrupted_after_format(self):
        self.fail_command = "e2fsck"
        with self.assertRaises(disk.Refusal):
            manual.initialize(self.volume)
        fs = self.volume.probe()
        manual.initialize(self.volume)
        self.assertEqual(fs, self.volume.probe())
        self.assertEqual(self.commands.count("mkfs.ext4"), 1)

    def test_adopt_snapshot(self):
        manual.initialize(self.volume)
        filesystem_uuid = self.volume.probe()
        self.switch_identity(OTHER)
        self.refused(self.volume.mount, 26)
        manual.adopt(self.volume, VOLUME)
        manual.adopt(self.volume, VOLUME)
        self.volume.mount()
        self.assertEqual(
            self.volume.verify_marker(filesystem_uuid)["previous_volume_id"], VOLUME
        )
        self.unmount()
        self.assertEqual(self.volume.probe(), filesystem_uuid)
        self.assertEqual(self.commands.count("mkfs.ext4"), 1)

    def test_adoption_marker_committed_by_journal_replay(self):
        manual.initialize(self.volume)
        filesystem_uuid = self.volume.probe()
        payload = self.payload()
        self.switch_identity(OTHER)
        self.pending_journal()
        adopted = self.root / "adopted"
        adopted.write_text(
            json.dumps(self.volume.identity(filesystem_uuid, previous=VOLUME))
        )
        original = self.run_command

        def replay(*args, **kwargs):
            result = original(*args, **kwargs)
            if args[0] == "e2fsck" and "-p" in args:
                REAL_RUN("debugfs", "-w", "-R", f"rm /{disk.MARKER}", self.device)
                REAL_RUN(
                    "debugfs",
                    "-w",
                    "-R",
                    f"write {adopted} /{disk.MARKER}",
                    self.device,
                )
            return result

        self.refused(self.volume.mount, 26)
        with patch.object(disk, "run", replay):
            manual.adopt(self.volume, VOLUME)
        manual.adopt(self.volume, VOLUME)
        self.volume.mount()
        self.assertEqual(
            self.volume.verify_marker(filesystem_uuid), json.loads(adopted.read_text())
        )
        self.assert_payload(payload)
        self.unmount()
        self.assertEqual(self.volume.probe(), filesystem_uuid)
        self.assertEqual(self.commands.count("mkfs.ext4"), 1)

    def test_partial_format_requires_recovery(self):
        self.fail_command = "mkfs.ext4"
        with self.assertRaises(disk.Refusal):
            manual.initialize(self.volume)
        with self.image.open("r+b") as image:
            image.seek(SIZE - 50)
            image.write(b"incomplete preparation")
        self.refused(lambda: manual.initialize(self.volume), 29)
        self.refused(self.volume.mount, 28)
        self.assertEqual(self.commands.count("mkfs.ext4"), 1)

    def test_recognized_but_unclean(self):
        manual.initialize(self.volume)
        filesystem_uuid = self.volume.probe()
        payload = self.payload()
        self.crash_snapshot()
        self.volume.mount()
        self.assertEqual(len(self.preen_calls()), 1)
        self.assert_payload(payload)
        self.assertEqual(self.volume.probe(), filesystem_uuid)
        self.unmount()
        self.volume.clean()
        self.volume.mount()
        self.assertEqual(len(self.preen_calls()), 1)
        self.assert_payload(payload)
        self.unmount()

    def test_snapshot_of_running_volume(self):
        manual.initialize(self.volume)
        filesystem_uuid = self.volume.probe()
        payload = self.payload()
        self.crash_snapshot()
        self.assertIn("needs_recovery", REAL_RUN("dumpe2fs", "-h", self.device).stdout)
        self.switch_identity(OTHER)
        self.refused(self.volume.mount, 26)
        self.assertEqual(len(self.preen_calls()), 0)
        manual.adopt(self.volume, VOLUME)
        self.assertEqual(len(self.preen_calls()), 1)
        self.volume.mount()
        self.assert_payload(payload)
        self.assertEqual(
            self.volume.verify_marker(filesystem_uuid)["previous_volume_id"], VOLUME
        )
        self.unmount()
        self.volume.clean()
        self.assertEqual(self.volume.probe(), filesystem_uuid)

    def test_wrong_adoption_previous_and_environment(self):
        manual.initialize(self.volume)
        self.pending_journal()
        self.switch_identity(OTHER)
        self.refused(lambda: manual.adopt(self.volume, "vol-0123456789abcdef2"), 26)
        self.volume.environment = "production"
        self.refused(lambda: manual.adopt(self.volume, VOLUME), 26)
        self.assertEqual(len(self.preen_calls()), 0)

    def test_already_adopted_wrong_previous(self):
        manual.initialize(self.volume)
        self.switch_identity(OTHER)
        manual.adopt(self.volume, VOLUME)
        self.pending_journal()
        self.refused(lambda: manual.adopt(self.volume, "vol-0123456789abcdef2"), 26)
        self.assertEqual(len(self.preen_calls()), 0)

    def test_adoption_rechecks_identity_after_rw_mount(self):
        manual.initialize(self.volume)
        self.switch_identity(OTHER)
        self.change_marker_on_rw = True
        with self.assertRaises(disk.Refusal) as error:
            manual.adopt(self.volume, VOLUME)
        self.assertEqual(error.exception.code, 26)
        self.assertFalse(self.volume.mounted())
        marker = self.root / "marker-dump"
        REAL_RUN("debugfs", "-R", f"dump /{disk.MARKER} {marker}", self.device)
        self.assertEqual(
            json.loads(marker.read_text())["volume_id"], "vol-0123456789abcdef2"
        )

    def test_in_use_elsewhere(self):
        manual.initialize(self.volume)
        alternate = self.root / "elsewhere"
        alternate.mkdir()
        if LOOP:
            REAL_RUN("mount", self.device, str(alternate))
        else:
            self.other_mount = str(alternate)
        try:
            before = len(self.arguments)
            self.refused(self.volume.mounted, 24)
            self.refused(self.volume.mount, 24)
            self.refused(lambda: manual.initialize(self.volume), 24)
            self.assertFalse(
                any(args[0] == "mount" for args in self.arguments[before:])
            )
            self.assertEqual(len(self.preen_calls()), 0)
        finally:
            if LOOP:
                REAL_RUN("umount", str(alternate))
            self.other_mount = None

    def test_read_only_check_operational_error_prevents_preen(self):
        manual.initialize(self.volume)
        for status in (1, 2, 5, 8, 12, 16, 32, 128):
            with self.subTest(status=status):
                self.read_check_status = status
                self.refused(self.volume.mount, 20)
                self.assertFalse(self.volume.mounted())
        self.assertEqual(len(self.preen_calls()), 0)
        self.read_check_status = None
        self.volume.mount()
        self.unmount()

    def test_preen_unacceptable_statuses(self):
        manual.initialize(self.volume)
        self.pending_journal()
        for status in (2, 3, 4, 5, 8, 16, 32, 128):
            with self.subTest(status=status):
                self.preen_status = status
                self.refused(self.volume.mount, 27)
                self.assertFalse(self.volume.mounted())
        self.preen_status = None
        self.volume.mount()
        self.unmount()
        self.volume.clean()

    def test_real_preen_corrects_metadata_and_returns_one(self):
        manual.initialize(self.volume)
        filesystem_uuid = self.volume.probe()
        payload = self.payload()
        REAL_RUN(
            "debugfs", "-w", "-R", "set_inode_field /payload blocks 0", self.device
        )
        self.volume.mount()
        self.assertEqual(self.preen_results, [1])
        self.assert_payload(payload)
        self.assertEqual(self.volume.probe(), filesystem_uuid)
        self.unmount()
        self.volume.clean()

    def test_recovery_rechecks_marker_before_rw_mount(self):
        manual.initialize(self.volume)
        filesystem_uuid = self.volume.probe()
        self.pending_journal()
        original = self.run_command
        marker = self.root / "altered-marker"
        marker.write_text(json.dumps(self.volume.identity(filesystem_uuid, OTHER)))

        def changed_marker(*args, **kwargs):
            result = original(*args, **kwargs)
            if args[0] == "e2fsck" and "-p" in args:
                REAL_RUN("debugfs", "-w", "-R", f"rm /{disk.MARKER}", self.device)
                REAL_RUN(
                    "debugfs", "-w", "-R", f"write {marker} /{disk.MARKER}", self.device
                )
            return result

        with patch.object(disk, "run", changed_marker):
            with self.assertRaises(disk.Refusal) as error:
                self.volume.mount()
        self.assertEqual(error.exception.code, 26)
        self.assertFalse(self.volume.mounted())
        self.assertEqual(self.volume.probe(), filesystem_uuid)
        self.assertEqual(len(self.preen_calls()), 1)

    def test_preen_accepts_repaired_status_only_after_verification(self):
        manual.initialize(self.volume)
        self.pending_journal()
        self.preen_status = 1
        # A reported repair alone is insufficient if the journal remains dirty.
        self.refused(self.volume.mount, 27)
        self.assertFalse(self.volume.mounted())
        self.preen_status = None
        self.volume.mount()
        self.unmount()

    def test_filesystem_needing_manual_intervention(self):
        manual.initialize(self.volume)
        filesystem_uuid = self.volume.probe()
        payload = self.payload()
        bad = self.root / "bad"
        bad.write_text("deliberately damaged separate inode")
        REAL_RUN("debugfs", "-w", "-R", f"write {bad} /bad", self.device)
        REAL_RUN("debugfs", "-w", "-R", "set_inode_field /bad mode 0", self.device)
        with self.assertRaises(disk.Refusal) as error:
            self.volume.mount()
        self.assertEqual(error.exception.code, 27)
        self.assertIn("returned 4", str(error.exception))
        self.assertFalse(self.volume.mounted())
        self.assertEqual(self.volume.probe(), filesystem_uuid)
        dump = self.root / "preserved"
        REAL_RUN("debugfs", "-R", f"dump /payload {dump}", self.device)
        self.assertEqual(sha(payload), sha(dump))
        self.assertEqual(self.commands.count("mkfs.ext4"), 1)

    def test_interrupted_recovery_and_resume(self):
        manual.initialize(self.volume)
        filesystem_uuid = self.volume.probe()
        payload = self.payload()
        self.pending_journal()
        before = sha(self.image)
        original = self.run_command
        pid = os.fork()
        if pid == 0:
            try:

                def interrupt(*args, **kwargs):
                    if args[0] == "e2fsck" and "-p" in args:
                        os.kill(os.getpid(), signal.SIGSTOP)
                    return original(*args, **kwargs)

                disk.run = interrupt
                self.volume.mount()
            except BaseException:
                os._exit(1)
            os._exit(2)
        _, status = os.waitpid(pid, os.WUNTRACED)
        self.assertTrue(os.WIFSTOPPED(status))
        os.kill(pid, signal.SIGKILL)
        _, status = os.waitpid(pid, 0)
        self.assertTrue(os.WIFSIGNALED(status))
        self.assertFalse(self.volume.mounted())
        self.assertEqual(before, sha(self.image))
        self.volume.mount()
        self.assert_payload(payload)
        self.assertEqual(self.volume.probe(), filesystem_uuid)
        self.unmount()

    def test_killed_preen_process_and_resume(self):
        manual.initialize(self.volume)
        filesystem_uuid = self.volume.probe()
        payload = self.payload()
        self.pending_journal()
        original = self.run_command

        def kill_preen(*args, **kwargs):
            if args[0] != "e2fsck" or "-p" not in args:
                return original(*args, **kwargs)
            self.assertFalse(self.volume.mounted())
            self.assertEqual(args[-1], self.device)
            if LOOP:
                self.owned_loop()
            child = subprocess.Popen(
                args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            try:
                os.kill(child.pid, signal.SIGSTOP)
                _, status = os.waitpid(child.pid, os.WUNTRACED)
                if not os.WIFSTOPPED(status):
                    child.returncode = os.waitstatus_to_exitcode(status)
                    self.fail(
                        "preen completed before the interruption could be injected"
                    )
                os.kill(child.pid, signal.SIGKILL)
                self.assertEqual(child.wait(), -signal.SIGKILL)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
            raise disk.Refusal(20, "e2fsck terminated by SIGKILL")

        with patch.object(disk, "run", kill_preen):
            with self.assertRaises(disk.Refusal) as error:
                self.volume.mount()
        self.assertEqual(error.exception.code, 20)
        self.assertFalse(self.volume.mounted())
        self.volume.mount()
        self.assert_payload(payload)
        self.assertEqual(self.volume.probe(), filesystem_uuid)
        self.unmount()

    def test_interrupted_after_preen(self):
        manual.initialize(self.volume)
        filesystem_uuid = self.volume.probe()
        payload = self.payload()
        self.pending_journal()
        original = self.run_command

        def interruption(*args, **kwargs):
            result = original(*args, **kwargs)
            if args[0] == "e2fsck" and "-p" in args:
                raise disk.Refusal(20, "interruption after repair")
            return result

        with patch.object(disk, "run", interruption):
            with self.assertRaises(disk.Refusal):
                self.volume.mount()
        self.assertFalse(self.volume.mounted())
        self.volume.mount()
        self.assert_payload(payload)
        self.assertEqual(self.volume.probe(), filesystem_uuid)
        self.unmount()

    def test_forced_process_interruption(self):
        # Stop the child precisely after its durable record, immediately before
        # the first mkfs call. All temporary state remains inside the fixture.
        original = self.run_command
        before = sha(self.image)
        pid = os.fork()
        if pid == 0:
            try:
                tempfile.tempdir = str(self.root)

                def stop_before_format(*args, **kwargs):
                    if args[0] == "mkfs.ext4":
                        os.kill(os.getpid(), signal.SIGSTOP)
                    return original(*args, **kwargs)

                manual.run = stop_before_format
                manual.initialize(self.volume)
            except BaseException:
                os._exit(1)
            os._exit(2)
        _, status = os.waitpid(pid, os.WUNTRACED)
        self.assertTrue(os.WIFSTOPPED(status))
        os.kill(pid, signal.SIGKILL)
        _, status = os.waitpid(pid, 0)
        self.assertTrue(os.WIFSIGNALED(status))
        self.assertEqual(before, sha(self.image))
        identity = json.loads((manual.STATE / (VOLUME + ".json")).read_text())
        manual.initialize(self.volume)
        self.assertEqual(identity["uuid"], self.volume.probe())

    def test_partition_signature(self):
        with self.image.open("r+b") as image:
            # Synthetic MBR containing a nonempty Linux partition entry.
            image.seek(446)
            image.write(bytes.fromhex("0000020083ffffff0100000000100000"))
            image.seek(510)
            image.write(bytes.fromhex("55aa"))
        self.refused(self.volume.mount, 25)
        self.refused(lambda: manual.initialize(self.volume), 25)

    def test_mount_failure_is_recoverable(self):
        manual.initialize(self.volume)
        self.fail_command = "mount"
        self.refused(self.volume.mount, 20)
        self.volume.mount()
        self.unmount()

    def test_occupied_mountpoint(self):
        (self.volume.target / "root-data").write_text("keep")
        self.refused(lambda: manual.initialize(self.volume), 24)
        self.assertEqual((self.volume.target / "root-data").read_text(), "keep")


class BoundaryTests(unittest.TestCase):
    def test_absent_volume(self):
        volume = disk.Volume("staging", VOLUME, 1)
        with tempfile.TemporaryDirectory() as directory:
            volume.link = Path(directory) / "absent"
            with self.assertRaises(disk.Refusal) as error:
                volume.locate(wait=False)
            self.assertEqual(error.exception.code, 22)

    def test_manual_confirmation(self):
        with patch.object(manual, "locked_operation") as called:
            with patch.object(
                sys, "argv", ["init_data.py", "init", "staging", VOLUME, "1", "wrong"]
            ):
                self.assertEqual(manual.main(), 21)
            called.assert_not_called()

    def test_wrong_physical_identity(self):
        volume = disk.Volume("staging", VOLUME, 1)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            volume.link = root / "disk"
            volume.link.touch()
            volume.device = str(volume.link)
            sys_dev = root / "sys-dev-block"
            holders = sys_dev / "7:999" / "holders"
            holders.mkdir(parents=True)
            valid = {
                "path": volume.device,
                "serial": volume.serial,
                "type": "disk",
                "ro": False,
                "size": volume.size,
                "maj:min": "7:999",
                "mountpoints": [None],
            }

            def inspect(properties):
                result = subprocess.CompletedProcess(
                    [], 0, json.dumps({"blockdevices": [{**valid, **properties}]})
                )
                with (
                    patch.object(disk, "run", return_value=result),
                    patch.object(disk, "SYS_DEV_BLOCK", sys_dev),
                ):
                    volume.inspect()

            inspect({})
            for properties in (
                {"serial": OTHER.replace("-", "")},
                {"size": volume.size + 1},
                {"children": [{"path": "synthetic-partition"}]},
                {"ro": True},
                {"type": "part"},
            ):
                with self.subTest(properties=properties):
                    with self.assertRaises(disk.Refusal) as error:
                        inspect(properties)
                    self.assertEqual(error.exception.code, 23)
            (holders / "synthetic-holder").touch()
            with self.assertRaises(disk.Refusal) as error:
                inspect({})
            self.assertEqual(error.exception.code, 23)

    def test_disagreeing_signature_probes(self):
        volume = disk.Volume("staging", VOLUME, 1)
        volume.device = "/dev/synthetic"
        signatures = subprocess.CompletedProcess(
            [], 0, json.dumps({"signatures": [{"type": "ext4"}]})
        )
        no_blkid = subprocess.CompletedProcess([], 2, "")
        uuid_and_partition = subprocess.CompletedProcess(
            [], 0, "TYPE=ext4\nUUID=00000000-0000-4000-8000-000000000001\nPTTYPE=gpt\n"
        )
        for result in (no_blkid, uuid_and_partition):
            with self.subTest(result=result.returncode):
                with patch.object(disk, "run", side_effect=[signatures, result]):
                    with self.assertRaises(disk.Refusal) as error:
                        volume.probe()
                    self.assertEqual(error.exception.code, 25)

    def test_adopt_confirmation(self):
        with patch.object(manual, "locked_operation") as called:
            with patch.object(
                sys,
                "argv",
                ["init_data.py", "adopt", "staging", OTHER, "1", VOLUME, "wrong"],
            ):
                self.assertEqual(manual.main(), 21)
            called.assert_not_called()
            with patch.object(
                sys,
                "argv",
                [
                    "init_data.py",
                    "adopt",
                    "staging",
                    OTHER,
                    "1",
                    VOLUME,
                    f"ADOPT staging {VOLUME} {OTHER}",
                ],
            ):
                self.assertEqual(manual.main(), 0)
            called.assert_called_once()

    def test_root_required_before_lock_or_operation(self):
        operation = Mock()
        with (
            patch.object(disk.os, "geteuid", return_value=1000),
            patch("builtins.open", mock_open()) as opened,
            patch.object(disk.fcntl, "flock"),
        ):
            with self.assertRaises(disk.Refusal) as error:
                disk.locked_operation(operation)
            self.assertEqual(error.exception.code, 21)
            operation.assert_not_called()
            opened.assert_not_called()

    def test_operation_lock_survives_parent_interruption(self):
        # A harmless child holds the inherited lock after its Python parent is
        # killed; a retry cannot acquire the lock until that child has exited.
        with tempfile.TemporaryDirectory(prefix="clarus-lock-") as directory:
            root = Path(directory)
            lock = root / "lock"
            ready = root / "ready"
            release = root / "release"
            program = """import sys, time
from pathlib import Path
Path(sys.argv[1]).touch()
deadline = time.monotonic() + 5
while not Path(sys.argv[2]).exists() and time.monotonic() < deadline:
    time.sleep(0.02)
"""
            pid = os.fork()
            if pid == 0:
                try:
                    with (
                        patch.object(disk, "LOCK_FILE", lock),
                        patch.object(disk.os, "geteuid", return_value=0),
                    ):
                        disk.locked_operation(
                            lambda: disk.run(
                                sys.executable, "-c", program, str(ready), str(release)
                            )
                        )
                except BaseException:
                    os._exit(1)
                os._exit(0)
            try:
                deadline = time.monotonic() + 5
                while not ready.exists() and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(ready.exists())
                os.kill(pid, signal.SIGKILL)
                _, status = os.waitpid(pid, 0)
                pid = None
                self.assertTrue(os.WIFSIGNALED(status))
                with lock.open("a") as contender:
                    with self.assertRaises(BlockingIOError):
                        disk.fcntl.flock(
                            contender, disk.fcntl.LOCK_EX | disk.fcntl.LOCK_NB
                        )
                    release.touch()
                    deadline = time.monotonic() + 5
                    while True:
                        try:
                            disk.fcntl.flock(
                                contender, disk.fcntl.LOCK_EX | disk.fcntl.LOCK_NB
                            )
                            break
                        except BlockingIOError:
                            self.assertLess(
                                time.monotonic(), deadline, "child did not release lock"
                            )
                            time.sleep(0.02)
            finally:
                release.touch()
                if pid is not None:
                    os.kill(pid, signal.SIGKILL)
                    os.waitpid(pid, 0)

    def test_unit_order_and_boot_entrypoint(self):
        unit = (ROOT / "infra/modules/host/clarus-data.service").read_text()
        self.assertIn("Before=docker.service", unit)
        self.assertIn("ExecStart=/usr/local/sbin/clarus-mount-data", unit)
        cloud = (ROOT / "infra/modules/host/main.tf").read_text()
        self.assertIn("Requires=clarus-data.service\\nAfter=clarus-data.service", cloud)
        self.assertIn("ExecStartPre=/usr/local/sbin/clarus-mount-data", cloud)
        script = (ROOT / "infra/modules/host/mount-data.sh.tftpl").read_text()
        self.assertIn("data_volume.py", script)
        self.assertNotIn("init_data.py", script)
        self.assertNotIn(
            "mkfs", (ROOT / "infra/modules/host/data_volume.py").read_text()
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--loop", action="store_true")
    args = parser.parse_args()
    LOOP = args.loop
    if LOOP:
        # No access to any existing mount namespace or loop backing file.
        if os.geteuid() != 0 or os.readlink("/proc/self/ns/mnt") == os.readlink(
            "/proc/1/ns/mnt"
        ):
            parser.error("--loop requires root in a private mount namespace")
    unittest.main(argv=[sys.argv[0]], verbosity=2)
