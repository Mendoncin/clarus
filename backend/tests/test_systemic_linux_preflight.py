"""D-19 fail-closed controls; no Docker resource or real PID is destroyed."""

import copy
import unittest
from unittest.mock import patch

from . import systemic_linux_support as safety
from .systemic_support import EnvironmentRejected


class LinuxPreflightTests(unittest.TestCase):
    def setUp(self):
        self.m = {
            "run": "a" * 32,
            "network_id": "net-id",
            "network_name": "test-net",
            "worker_id": "worker-id",
            "pg_id": "pg-id",
            "redis_id": "redis-id",
            "image_id": "sha256:owned",
            "code_root": "C:/owned/code",
            "host_root": "C:/owned/run",
        }
        self.labels = {
            "clarus.bk023.owner": self.m["run"],
            "clarus.bk023.disposable": "true",
            "clarus.bk023.profile": "linux-prefork",
        }
        self.info = {
            "Id": "worker-id",
            "Name": "/bk023-worker-" + self.m["run"],
            "Config": {"Labels": self.labels, "User": "10001:10001"},
            "Image": "sha256:owned",
            "State": {"Running": True},
            "HostConfig": {
                "NetworkMode": "test-net",
                "ReadonlyRootfs": True,
                "CapDrop": ["ALL"],
                "SecurityOpt": ["no-new-privileges"],
                "PidMode": "",
                "Privileged": False,
            },
            "NetworkSettings": {"Networks": {"test-net": {"NetworkID": "net-id"}}},
            "Mounts": [
                {"Type": "bind", "Source": src, "Destination": dst, "RW": rw}
                for src, dst, rw in [
                    ("C:/owned/code", "/src/backend", False),
                    ("C:/owned/run", "/run/bk023", True),
                    ("C:/owned/run/manifest.json", "/run/bk023/manifest.json", False),
                ]
            ],
        }

    def test_owned_container_valid_and_foreign_or_unsafe_rejected(self):
        safety.validate_linux_container(self.m, "worker", self.info)
        edits = [
            lambda x: x.update(Id="foreign-same-image"),
            lambda x: x["Config"]["Labels"].update({"clarus.bk023.owner": "other"}),
            lambda x: x["HostConfig"].update(Privileged=True),
            lambda x: x["HostConfig"].update(PidMode="host"),
            lambda x: x["HostConfig"].update(ReadonlyRootfs=False),
            lambda x: x["HostConfig"].update(
                PortBindings={"80/tcp": [{"HostPort": "80"}]}
            ),
            lambda x: x["Config"].update(User="root"),
            lambda x: x["Mounts"][0].update(RW=True),
            lambda x: x["Mounts"][0].update(Source="C:/personal/credentials"),
            lambda x: x["Mounts"][2].update(RW=True),
            lambda x: x["Mounts"].append(
                {"Type": "volume", "Destination": "/external"}
            ),
            lambda x: x["NetworkSettings"]["Networks"].update(
                foreign={"NetworkID": "foreign"}
            ),
        ]
        for number, edit in enumerate(edits):
            with self.subTest(number=number):
                info = copy.deepcopy(self.info)
                edit(info)
                with self.assertRaises(EnvironmentRejected):
                    safety.validate_linux_container(self.m, "worker", info)

    def test_network_owner_internal_and_membership(self):
        info = {
            "Id": "net-id",
            "Name": "test-net",
            "Driver": "bridge",
            "Internal": True,
            "Labels": self.labels,
            "Containers": {"worker-id": {}, "pg-id": {}, "redis-id": {}},
        }
        safety.validate_network(self.m, info)
        for field, value in [
            ("Id", "foreign"),
            ("Internal", False),
            ("Containers", {"foreign": {}}),
        ]:
            bad = {**info, field: value}
            with self.assertRaises(EnvironmentRejected):
                safety.validate_network(self.m, bad)

    def test_linux_profile_never_accepts_windows_bypass(self):
        with patch.object(safety.os, "name", "nt"):
            with self.assertRaises(EnvironmentRejected):
                safety.resources_local({"profile": "linux-prefork"})

    def test_foreign_and_reused_pid_cannot_reach_kill(self):
        main = {"pid": 100, "ppid": 1, "pgid": 100, "start_ticks": "11"}
        foreign = {"pid": 200, "ppid": 9, "pgid": 200, "start_ticks": "22"}
        with (
            patch.object(
                safety,
                "process_identity",
                side_effect=lambda pid: main if pid == 100 else foreign,
            ),
            patch.object(safety.os, "kill") as kill,
            patch.object(safety.os, "killpg", create=True) as group,
        ):
            with self.assertRaises(EnvironmentRejected):
                safety.checked_kill(main, foreign)
            kill.assert_not_called()
            group.assert_not_called()
        with (
            patch.object(
                safety, "process_identity", return_value={**main, "start_ticks": "new"}
            ),
            patch.object(safety.os, "kill") as kill,
        ):
            with self.assertRaises(EnvironmentRejected):
                safety.checked_kill(main, main)
            kill.assert_not_called()

    def test_docker_desktop_mount_normalization_is_exact(self):
        self.assertEqual(
            safety.mount_source("/run/desktop/mnt/host/c/owned/code"), "c:/owned/code"
        )
        self.assertNotEqual(
            safety.mount_source("C:/owned/code-other"),
            safety.mount_source("C:/owned/code"),
        )
