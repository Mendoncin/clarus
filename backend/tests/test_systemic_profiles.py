"""S-51 and S-50 controls: no service destruction and no required services."""

import copy
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

from . import systemic_support as safety
from .systemic_ci import CI_IMAGES, validate_ci_container
from .systemic_evidence import assertion_detected
from .systemic_profiles import probe_port, require_chrome, require_integrations
from .systemic_provider import FakeOpenAI


class ProviderTraceTests(unittest.TestCase):
    def test_concurrent_complete_records_are_serialized(self):
        from . import systemic_provider as provider

        first_write, release, second_attempt, second_open = [
            threading.Event() for _ in range(4)
        ]
        lock = threading.Lock()
        original_open = Path.open
        errors = []

        class ObservedLock:
            def __enter__(self):
                if threading.current_thread().name == "trace-second":
                    second_attempt.set()
                lock.acquire()

            def __exit__(self, *args):
                lock.release()

        class DelayedStream:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.stream.close()

            def write(self, data):
                if threading.current_thread().name == "trace-first":
                    midpoint = len(data) // 2
                    self.stream.write(data[:midpoint])
                    self.stream.flush()
                    first_write.set()
                    if not release.wait(5):
                        raise AssertionError("trace control release deadline")
                    self.stream.write(data[midpoint:])
                else:
                    second_open.set()
                    self.stream.write(data)

        def opened(path, *args, **kwargs):
            return DelayedStream(original_open(path, *args, **kwargs))

        def write(name):
            try:
                provider.record("generation", {"input": name * 1000})
            except BaseException as error:
                errors.append(error)

        with tempfile.TemporaryDirectory(prefix="bk023-trace-") as directory:
            before = len(provider.CALLS)
            with (
                patch.dict(os.environ, MEDIA_ROOT=str(Path(directory) / "media")),
                patch.object(provider, "_RECORD_LOCK", ObservedLock()),
                patch.object(Path, "open", opened),
            ):
                first = threading.Thread(target=write, args=("A",), name="trace-first")
                second = threading.Thread(
                    target=write, args=("B",), name="trace-second"
                )
                try:
                    first.start()
                    self.assertTrue(first_write.wait(5))
                    second.start()
                    self.assertTrue(
                        second_attempt.wait(5), "TRACE_WRITER_LOCK_NOT_EXERCISED"
                    )
                    self.assertFalse(second_open.is_set(), "TRACE_RECORD_INTERLEAVED")
                finally:
                    release.set()
                    first.join(5)
                    if second.ident is not None:
                        second.join(5)
            self.assertFalse(errors)
            self.assertFalse(first.is_alive() or second.is_alive())
            rows = [
                json.loads(line)
                for line in (Path(directory) / f"provider-{os.getpid()}.jsonl")
                .read_text()
                .splitlines()
            ]
            self.assertEqual([row["input"] for row in rows], ["A" * 1000, "B" * 1000])
            del provider.CALLS[before:]


class ProfilePreflightTests(unittest.TestCase):
    def test_required_integration_variable_missing_or_crossed_fails(self):
        env = {
            "BK023_BROKER": "redis://127.0.0.1:19902/0",
            "BK023_CACHE": "redis://127.0.0.1:19902/1",
        }
        for extra in (
            {},
            {"CLARUS_INTEGRATION_BROKER_URL": env["BK023_BROKER"]},
            {
                "CLARUS_INTEGRATION_BROKER_URL": env["BK023_BROKER"],
                "CLARUS_SECURITY_TEST_CACHE_URL": env["BK023_BROKER"],
            },
        ):
            with (
                self.subTest(extra=extra),
                self.assertRaises(safety.EnvironmentRejected),
            ):
                require_integrations(env | extra)

    def test_chrome_missing_is_explicit(self):
        with (
            patch("shutil.which", return_value=None),
            self.assertRaisesRegex(safety.EnvironmentRejected, "Chrome unavailable"),
        ):
            require_chrome({"CLARUS_BROWSER": "/nonexistent/owned-chrome"})

    def test_port_probe_refuses_active_listeners(self):
        for address in ("127.0.0.1", "0.0.0.0"):
            with self.subTest(address=address), socket.socket() as listener:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind((address, 0))
                listener.listen(1)
                with self.assertRaises(OSError):
                    probe_port(listener.getsockname()[1])

    @unittest.skipUnless(sys.platform == "linux", "Linux TIME_WAIT semantics")
    def test_port_probe_ignores_time_wait(self):
        with socket.socket() as listener:
            # The smoke HTTP servers also set this option.
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            port = listener.getsockname()[1]
            with socket.create_connection(("127.0.0.1", port), timeout=5) as client:
                accepted, _ = listener.accept()
                # The server side closes first, so its port enters TIME_WAIT.
                accepted.close()
                self.assertEqual(client.recv(1), b"")
        with socket.socket() as strict, self.assertRaises(OSError):
            strict.bind(("127.0.0.1", port))
        probe_port(port)

    def test_unavailable_postgres_before_callback(self):
        import psycopg

        callback = Mock()
        with socket.socket() as closed:
            closed.bind(("127.0.0.1", 0))
            m = {"pg_port": closed.getsockname()[1], "run": "a" * 32}
            with (
                patch.object(safety, "resources", return_value=m),
                patch("openai.OpenAI", FakeOpenAI),
                patch("tests.systemic_provider.network_installed", return_value=True),
                self.assertRaises(psycopg.OperationalError),
            ):
                safety.guarded(callback)
        callback.assert_not_called()

    def test_unavailable_redis_and_invalid_sentinel_before_callback(self):
        m = {
            "pg_port": 19901,
            "redis_port": 19902,
            "run": "a" * 32,
            "pg_system_id": "pg-owned",
            "redis_run_id": "redis-owned",
        }
        for failure in ("unavailable", "sentinel", "identity"):
            connection = MagicMock()
            cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
            cursor.fetchone.side_effect = [
                ("pg-owned",),
                ("vector",),
                ("bk023", "bk023"),
            ]
            client = MagicMock()
            client.info.return_value = {
                "run_id": "foreign" if failure == "identity" else "redis-owned"
            }
            client.get.return_value = b"foreign"
            if failure == "unavailable":
                client.info.side_effect = ConnectionRefusedError(
                    "owned Redis unavailable"
                )
            callback = Mock()
            with (
                self.subTest(failure=failure),
                patch.object(safety, "resources", return_value=m),
                patch("openai.OpenAI", FakeOpenAI),
                patch("tests.systemic_provider.network_installed", return_value=True),
                patch("psycopg.connect", return_value=connection),
                patch("redis.Redis", return_value=client),
                self.assertRaises(
                    ConnectionRefusedError
                    if failure == "unavailable"
                    else safety.EnvironmentRejected
                ),
            ):
                safety.guarded(callback)
            callback.assert_not_called()

    def test_invalid_manifest_cannot_reach_services(self):
        with tempfile.TemporaryDirectory(prefix="bk023-invalid-") as directory:
            path = Path(directory) / "manifest.json"
            path.write_text('{"run":')
            with (
                patch.object(safety, "docker") as inspect,
                self.assertRaises(json.JSONDecodeError),
            ):
                safety.configure(path)
            inspect.assert_not_called()

    def test_ci_rejects_foreign_shared_and_persistent_services(self):
        m = {
            "pg_id": "a" * 64,
            "ci_owner": "123-1-r2",
            "network_id": "n" * 64,
            "pg_port": 19901,
        }
        good = {
            "Id": m["pg_id"],
            "Config": {
                "Image": CI_IMAGES["pg"],
                "Labels": {
                    "clarus.bk023.ci-owner": m["ci_owner"],
                    "clarus.bk023.disposable": "true",
                },
            },
            "State": {"Running": True},
            "HostConfig": {"Tmpfs": {"/var/lib/postgresql": ""}},
            "Mounts": [],
            "NetworkSettings": {
                "Networks": {"owned": {"NetworkID": m["network_id"]}},
                "Ports": {"5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": "19901"}]},
            },
        }
        validate_ci_container(m, "pg", good)
        for kind in ("id", "owner", "volume", "network", "port"):
            info = copy.deepcopy(good)
            if kind == "id":
                info["Id"] = "b" * 64
            if kind == "owner":
                info["Config"]["Labels"]["clarus.bk023.ci-owner"] = "other"
            if kind == "volume":
                info["Mounts"] = [{"Type": "volume"}]
            if kind == "network":
                info["NetworkSettings"]["Networks"]["owned"]["NetworkID"] = "other"
            if kind == "port":
                info["NetworkSettings"]["Ports"]["5432/tcp"][0]["HostIp"] = "0.0.0.0"
            with self.subTest(kind=kind), self.assertRaises(safety.EnvironmentRejected):
                validate_ci_container(m, "pg", info)

    def test_printed_source_marker_cannot_detect_mutation(self):
        # Exercise real pytest reports for the original P3 false-positive risk.
        with tempfile.TemporaryDirectory(prefix="bk023-assertion-") as directory:
            root = Path(directory)
            test = root / "test_probe.py"
            test.write_text(
                'def test_probe():\n    expected = "MARKER_IN_SOURCE"\n    print(expected)\n    assert False, "DIFFERENT_ASSERTION"\n'
            )
            ini = root / "pytest.ini"
            ini.write_text("[pytest]\n")
            result = root / "result.json"
            args = ["-c", str(ini), "--noconftest", "--tb=short", str(test)]
            script = (
                "import pytest;from tests.systemic_evidence import PytestEvidence;raise SystemExit(pytest.main("
                + repr(args)
                + ",plugins=[PytestEvidence("
                + repr(str(result))
                + ")]))"
            )
            process = subprocess.run(
                [sys.executable, "-c", script],
                env=dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1"),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(process.returncode, 1)
            data = json.loads(result.read_text())
            self.assertFalse(assertion_detected(data, "MARKER_IN_SOURCE"))
            self.assertTrue(assertion_detected(data, "DIFFERENT_ASSERTION"))
