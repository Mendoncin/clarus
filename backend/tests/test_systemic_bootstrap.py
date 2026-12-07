"""Focused review regressions: atomic readiness and explicit runner profiles."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from . import systemic_support as support
from .run_systemic import configure_profile
from .systemic_provider import FakeOpenAI


class ReadinessTests(unittest.TestCase):
    def test_delayed_partial_write_is_never_published(self):
        for existing in (False, True):
            with self.subTest(existing=existing), tempfile.TemporaryDirectory() as root:
                destination = Path(root) / "worker-queue-123.ready"
                previous = {"pid": 12, "queue": "previous"}
                payload = {"pid": 123, "queue": "exclusive-queue"}
                if existing:
                    destination.write_text(json.dumps(previous))
                partial, finish = threading.Event(), threading.Event()
                errors = []

                def delayed_dump(value, stream):
                    stream.write('{"pid":')
                    stream.flush()
                    partial.set()
                    if not finish.wait(5):
                        raise AssertionError("control release deadline")
                    stream.write('123,"queue":"exclusive-queue"}')

                def writer():
                    try:
                        support.publish_ready(destination, payload)
                    except BaseException as error:
                        errors.append(error)

                with patch.object(support.json, "dump", delayed_dump):
                    thread = threading.Thread(target=writer)
                    thread.start()
                    try:
                        self.assertTrue(partial.wait(5))
                        temporary = list(Path(root).glob("*.tmp"))
                        self.assertEqual(len(temporary), 1)
                        with self.assertRaises(json.JSONDecodeError):
                            json.loads(temporary[0].read_text())
                        # The window is held open deterministically by Events.
                        for _ in range(100):
                            if existing:
                                self.assertEqual(
                                    json.loads(destination.read_text()), previous
                                )
                            else:
                                self.assertFalse(destination.exists())
                    finally:
                        finish.set()
                        thread.join(5)
                self.assertFalse(thread.is_alive())
                self.assertEqual(errors, [])
                self.assertEqual(json.loads(destination.read_text()), payload)
                self.assertEqual(list(Path(root).glob("*.tmp")), [])

    def test_failed_write_or_replace_removes_temporary_and_preserves_previous(self):
        for target in ("dump", "replace"):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as root:
                destination = Path(root) / "worker.ready"
                destination.write_text('{"pid":12,"queue":"old"}')
                owner = support.json if target == "dump" else support.os
                with patch.object(
                    owner, target, side_effect=OSError("injected failure")
                ):
                    with self.assertRaises(OSError):
                        support.publish_ready(destination, {"pid": 123, "queue": "new"})
                self.assertEqual(
                    json.loads(destination.read_text()), {"pid": 12, "queue": "old"}
                )
                self.assertEqual(list(Path(root).glob("*.tmp")), [])


class ProfileTests(unittest.TestCase):
    def preflight_with(self, regression, factory):
        with (
            patch.dict(os.environ, {"BK023_EAGER": "1"}),
            patch.object(
                support,
                "resources",
                return_value={
                    "pg_port": 19901,
                    "run": "owner",
                    "pg_system_id": "pg",
                    "redis_port": 19902,
                    "redis_run_id": "redis",
                },
            ),
            patch("openai.OpenAI", factory),
            patch("tests.systemic_provider.network_installed", return_value=True),
            patch("psycopg.connect") as connect,
            patch("redis.Redis") as redis_client,
        ):
            configure_profile(regression)
            if not regression:
                self.assertNotIn("BK023_EAGER", os.environ)
            cursor = connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
            cursor.fetchone.side_effect = [("pg",), ("vector",), ("bk023", "bk023")]
            redis_client.return_value.info.return_value = {"run_id": "redis"}
            redis_client.return_value.get.return_value = b"owner"
            return support.preflight()

    def test_normal_profile_requires_official_fake_after_inherited_eager(self):
        self.assertEqual(self.preflight_with(False, FakeOpenAI)["pg_system_id"], "pg")
        with self.assertRaisesRegex(support.EnvironmentRejected, "provider/network"):
            self.preflight_with(False, Mock())

    def test_regression_profile_accepts_historical_sdk_mock_only(self):
        self.assertEqual(self.preflight_with(True, Mock())["redis_run_id"], "redis")
        with self.assertRaises(support.EnvironmentRejected):
            self.preflight_with(True, object)

    def test_both_profiles_block_external_and_unapproved_local_network(self):
        for regression in (False, True):
            code = """
import socket
from tests.run_systemic import configure_profile
from tests.systemic_provider import install
configure_profile(REGRESSION)
install({"pg_port":19901,"redis_port":19902})
for target in [("api.openai.com",443),("203.0.113.1",443),("127.0.0.1",19903)]:
    try:
        socket.create_connection(target,timeout=0.1)
    except PermissionError:
        continue
    raise AssertionError("network guard missing")
print("blocked")
""".replace("REGRESSION", repr(regression))
            env = dict(
                os.environ,
                BK023_EAGER="1",
                PYTHONPATH=str(Path(__file__).resolve().parents[1]),
            )
            result = subprocess.run(
                [sys.executable, "-c", code],
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("blocked", result.stdout)
