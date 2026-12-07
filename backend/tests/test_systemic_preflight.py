"""S-51 safety tests: fakes only; never destroy a real service."""

import copy
import json
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import Mock, patch

from . import systemic_support as safety


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.run = uuid.uuid4().hex
        self.temp = tempfile.TemporaryDirectory(prefix="unused-")
        self.root = Path(tempfile.gettempdir()) / ("clarus-bk023-" + self.run)
        self.root.mkdir()
        (self.root / "media").mkdir()
        (self.root / "owner").write_text(self.run)
        self.m = {
            "run": self.run,
            "root": str(self.root),
            "pg_port": 19901,
            "redis_port": 19902,
            "pg_id": "pg-id",
            "redis_id": "redis-id",
        }
        self.env = dict(
            DB_HOST="127.0.0.1",
            DB_PORT="19901",
            DB_USER="bk023",
            DB_PASSWORD=self.run,
            DB_NAME="bk023",
            MEDIA_ROOT=str(self.root / "media"),
            OPENAI_API_KEY="bk023-synthetic-only",
            BK023_BROKER="redis://127.0.0.1:19902/0",
            BK023_CACHE="redis://127.0.0.1:19902/1",
        )

    def tearDown(self):
        (self.root / "owner").unlink(missing_ok=True)
        (self.root / "media").rmdir()
        self.root.rmdir()
        self.temp.cleanup()

    def info(self, kind):
        image, port, target = (
            ("pgvector/pgvector:pg18", "5432/tcp", "/var/lib/postgresql")
            if kind == "pg"
            else ("redis:7.4.11", "6379/tcp", "/data")
        )
        return {
            "Id": self.m[kind + "_id"],
            "Name": f"/bk023-{kind}-{self.run}",
            "Config": {
                "Image": image,
                "Labels": {
                    "clarus.bk023.owner": self.run,
                    "clarus.bk023.disposable": "true",
                },
            },
            "State": {"Running": True},
            "HostConfig": {"NetworkMode": "bridge", "Tmpfs": {target: ""}},
            "Mounts": [],
            "NetworkSettings": {
                "Ports": {
                    port: [
                        {"HostIp": "127.0.0.1", "HostPort": str(self.m[kind + "_port"])}
                    ]
                }
            },
        }

    def test_valid_owned_resources(self):
        with (
            patch.dict(os.environ, self.env, clear=True),
            patch.object(
                safety,
                "docker",
                side_effect=lambda _, ident: json.dumps(
                    [self.info("pg" if ident == "pg-id" else "redis")]
                ),
            ),
        ):
            self.assertEqual(safety.resources(self.m), self.m)

    def test_unidentified_database(self):
        self.env["DB_NAME"] = "test_production"
        with self.assertRaisesRegex(safety.EnvironmentRejected, "database identity"):
            safety.validate_config(self.m, self.env)

    def test_suspicious_host(self):
        self.env["DB_HOST"] = "institution.example"
        with self.assertRaisesRegex(safety.EnvironmentRejected, "DB_HOST"):
            safety.validate_config(self.m, self.env)

    def test_missing_variable(self):
        del self.env["DB_HOST"]
        with self.assertRaises(safety.EnvironmentRejected):
            safety.validate_config(self.m, self.env)

    def test_broker_cache_same_database(self):
        self.env["BK023_CACHE"] = self.env["BK023_BROKER"]
        with self.assertRaises(safety.EnvironmentRejected):
            safety.validate_config(self.m, self.env)

    def test_media_outside_owned_root(self):
        self.env["MEDIA_ROOT"] = tempfile.gettempdir()
        with self.assertRaises(safety.EnvironmentRejected):
            safety.validate_config(self.m, self.env)

    def test_missing_ownership(self):
        (self.root / "owner").write_text("someone-else")
        with self.assertRaises(safety.EnvironmentRejected):
            safety.validate_config(self.m, self.env)

    def test_redis_not_disposable(self):
        info = self.info("redis")
        info["Config"]["Labels"].pop("clarus.bk023.disposable")
        with self.assertRaisesRegex(safety.EnvironmentRejected, "disposable"):
            safety.validate_container(self.m, "redis", info)

    def test_shared_mount_and_wrong_identity_rejected(self):
        for kind in ("pg", "redis"):
            for alteration in ("mount", "id", "bind"):
                info = copy.deepcopy(self.info(kind))
                if alteration == "mount":
                    info["Mounts"] = [{"Type": "volume", "Destination": "/data"}]
                elif alteration == "id":
                    info["Id"] = "other"
                else:
                    next(iter(info["NetworkSettings"]["Ports"].values()))[0][
                        "HostIp"
                    ] = "0.0.0.0"
                with (
                    self.subTest(kind=kind, alteration=alteration),
                    self.assertRaises(safety.EnvironmentRejected),
                ):
                    safety.validate_container(self.m, kind, info)

    def test_fake_missing(self):
        for regression in ("0", "1"):
            with (
                self.subTest(regression=regression),
                patch.dict(os.environ, {"BK023_EAGER": regression}),
                patch.object(safety, "resources", return_value=self.m),
                patch("openai.OpenAI", object),
                patch("tests.systemic_provider.network_installed", return_value=True),
            ):
                with self.assertRaisesRegex(
                    safety.EnvironmentRejected, "provider/network"
                ):
                    safety.preflight()

    def test_rejection_prevents_destructive_callback(self):
        destructive = Mock()
        with patch.object(
            safety, "preflight", side_effect=safety.EnvironmentRejected("unowned")
        ):
            with self.assertRaises(safety.EnvironmentRejected):
                safety.guarded(destructive)
        destructive.assert_not_called()
