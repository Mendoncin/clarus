"""Local backup, diagnostics, artifact and deploy fault qualification."""

import base64
import io
import json
import os
import runpy
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import boto3
from botocore.exceptions import ClientError
from moto import mock_aws
from yaml import YAMLError

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "ops/deploy"), str(ROOT / "ops/backup")]
import artifact  # noqa: E402
import deployment  # noqa: E402
import documents  # noqa: E402
import restore  # noqa: E402
from host import STACK, Host  # noqa: E402

SOURCE, RECOVERY = "clarus-test-documents", "clarus-test-recovery"
KEY = "d/s3/" + "a" * 20 + "/1/1/" + "b" * 32
ENV = "staging"
REFERENCE = "c" * 64
TARGET = "sha256:" + "b" * 64
OPERATION = "d" * 32


class Backup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="clarus-copy-")
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name)
        no_network = patch(
            "botocore.httpsession.URLLib3Session.send",
            side_effect=AssertionError("network access outside Moto"),
        )
        no_network.start()
        self.addCleanup(no_network.stop)
        moto = mock_aws(config={"core": {"service_whitelist": ["s3"]}})
        moto.start()
        self.addCleanup(moto.stop)
        self.client = boto3.client("s3", region_name="us-east-1")
        self.client.create_bucket(Bucket=SOURCE)
        self.client.create_bucket(Bucket=RECOVERY)
        self.seed(KEY)
        self.adapter = self

    def seed(self, key, content=b"synthetic bytes", declared=None):
        self.client.put_object(
            Bucket=SOURCE,
            Key=key,
            Body=content,
            Metadata={
                "clarus-owner": "b" * 32,
                "clarus-sha256": declared or documents.digest(content),
            },
        )

    def get_paginator(self, name):
        test = self

        class SourceOnly:
            @staticmethod
            def paginate(**args):
                test.assertEqual(args["Bucket"], SOURCE)
                return test.client.get_paginator(name).paginate(**args)

        return SourceOnly()

    def get_object(self, **args):
        self.assertEqual(args["Bucket"], SOURCE)
        self.assertIn("IfMatch", args)
        return self.client.get_object(**args)

    def put_object(self, **args):
        self.assertEqual(args["Bucket"], RECOVERY)
        self.assertEqual(args["IfNoneMatch"], "*")
        self.assertEqual(
            args["ChecksumSHA256"],
            base64.b64encode(bytes.fromhex(documents.digest(args["Body"]))).decode(),
        )
        return self.client.put_object(**args)

    def copy(self, **options):
        return documents.copy(
            self.adapter, ENV, SOURCE, RECOVERY, self.state, **options
        )

    def inspect_copy(self, value):
        return restore.generation(self.client, ENV, RECOVERY, value["generation"])

    def test_complete_repeat_and_preserve(self):
        original = self.copy()
        info = self.inspect_copy(original)
        next_copy = self.copy()
        self.assertNotEqual(original["generation"], next_copy["generation"])
        self.assertEqual(info, self.inspect_copy(original))
        proof = self.state / "last-completed.json"
        self.assertEqual(json.loads(proof.read_bytes()), next_copy)
        self.assertEqual(info[2][KEY]["sha256"], documents.digest(b"synthetic bytes"))
        with self.assertRaises(ClientError):
            documents.checked_put(self, RECOVERY, info[2][KEY]["object"], b"overwrite")

    def test_interruption_restarts_without_accepting_incomplete(self):
        previous = self.copy()
        with patch.object(self, "put_object", wraps=self.put_object) as original:

            def interrupt(**request):
                if request["Key"].endswith("/inventory.json"):
                    raise KeyboardInterrupt
                return self.client.put_object(**request)

            original.side_effect = interrupt
            with self.assertRaises(KeyboardInterrupt):
                self.copy()
        (incomplete,) = [
            path
            for path in self.state.iterdir()
            if path.is_dir() and path.name != previous["generation"]
        ]
        self.assertTrue((incomplete / "acknowledged.jsonl").exists())
        self.assertFalse((incomplete / "completed.json").exists())
        with self.assertRaises(ClientError):
            restore.generation(self.client, ENV, RECOVERY, incomplete.name)
        self.assertEqual(
            json.loads((self.state / "last-completed.json").read_bytes()), previous
        )
        self.assertEqual(self.inspect_copy(self.copy())[1]["object_count"], 1)
        self.inspect_copy(previous)

    def test_missing_and_incompatible_objects(self):
        original = self.copy()
        get = self.get_object

        def missing(**request):
            self.client.delete_object(Bucket=SOURCE, Key=KEY)
            return get(**request)

        with (
            patch.object(self, "get_object", side_effect=missing),
            self.assertRaises(documents.SourceChanged),
        ):
            self.copy()
        self.seed(KEY, b"incompatible", "a" * 64)
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            self.copy()
        self.inspect_copy(original)
        self.assertEqual(
            json.loads((self.state / "last-completed.json").read_bytes()), original
        )

    def test_unit_retries_concurrent_upload_and_delete_without_reusing_generations(
        self,
    ):
        previous = self.copy()
        previous_objects = self.inspect_copy(previous)
        new = KEY + "-new"
        get = self.get_object
        calls = 0

        def concurrent(**request):
            nonlocal calls
            calls += 1
            if calls == 1:
                self.seed(new)
            if calls == 2:
                self.client.delete_object(Bucket=SOURCE, Key=KEY)
            return get(**request)

        unit = (ROOT / "ops/timers/clarus-document-backup.service").read_text()
        self.assertIn("--retries 3 --retain-30-days", unit)
        with (
            patch.object(self, "get_object", side_effect=concurrent),
            patch.object(documents.time, "sleep") as wait,
        ):
            latest = self.copy(retries=3)
        self.assertEqual([call.args for call in wait.call_args_list], [(30,), (60,)])
        self.assertEqual(set(self.inspect_copy(latest)[2]), {new})
        self.assertEqual(self.inspect_copy(previous), previous_objects)
        failed = {p.name for p in self.state.iterdir() if p.is_dir()} - {
            latest["generation"],
            previous["generation"],
        }
        self.assertEqual(len(failed), 2)
        for name in failed:
            self.assertFalse((self.state / name / "completed.json").exists())
            with self.assertRaises(ClientError):
                restore.generation(self.client, ENV, RECOVERY, name)

    def test_retry_exhaustion_and_integrity_failure_preserve_last_completed(self):
        previous = self.copy()
        get = self.get_object

        def delete(**request):
            self.client.delete_object(Bucket=SOURCE, Key=KEY)
            try:
                return get(**request)
            finally:
                self.seed(KEY)

        def pause(_):
            # The lock covers all attempts, including the delay and retention.
            with self.assertRaises(BlockingIOError):
                self.copy(retention=True)

        with (
            patch.object(self, "get_object", side_effect=delete) as deleted,
            patch.object(documents.time, "sleep", side_effect=pause) as wait,
            self.assertRaises(documents.SourceChanged),
        ):
            self.copy(retries=3)
        self.assertEqual(deleted.call_count, 4)
        self.assertEqual(
            [call.args for call in wait.call_args_list], [(30,), (60,), (120,)]
        )
        self.assertEqual(len(list(self.state.glob("*/started.json"))), 5)
        self.assertEqual(len(list(self.state.glob("*/completed.json"))), 1)
        self.seed(KEY, b"damaged", "a" * 64)
        with (
            patch.object(documents.time, "sleep") as wait,
            self.assertRaisesRegex(ValueError, "digest mismatch"),
        ):
            self.copy(retries=3)
        wait.assert_not_called()
        denial = ClientError({"Error": {"Code": "AccessDenied"}}, "GetObject")
        with (
            patch.object(self, "get_object", side_effect=denial) as refused,
            patch.object(documents.time, "sleep") as wait,
            self.assertRaises(ClientError),
        ):
            self.copy(retries=3)
        refused.assert_called_once()
        wait.assert_not_called()
        self.assertEqual(
            json.loads((self.state / "last-completed.json").read_bytes()), previous
        )
        self.inspect_copy(previous)

    def test_retention_preserves_held_latest_unknown_and_unrelated_files(self):
        early = datetime.now(timezone.utc) - timedelta(days=31)
        with patch.object(documents, "now", return_value=early.isoformat()):
            stale, escaped, held, uncertain, latest = (
                self.state / self.copy()["generation"] for _ in range(5)
            )
        for directory in (stale, escaped, held, uncertain, latest):
            for name in documents.PRIVATE_INVENTORIES:
                p = directory / name
                p.chmod(0o600)
                os.utime(p, (early.timestamp(), early.timestamp()))
        foreign = self.state / ("0" * 32)
        foreign.mkdir(mode=0o700)
        (foreign / "source.json").write_text("unknown")
        other = stale / "operator-evidence.json"
        other.write_text("preserve")
        (held / "retain").touch()
        (uncertain / "completed.json").unlink()
        with tempfile.TemporaryDirectory() as outside:
            moved = escaped.rename(Path(outside) / escaped.name)
            escaped.symlink_to(moved, target_is_directory=True)
            (stale / "source.json").unlink()
            (stale / "source.json").symlink_to(other)
            self.copy(retention=True)
            self.assertTrue((moved / "inventory.json").exists())
        self.assertFalse((stale / "inventory.json").exists())
        self.assertFalse((stale / "acknowledged.jsonl").exists())
        self.assertTrue((stale / "source.json").is_symlink())
        self.assertEqual(other.read_text(), "preserve")
        self.assertTrue((stale / "completed.json").exists())
        self.assertEqual((foreign / "source.json").read_text(), "unknown")
        for directory in (held, uncertain, latest):
            self.assertTrue((directory / "inventory.json").exists())
            restore.generation(self.client, ENV, RECOVERY, directory.name)

    def test_recovery_bytes_and_checksum_receipt(self):
        previous = self.copy()
        info = self.inspect_copy(previous)
        saved = info[2][KEY]
        self.client.put_object(
            Bucket=RECOVERY,
            Key=saved["object"],
            Body=b"x" * saved["size"],
            Metadata=saved["metadata"],
            ContentType=saved["content_type"],
        )
        self.client.create_bucket(Bucket="clarus-new-restore")
        with self.assertRaisesRegex(ValueError, "integrity mismatch"):
            restore.restore_objects(
                self.client, self.client, RECOVERY, "clarus-new-restore", info
            )
        with (
            patch.object(self, "put_object", return_value={}),
            self.assertRaisesRegex(ValueError, "checksum"),
        ):
            self.copy()


class ComposeSource(unittest.TestCase):
    def test_only_the_single_actual_service_declaration_controls_env_file(self):
        source = (ROOT / "ops/compose.yaml").read_text()
        lab = runpy.run_path(str(ROOT / "tools/ci/ops-lab.py"))
        declaration = "    env_file: [{path: /run/clarus/live/api.env, format: raw, required: false}]"

        def check(text):
            return lab["env_file"](
                lab["compose_source"](text),
                "api",
                "/run/clarus/live/api.env",
                "/lab/api.env",
            )

        self.assertEqual(
            check(source),
            [{"path": "/lab/api.env", "format": "raw", "required": False}],
        )
        self.assertEqual(source.count(declaration), 1)
        drift = source.replace(declaration, declaration.replace(", format: raw", ""))
        shadow = f"x-shadow:\n  api:\n{declaration}\n"
        for mutant in (
            drift,
            shadow + drift,
            drift + "\n---\nservices:\n  api:\n" + declaration + "\n",
            source + "\n---\n{}\n",
            source.replace(declaration, declaration + "\n" + declaration),
            source + "\nservices: {}\n",
        ):
            with (
                self.subTest(mutant=mutant[:100]),
                self.assertRaises((ValueError, YAMLError)),
            ):
                check(mutant)


class Bundle(unittest.TestCase):
    def setUp(self):
        self.files = {
            name: (
                0o755 if name in artifact.EXECUTABLE else 0o644,
                (
                    ROOT
                    / (
                        name.replace("ops/", "deploy/", 1)
                        if name
                        in {"ops/postgres/grants.sql", "ops/postgres/defaults.sql"}
                        else name
                    )
                ).read_bytes(),
            )
            for name in artifact.PATHS
        }
        self.bundle = artifact.make_tar(self.files)
        self.manifest = {
            "format": artifact.FORMAT,
            "commit": "a" * 40,
            "tree": "b" * 40,
            "contract": {
                "version": artifact.CONTRACT,
                "sha256": artifact.CONTRACT_SHA256,
            },
            "image": TARGET,
            "version": "qualification",
            "created": "2026-12-26T00:00:00Z",
            "bundle": self.describe(self.bundle),
            "third_party": artifact.third_party(self.files["ops/compose.yaml"][1]),
            "migrations": {
                "documents.0010_example": {
                    "module": "apps.documents.migrations.0010_example",
                    "sha256": "d" * 64,
                },
            },
        }

    def describe(self, data):
        return {
            "sha256": artifact.sha(data),
            "size": len(data),
            "media_type": artifact.MEDIA_TYPE,
            "files": artifact.describe(self.files),
        }

    def test_deterministic_bundle_extraction_and_modes(self):
        self.assertEqual(
            self.bundle, artifact.make_tar(dict(reversed(list(self.files.items()))))
        )
        raw = artifact.json_bytes(self.manifest)
        self.assertEqual(
            artifact.validate_manifest(raw, artifact.sha(raw)), self.manifest
        )
        files = artifact.validate_tar(self.bundle, self.manifest)
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "release"
            artifact.extract(files, destination)
            artifact.verify_extracted(files, destination)
            with self.assertRaises(FileExistsError):
                artifact.extract(files, destination)
            (destination / "ops/diagnose").chmod(0o644)
            with self.assertRaisesRegex(ValueError, "changed"):
                artifact.verify_extracted(files, destination)

    def test_manifest_and_bundle_tampering(self):
        raw = artifact.json_bytes(self.manifest)
        with self.assertRaisesRegex(ValueError, "trust reference"):
            artifact.validate_manifest(raw, "e" * 64)
        self.manifest["contract"]["sha256"] = "a" * 64
        raw = artifact.json_bytes(self.manifest)
        with self.assertRaisesRegex(ValueError, "source contract"):
            artifact.validate_manifest(raw, artifact.sha(raw))
        with self.assertRaisesRegex(ValueError, "bundle digest"):
            artifact.validate_tar(self.bundle + b"y", self.manifest)
        for name, kind in (
            ("../private", tarfile.REGTYPE),
            ("/absolute", tarfile.REGTYPE),
            ("ops/diagnose", tarfile.SYMTYPE),
            ("ops/credentials", tarfile.REGTYPE),
        ):
            with self.subTest(name=name, kind=kind):
                holder = io.BytesIO()
                with tarfile.open(fileobj=holder, mode="w") as archive:
                    item = tarfile.TarInfo(name)
                    item.type = kind
                    archive.addfile(item)
                mutated = holder.getvalue()
                manifest = dict(self.manifest, bundle=self.describe(mutated))
                with self.assertRaisesRegex(ValueError, "unexpected tar"):
                    artifact.validate_tar(mutated, manifest)
        wrong = deepcopy(self.manifest)
        wrong["bundle"]["files"]["ops/diagnose"]["sha256"] = "a" * 64
        with self.assertRaisesRegex(ValueError, "file digest"):
            artifact.validate_tar(self.bundle, wrong)

    def test_release_builder_with_committed_baseline_and_draft_operational_files(self):
        # Exercise the real builder without making a commit. Existing Git
        # objects are read normally; the uncommitted ops entries are fixtures.
        build = runpy.run_path(str(ROOT / "tools/ci/release.py"))["build"]
        real_git = build.__globals__["git"]
        revision = real_git("rev-parse", "HEAD").decode().strip()
        tree = real_git("rev-parse", revision + "^{tree}").decode().strip()
        policies = build.__globals__["POLICIES"]
        existing = real_git("ls-tree", "-rz", revision).split(b"\0")
        entries = [
            line
            for line in existing
            if line and not line.split(b"\t", 1)[1].startswith(b"ops/")
        ]
        objects = {}
        for path, (mode, raw) in self.files.items():
            if path in policies.values():
                continue
            oid = artifact.sha(raw)
            objects[oid] = raw
            entries.append(f"100{mode:o} blob {oid}\t{path}".encode())

        def git(*args):
            if args[0] == "ls-tree":
                return b"\0".join(entries) + b"\0"
            if args[:2] == ("cat-file", "blob") and args[-1] in objects:
                return objects[args[-1]]
            return real_git(*args)

        migrations = {
            "auth.0001_initial": {
                "module": "django.contrib.auth.migrations.0001_initial",
                "sha256": "a" * 64,
            }
        }
        for line in existing:
            if not line:
                continue
            header, path = line.decode().split("\t", 1)
            match = artifact.MIGRATION.fullmatch(path)
            if match:
                name = ".".join(match.groups())
                migrations[name] = {
                    "module": path.removeprefix("backend/")
                    .removesuffix(".py")
                    .replace("/", "."),
                    "sha256": artifact.sha(
                        real_git("cat-file", "blob", header.split()[-1])
                    ),
                }
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(
                build.__globals__,
                {"git": git, "image_migrations": lambda *args: migrations},
            ),
        ):
            first = Path(temp) / "first"
            second = Path(temp) / "second"
            args = (
                revision,
                "registry.example/clarus",
                TARGET,
                "development",
                "2026-12-26T00:00:00Z",
            )
            fingerprint = build(*args, first)
            self.assertEqual(build(*args, second), fingerprint)
            self.assertEqual(
                (first / "operations.tar").read_bytes(),
                (second / "operations.tar").read_bytes(),
            )
            manifest, files = artifact.read_release(first, fingerprint)
            self.assertEqual(manifest["commit"], revision)
            self.assertEqual(manifest["tree"], tree)
            self.assertEqual(files, self.files)
            self.assertTrue(manifest["migrations"])
            self.assertIn("auth.0001_initial", manifest["migrations"])
            migrations["documents.0010_example"] = {
                "module": "apps.documents.migrations.0010_example",
                "sha256": "c" * 64,
            }
            with self.assertRaisesRegex(ValueError, "project migrations differ"):
                build(*args, Path(temp) / "divergent")


class SimulatedHost:
    identity_value = {
        "environment": ENV,
        "volume": "vol-abcdef01",
        "uuid": "synthetic-volume",
        "configuration": "a" * 64,
    }
    original = "a" * 64
    origin_present = False

    def __init__(self, store):
        self.store = store
        self.events = []
        self.current = {"applied": [], "pending": ["documents.0010_example"]}
        self.stops = iter(["stopped"] * 20)
        self.fault = None
        self.invalid_backup = False
        self.backup_source = self.original
        self.clock = datetime.now(timezone.utc)
        self.fail_backup_at = None

    def mark(self, name):
        self.events.append(name)
        if self.fault == name:
            raise deployment.Refused(name + " failed")

    def identity(self):
        return self.identity_value.copy()

    def verify(self):
        self.mark("verify")

    def verify_installed(self):
        self.mark("verify_installed")

    def verify_owner(self):
        self.mark("verify_owner")

    def stop_proof(self):
        self.mark("stop_proof")
        return "stopped"

    def install(self):
        self.mark("install")

    def preflight(self, plan, **kwargs):
        self.mark("preflight")
        return self.origin_present

    def schema(self):
        self.mark("schema")
        return deepcopy(self.current)

    def stop(self):
        self.mark("stop")
        return next(self.stops)

    def queue(self):
        self.mark("queue")
        return {"queued": 3, "unacked": 1, "unacked_index": 1}

    def source(self, plan):
        self.mark("source")
        return self.original

    def backup(self, plan):
        self.mark("backup")
        if self.fail_backup_at and self.events.count("backup") == self.fail_backup_at:
            raise KeyboardInterrupt
        return {
            "identity": self.identity(),
            "source": self.backup_source,
            "operation": plan["operation"],
            "database_point": "rds-simulated-point",
            "document_inventory": "e" * 64,
            "evidence_sha256": "f" * 64,
            "verified": not self.invalid_backup,
            "restorable": True,
            "verified_at": (self.clock - timedelta(hours=2)).isoformat(),
            "expires_at": (self.clock + timedelta(hours=2)).isoformat(),
        }

    def forward_compatible(self, plan, current):
        self.mark("forward")
        return True

    def revalidate_backup(self, plan, schema, challenge):
        self.mark("revalidate")
        now = datetime.now(timezone.utc)
        return {
            "binding": deepcopy(challenge),
            "evidence_sha256": "3" * 64,
            "available": True,
            "integrity_verified": True,
            "eligible": True,
            "verified_at": (now - timedelta(seconds=1)).isoformat(),
            "expires_at": (now + timedelta(minutes=1)).isoformat(),
        }

    def origin_compatible(self, plan):
        self.mark("origin_compatible")
        return True

    def migrate(self):
        plan = self.store.read()
        assert plan["phase"] == "deploying" and plan["migration_attempted"] is True
        assert plan["stop"] == "stopped"
        self.mark("migrate")
        self.current = {"applied": ["documents.0010_example"], "pending": []}

    def grants(self):
        self.mark("grants")

    def verify_grants(self):
        self.mark("verify_grants")

    def migrate_check(self):
        self.mark("migrate_check")

    def health_before_start(self):
        self.mark("readiness")

    def start_internal(self):
        self.mark("start_internal")

    def verify_internal(self):
        self.mark("verify_internal")

    def start_ingress(self):
        self.mark("start_ingress")

    def smoke(self, plan):
        self.mark("smoke")

    def close_ingress(self):
        self.mark("close_ingress")
        return "stopped"

    def handoff(self):
        self.mark("handoff")
        return {"ingress": "simulated"}

    def supervision(self):
        return "simulated-systemd"


class Deploy(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="clarus-deploy-")
        self.addCleanup(temp.cleanup)
        self.store = deployment.Store(Path(temp.name) / "plan.json")
        self.host = SimulatedHost(self.store)
        self.manifest = dict(
            image=TARGET,
            bundle={"files": {}},
            migrations={
                "documents.0010_example": {
                    "module": "apps.documents.migrations.0010_example",
                    "sha256": "a" * 64,
                }
            },
        )
        self.reference = REFERENCE
        self.accept = True

    def execute(self, action="deploy"):
        def confirm(literal):
            self.host.mark(literal.split()[0])
            self.assertIn(TARGET, literal.split())
            return self.accept

        operator = deployment.Operator(
            self.host, self.store, self.reference, self.manifest, confirm
        )
        saved_handlers = {
            signum: signal.getsignal(signum) for signum in deployment.INTERRUPTS
        }
        try:
            result = operator.execute(action, OPERATION if action == "deploy" else None)
            if result == "handoff":
                operator.complete_handoff(self.store.read()["operation"])
            return result
        finally:
            for signum, handler in saved_handlers.items():
                signal.signal(signum, handler)

    def prepare_interrupt(self):
        self.host.fail_backup_at = 2
        with self.assertRaises(KeyboardInterrupt):
            self.execute()
        self.assertEqual(self.store.read()["phase"], "prepared")

    def pending_handoff(self):
        self.host.fault = "handoff"
        with self.assertRaises(deployment.Refused):
            self.execute()
        plan = self.store.read()
        plan.update(
            phase="handoff", active=plan["target"], handoff={"ingress": "original"}
        )
        self.store.write(plan)
        self.host.events.clear()
        self.host.fault = None
        return plan

    def test_owner_refusal_does_not_stop_or_modify_pending_handoff(self):
        pending = self.pending_handoff()
        self.host.fault = "verify_owner"
        with self.assertRaisesRegex(deployment.Refused, "verify_owner failed"):
            self.execute("recover-handoff")
        self.assertEqual(self.store.read(), pending)
        self.assertNotIn("stop", self.host.events)

    def test_handoff_grant_repair_requires_separate_authorization_and_live_stop_proof(
        self,
    ):
        self.pending_handoff()
        with self.assertRaisesRegex(deployment.Refused, "stopped recovery"):
            self.execute("repair-handoff-grants")
        self.host.fault = "verify_grants"
        with self.assertRaisesRegex(deployment.Refused, "verify_grants failed"):
            self.execute("recover-handoff")
        stopped = self.store.read()
        self.assertEqual(stopped["stop"], "stopped")
        self.assertEqual(stopped["handoff"], {})
        self.host.fault = None
        self.accept = False
        with self.assertRaisesRegex(deployment.Refused, "confirmation refused"):
            self.execute("repair-handoff-grants")
        self.accept = True
        for proof in ("incomplete", "UNKNOWN"):
            with (
                patch.object(self.host, "stop_proof", return_value=proof),
                self.assertRaisesRegex(deployment.Refused, "current proof"),
            ):
                self.execute("repair-handoff-grants")
        with (
            patch.object(self.host, "schema", return_value=stopped["origin_schema"]),
            self.assertRaisesRegex(deployment.Refused, "already applied"),
        ):
            self.execute("repair-handoff-grants")
        self.host.events.clear()
        self.assertFalse(self.execute("repair-handoff-grants"))
        self.assertEqual(self.store.read(), stopped)
        self.assertEqual(
            self.host.events,
            [
                "verify",
                "verify_installed",
                "preflight",
                "REPAIR-HANDOFF-GRANTS",
                "stop_proof",
                "schema",
                "grants",
                "verify_grants",
            ],
        )
        self.host.events.clear()
        self.assertEqual(self.execute("recover-handoff"), "handoff")
        self.assertNotIn("migrate", self.host.events)
        self.assertNotIn("grants", self.host.events)
        self.assertEqual(self.store.read()["phase"], "completed")

    def test_first_install_and_order(self):
        self.assertTrue(self.execute())
        self.assertEqual(self.store.read()["phase"], "completed")
        self.assertEqual(
            self.host.events,
            [
                "verify",
                "preflight",
                "schema",
                "UPGRADE",
                "install",
                "stop",
                "queue",
                "stop",
                "schema",
                "source",
                "backup",
                "backup",
                "schema",
                "source",
                "migrate",
                "schema",
                "grants",
                "verify_grants",
                "migrate_check",
                "readiness",
                "start_internal",
                "verify_internal",
                "start_ingress",
                "smoke",
                "handoff",
                "handoff",
            ],
        )

    def test_no_migration(self):
        self.host.current = {"applied": ["documents.0010_example"], "pending": []}
        self.assertTrue(self.execute())
        self.assertNotIn("migrate", self.host.events)
        self.assertIn("verify_grants", self.host.events)

    def test_preflight_and_confirmation_refused(self):
        self.host.fault = "preflight"
        with self.assertRaisesRegex(ValueError, "preflight"):
            self.execute()
        self.host.fault = None
        self.accept = False
        with self.assertRaisesRegex(ValueError, "confirmation"):
            self.execute()
        self.assertIsNone(self.store.read())
        self.assertNotIn("stop", self.host.events)

    def test_invalid_backup(self):
        self.host.invalid_backup = True
        with self.assertRaisesRegex(ValueError, "backup evidence"):
            self.execute()
        self.assertEqual(self.store.read()["phase"], "stopping")
        self.assertNotIn("migrate", self.host.events)

    def test_backup_binding_and_fresh_proof_cannot_change(self):
        backup = self.host.backup
        for key, value in (("source", "2" * 64), ("operation", "3" * 32)):
            with (
                self.subTest(key=key),
                patch.object(
                    self.host,
                    "backup",
                    side_effect=lambda plan: dict(backup(plan), **{key: value}),
                ),
            ):
                with self.assertRaisesRegex(ValueError, "backup evidence"):
                    self.execute()
                self.assertEqual(self.store.read()["phase"], "stopping")
            self.store.path.unlink()
        self.host.events.clear()
        self.prepare_interrupt()
        with patch.object(
            self.host,
            "backup",
            side_effect=lambda plan: dict(
                backup(plan), database_point="different-point"
            ),
        ):
            with self.assertRaisesRegex(ValueError, "backup evidence changed"):
                self.execute("resume")
        self.assertNotIn("migrate", self.host.events)

    def test_unknown_and_incomplete_stop(self):
        for status in ("UNKNOWN", "incomplete"):
            with self.subTest(status=status):
                self.store.path.unlink(missing_ok=True)
                self.host.stops = iter([status])
                with self.assertRaisesRegex(ValueError, status):
                    self.execute()
                self.assertEqual(self.store.read()["stop"], status)
                self.assertNotIn("migrate", self.host.events)
                self.assertNotIn("queue", self.host.events)

    def test_resume_prepared_validates_every_reference(self):
        self.prepare_interrupt()
        for field in ("environment", "volume", "uuid", "configuration"):
            original = self.host.identity_value
            self.host.identity_value = dict(original, **{field: "different"})
            with self.assertRaisesRegex(ValueError, "target changed"):
                self.execute("resume")
            self.host.identity_value = original
        self.reference = "9" * 64
        with self.assertRaisesRegex(ValueError, "target changed"):
            self.execute("resume")
        self.reference = REFERENCE
        self.host.current = {"applied": ["documents.0010_example"], "pending": []}
        with self.assertRaisesRegex(ValueError, "origin changed"):
            self.execute("resume")
        self.host.current = {"applied": [], "pending": ["documents.0010_example"]}
        self.host.original = "1" * 64
        with self.assertRaisesRegex(ValueError, "fresh evidence"):
            self.execute("resume")
        self.host.original = self.host.backup_source
        original_clock = self.host.clock
        self.host.clock -= timedelta(days=2)
        with self.assertRaisesRegex(ValueError, "backup evidence"):
            self.execute("resume")
        self.host.clock = original_clock
        self.assertNotIn("migrate", self.host.events)
        self.assertTrue(self.execute("resume"))

    def test_failure_matrices_and_no_rollback(self):
        for fault in (
            "migrate",
            "verify_grants",
            "readiness",
            "verify_internal",
            "smoke",
        ):
            with self.subTest(fault=fault):
                self.store.path.unlink(missing_ok=True)
                self.host = SimulatedHost(self.store)
                self.host.fault = fault
                with self.assertRaisesRegex(ValueError, fault):
                    self.execute()
                self.assertEqual(self.store.read()["phase"], "deploying")
                with self.assertRaisesRegex(ValueError, "rollback prohibited"):
                    self.execute("cancel")
                self.assertNotIn("origin_compatible", self.host.events)
                if fault == "smoke":
                    self.assertIn("close_ingress", self.host.events)
                self.host.fault = None
                self.assertTrue(self.execute("resume"))
                self.assertEqual(self.store.read()["phase"], "completed")
                if fault != "migrate":
                    self.assertEqual(self.host.events.count("migrate"), 1)

    def test_cancel_before_deploying_and_plan_tampering(self):
        self.host.origin_present = True
        self.prepare_interrupt()
        self.assertTrue(self.execute("cancel"))
        self.assertEqual(self.store.read()["outcome"], "cancelled")
        self.assertNotIn("migrate", self.host.events)
        plan = json.loads(self.store.path.read_bytes())
        plan["phase"] = "deploying"
        self.store.path.write_text(json.dumps(plan))
        with self.assertRaisesRegex(ValueError, "integrity"):
            self.store.read()

    def test_no_migration_resume_after_writers_and_repeated_interruption(self):
        self.host.current = {"applied": ["documents.0010_example"], "pending": []}
        self.host.fault = "smoke"
        with self.assertRaisesRegex(ValueError, "smoke"):
            self.execute()
        self.host.original = "1" * 64
        self.host.fault = None
        real = self.host.schema
        with patch.object(self.host, "schema", side_effect=[real(), KeyboardInterrupt]):
            with self.assertRaises(KeyboardInterrupt):
                self.execute("resume")
        self.assertTrue(self.store.read()["runtime_started"])
        self.assertTrue(self.execute("resume"))
        self.assertNotIn("migrate", self.host.events)

    def test_forward_and_cancel_require_separate_compatibility_evidence(self):
        self.prepare_interrupt()
        with patch.object(self.host, "origin_compatible", return_value=False):
            with self.assertRaisesRegex(ValueError, "origin restart"):
                self.execute("cancel")
        self.host.fault = "smoke"
        with self.assertRaisesRegex(ValueError, "smoke"):
            self.execute("resume")
        with patch.object(self.host, "forward_compatible", return_value=False):
            with self.assertRaisesRegex(ValueError, "continuation is unverified"):
                self.execute("resume")
        self.assertEqual(self.store.read()["phase"], "deploying")

    def test_expired_deploying_requires_original_bound_proof_and_authorization(self):
        self.host.fault = "grants"
        with self.assertRaisesRegex(ValueError, "grants"):
            self.execute()
        self.host.fault = None
        state = self.store.read()
        original = state["backup"]
        clock = datetime.now(timezone.utc)
        original.update(
            verified_at=(clock - timedelta(hours=2)).isoformat(),
            expires_at=(clock - timedelta(hours=1)).isoformat(),
        )
        self.store.write(state)
        valid = self.host.revalidate_backup

        def replacement(plan, schema, challenge):
            assert plan["stop"] == "stopped"
            proof = valid(plan, schema, challenge)
            proof["binding"]["original_sha256"] = "1" * 64
            return proof

        with patch.object(self.host, "revalidate_backup", side_effect=replacement):
            with self.assertRaisesRegex(
                ValueError, "original backup revalidation refused"
            ):
                self.execute("resume")
        self.assertEqual(self.store.read()["backup"], original)
        self.assertNotIn("backup_revalidations", self.store.read())
        with patch.object(self.host, "revalidate_backup", return_value={}):
            with self.assertRaisesRegex(ValueError, "explicit recovery procedure"):
                self.execute("resume")
        self.host.fault = "REVALIDATE"
        with self.assertRaisesRegex(ValueError, "REVALIDATE"):
            self.execute("resume")
        self.assertNotIn("backup_revalidations", self.store.read())
        self.host.fault = None
        self.assertTrue(self.execute("resume"))
        finished = self.store.read()
        self.assertEqual(finished["backup"], original)
        self.assertEqual(len(finished["backup_revalidations"]), 1)

    def expire_original(self):
        """Age the recorded proof and the evidence channel by the same amount."""
        state = self.store.read()
        self.host.clock -= timedelta(hours=3)
        state["backup"] = self.host.backup(state)
        self.store.write(state)

    def test_expired_prepared_never_reaches_revalidation(self):
        self.prepare_interrupt()
        self.host.fail_backup_at = None
        self.expire_original()
        with self.assertRaisesRegex(ValueError, "backup evidence expired"):
            self.execute("resume")
        self.assertEqual(self.store.read()["phase"], "prepared")
        for event in ("revalidate", "REVALIDATE", "migrate"):
            self.assertNotIn(event, self.host.events)

    def test_revalidation_refuses_each_unproved_condition_before_migrations(self):
        with patch.object(self.host, "migrate", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.execute()
        self.expire_original()
        before = self.store.read()["backup"]
        valid, schema = self.host.revalidate_backup, self.host.schema
        now = datetime.now(timezone.utc)
        expired = {
            "verified_at": (now - timedelta(minutes=2)).isoformat(),
            "expires_at": (now - timedelta(minutes=1)).isoformat(),
        }
        changes = [{key: False} for key in ("available", "integrity_verified")]
        changes += [{"eligible": False}, {"eligible": 1}, {"evidence_sha256": "x"}]
        changes += [expired]

        def refused(message):
            self.host.events.clear()
            with self.assertRaisesRegex(ValueError, message):
                self.execute("resume")
            self.assertNotIn("migrate", self.host.events)
            state = self.store.read()
            self.assertEqual(state["backup"], before)
            self.assertNotIn("backup_revalidations", state)

        for change in changes:
            with (
                self.subTest(change=change),
                patch.object(
                    self.host,
                    "revalidate_backup",
                    side_effect=lambda *args: valid(*args) | change,
                ),
            ):
                refused("original backup revalidation refused")
                self.assertNotIn("REVALIDATE", self.host.events)
        # The operator can take long to answer: prove stop and schema again.
        for status in ("UNKNOWN", "incomplete"):
            self.host.stops = iter(["stopped", status])
            refused("ingress stop: " + status)
        self.host.stops = iter(["stopped"] * 20)
        changed = {"applied": ["documents.0010_example"], "pending": []}
        with patch.object(self.host, "schema", side_effect=[schema(), changed]):
            refused("schema changed during backup revalidation")
        self.assertTrue(self.execute("resume"))
        self.assertLess(
            self.host.events.index("REVALIDATE"), self.host.events.index("migrate")
        )

    def test_interruption_after_deploying_before_migrate(self):
        with patch.object(self.host, "migrate", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.execute()
        self.assertEqual(self.store.read()["phase"], "deploying")
        self.host.original = "1" * 64
        with self.assertRaisesRegex(ValueError, "origin changed"):
            self.execute("resume")
        self.host.original = self.host.backup_source
        self.assertTrue(self.execute("resume"))


class HostChecks(unittest.TestCase):
    def test_image_inventory_is_bound_to_digest_labels_and_manifest(self):
        bundle = Bundle(methodName="test_deterministic_bundle_extraction_and_modes")
        bundle.setUp()
        manifest = bundle.manifest
        reference = "registry.example/clarus@" + TARGET
        labels = {
            "org.opencontainers.image.revision": manifest["commit"],
            "org.opencontainers.image.version": manifest["version"],
            "org.opencontainers.image.created": manifest["created"],
            "org.clarus.capture-contract": artifact.CONTRACT,
        }

        def inventory(digests, labels, migrations=manifest["migrations"]):
            answers = iter(
                (
                    artifact.json_bytes(digests) + artifact.json_bytes(labels),
                    artifact.json_bytes(migrations),
                )
            )
            return artifact.image_migrations(
                lambda *_args: next(answers), reference, manifest
            )

        self.assertEqual(inventory([reference], labels), manifest["migrations"])
        for digests in ([], None, ["registry.example/clarus@sha256:" + "0" * 64]):
            with self.assertRaisesRegex(ValueError, "OCI manifest digest differs"):
                inventory(digests, labels)
        for name in labels:
            with self.assertRaisesRegex(ValueError, "OCI labels differ"):
                inventory([reference], labels | {name: "other"})

        import host

        adapter = Host.__new__(Host)
        adapter.image, adapter.manifest = reference, manifest
        for divergent in (
            {},
            manifest["migrations"]
            | {"auth.0001_initial": {"module": "a.0001_initial", "sha256": "0" * 64}},
        ):
            with (
                patch("host.run"),
                patch.object(host, "image_migrations", return_value=divergent),
                self.assertRaisesRegex(ValueError, "image migration bytes differ"),
            ):
                adapter.verify()

    def test_unit_stop_is_requested_only_after_a_proved_runtime_stop(self):
        adapter = Host.__new__(Host)
        for status, expected in (("UNKNOWN", "UNKNOWN"), ("INCOMPLETE", "incomplete")):
            with (
                patch.dict(STACK, {"stop": lambda: STACK[status]}),
                patch("host.run") as command,
            ):
                self.assertEqual(adapter.stop(), expected)
                command.assert_not_called()

    def test_native_host_adapter_with_disposable_service_responses(self):
        bundle = Bundle(methodName="test_deterministic_bundle_extraction_and_modes")
        bundle.setUp()
        events, running = [], {}
        current = {"applied": [], "pending": ["documents.0010_example"]}
        identity = SimulatedHost.identity_value
        repository = "registry.example/clarus"

        def docker_stop():
            events.append("ordered-stop")
            running.clear()
            return 0

        def maintenance(action, secret, *_args, **kwargs):
            self.assertEqual(secret, "synthetic-owner")
            self.assertEqual(kwargs["environment"]["APP_SHA256"], TARGET[7:])
            self.assertIn("compose.yaml", str(kwargs["compose_file"]))
            if action == "migrate":
                plan = store.read()
                self.assertEqual(plan["phase"], "deploying")
                self.assertFalse(running)
                current.update(applied=current["pending"], pending=[])
            events.append(action if isinstance(action, str) else "schema")
            return SimpleNamespace(stdout=json.dumps(current))

        def process(*args, **kwargs):
            out = b""
            if args[:3] == ("docker", "image", "inspect") and "--format" in args:
                labels = {
                    "org.opencontainers.image.revision": bundle.manifest["commit"],
                    "org.opencontainers.image.version": bundle.manifest["version"],
                    "org.opencontainers.image.created": bundle.manifest["created"],
                    "org.clarus.capture-contract": artifact.CONTRACT,
                }
                out = artifact.json_bytes(
                    [repository + "@" + TARGET]
                ) + artifact.json_bytes(labels)
            elif args[:2] == ("docker", "run"):
                out = artifact.json_bytes(bundle.manifest["migrations"])
            elif args[:2] == ("docker", "info"):
                out = b"false"
            elif args[0] == "findmnt":
                out = b"tmpfs"
            elif args[:2] == ("systemctl", "show"):
                out = b"inactive"
            elif args[0] == bridge:
                action = args[1]
                request = json.loads(kwargs["data"])
                self.assertEqual(set(kwargs["env"]), {"PATH", "LANG"})
                result = {
                    "preflight": dict.fromkeys(
                        (
                            "rds",
                            "s3",
                            "secrets",
                            "certificates",
                            "compatibility",
                            "writers_controlled",
                        ),
                        True,
                    )
                    | {"origin_present": False},
                    "source": {"fingerprint": "a" * 64},
                    "smoke": {"passed": "ingress" in running},
                }.get(action)
                if action == "backup":
                    result = {
                        "identity": identity,
                        "source": "a" * 64,
                        "operation": request["plan"]["operation"],
                        "database_point": "separate-simulated-snapshot",
                        "document_inventory": "e" * 64,
                        "evidence_sha256": "f" * 64,
                        "verified_at": before,
                        "expires_at": after,
                        "verified": True,
                        "restorable": True,
                    }
                out = artifact.json_bytes(result)
                events.append(action)
            elif args[:2] == ("docker", "compose"):
                cli = args[4:]
                if cli[0] == "up":
                    for name in cli[cli.index("--wait") + 1 :]:
                        running[name] = "synthetic-" + name
                        events.append("up-" + name)
                elif cli[0] == "stop":
                    running.pop(cli[1], None)
                elif cli[0] == "run" and "worker" in cli:
                    self.assertEqual(set(running), {"broker"})
                    out = b'{"queued":2,"unacked":1,"unacked_index":1}'
            return subprocess.CompletedProcess(args, 0, stdout=out, stderr=b"")

        now = datetime.now(timezone.utc)
        before, after = (
            (now - timedelta(hours=1)).isoformat(),
            (now + timedelta(hours=1)).isoformat(),
        )
        with tempfile.TemporaryDirectory() as directory:
            volume = Path(directory)
            bridge = volume / "evidence"
            stack_functions = {
                "LIVE": volume / "runtime/live",
                "stop": docker_stop,
                "require_daemon": lambda: None,
                "containers": lambda name: [running[name]] if name in running else [],
                "query": lambda *_args, **_kwargs: "",
                "clear_generations": lambda: None,
                "observe": lambda: ({}, []),
            }
            import host

            real_lstat = Path.lstat

            def trusted_evidence_path(path):
                if path == bridge:
                    return SimpleNamespace(st_uid=0, st_mode=stat.S_IFREG | 0o700)
                return real_lstat(path)

            with (
                patch("host.VOLUME", volume),
                patch("host.STAGING_ROOT", volume),
                patch("host.ATTESTOR", bridge),
                patch.object(Path, "lstat", trusted_evidence_path),
                patch("host.run", side_effect=process),
                patch.object(Host, "identity", return_value=identity),
                patch.object(Host, "handoff", side_effect=lambda: dict(running)),
                patch.object(Host, "supervision", return_value="simulated-systemd"),
                patch.dict(host.MAINTENANCE, {"run_maintenance": maintenance}),
                patch.dict(STACK, stack_functions),
                patch.dict(
                    os.environ,
                    {
                        "CLARUS_ENV": ENV,
                        "APP_REPOSITORY": repository,
                        "APP_SHA256": "9" * 64,
                        "DB_HOST": "rds.example.invalid",
                    },
                ),
            ):
                adapter = Host(
                    REFERENCE,
                    bundle.manifest,
                    bundle.files,
                    io.StringIO('{"environment":"staging","owner":"synthetic-owner"}'),
                )
                store = deployment.Store(adapter.plan)
                operator = deployment.Operator(
                    adapter, store, REFERENCE, bundle.manifest, lambda _: True
                )
                self.assertEqual(operator.execute("deploy", OPERATION), "handoff")
                operator.complete_handoff(OPERATION)
                self.assertEqual(store.read()["phase"], "completed")
                self.assertEqual(events.count("ordered-stop"), 2)
                self.assertLess(events.index("migrate"), events.index("verify_only"))
                self.assertLess(
                    events.index("up-worker"), events.index("up-reconciler")
                )
                self.assertLess(events.index("up-reconciler"), events.index("up-api"))
                self.assertLess(events.index("up-api"), events.index("up-ingress"))
                self.assertLess(events.index("up-ingress"), events.index("smoke"))

    def test_compose_minimum(self):
        with tempfile.TemporaryDirectory() as directory:
            docker = Path(directory) / "docker"
            docker.write_text('#!/bin/sh\nprintf "%s\\n" "$TEST_VERSION"\n')
            docker.chmod(0o700)
            for version, expected in (
                ("2.24.6", 1),
                ("2.30.0-rc.1", 1),
                ("2.30.0", 0),
                ("v2.38.2", 0),
                ("2.40.3", 0),
                ("5.8.1", 0),
                # Ubuntu package: the suffix does not relax the minimum.
                ("2.40.3+ds1-0ubuntu1~24.04.1", 0),
                ("2.29.7+ds1-0ubuntu1~24.04.1", 1),
                ("2.30.0~rc1", 1),
                ("2.40.3+ds1 injected", 1),
                ("malformed", 1),
            ):
                with self.subTest(version=version):
                    response = subprocess.run(
                        [ROOT / "ops/systemd/compose-version"],
                        env=dict(
                            os.environ,
                            TEST_VERSION=version,
                            PATH=directory + ":" + os.environ["PATH"],
                        ),
                        capture_output=True,
                    )
                    self.assertEqual(response.returncode, expected)

    def test_same_lock_refuses_contender(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "lock"
            operate = STACK["operation"]
            with (
                patch.dict(operate.__wrapped__.__globals__, {"LOCK": path}),
                operate() as owner,
            ):
                self.assertTrue(owner)
                with operate() as contender:
                    self.assertFalse(contender)

    def test_stop_proof_daemon_listeners_and_maintenance(self):
        def command(*args):
            return subprocess.CompletedProcess(
                args, 0, stdout=b"inactive\n" if args[0] == "systemctl" else b""
            )

        with (
            patch("host.run", side_effect=command),
            patch.dict(
                STACK,
                {
                    "require_daemon": lambda: None,
                    "containers": lambda name: [],
                    "query": lambda *args, **kwargs: "",
                },
            ),
        ):
            self.assertEqual(Host.stop_proof(), "stopped")
            with patch.dict(
                STACK,
                {"containers": lambda name: ["running"] if name == "migrate" else []},
            ):
                self.assertEqual(Host.stop_proof(), "incomplete")
            with patch.dict(
                STACK,
                {
                    "query": lambda *args, **kw: (
                        "container\n"
                        if args[0] == "ps"
                        else '{"80/tcp":[{"HostPort":"443"}]}\n'
                    )
                },
            ):
                self.assertEqual(Host.stop_proof(), "incomplete")
            with patch(
                "host.run",
                return_value=subprocess.CompletedProcess([], 0, stdout=b"listener"),
            ):
                self.assertEqual(Host.stop_proof(), "incomplete")
            with patch.dict(STACK, {"require_daemon": self.daemon_down}):
                self.assertEqual(Host.stop_proof(), "UNKNOWN")

    @staticmethod
    def daemon_down():
        raise STACK["Unavailable"]

    def test_diagnostic_filters_values_and_presets(self):
        diagnostic = runpy.run_path(str(ROOT / "ops/diagnose"))
        private = "SYNTHETIC_PRIVATE_CONTENT"
        response = subprocess.CompletedProcess(
            [],
            0,
            stdout=json.dumps({"queued": 1, "credentials": private}).encode(),
            stderr=private.encode(),
        )
        self.assertEqual(
            diagnostic["safe_counts"](response, ("queued",)), {"queued": 1}
        )
        self.assertIsNone(diagnostic["safe_counts"](response, ("credentials",)))
        readiness = diagnostic["READINESS"]
        self.assertNotIn("set(", readiness)
        self.assertNotIn("delete(", readiness)
        preset = (ROOT / "ops/timers/90-clarus-disabled.preset").read_text()
        for timer in (
            "analytics-cleanup",
            "prepare-retention",
            "sessions",
            "document-backup",
        ):
            self.assertIn(f"disable clarus-{timer}.timer\n", preset)
            calendar = (ROOT / f"ops/timers/clarus-{timer}.timer").read_text()
            expression = next(
                line.split("=", 1)[1]
                for line in calendar.splitlines()
                if line.startswith("OnCalendar=")
            )
            subprocess.run(
                ["systemd-analyze", "calendar", expression],
                check=True,
                capture_output=True,
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
