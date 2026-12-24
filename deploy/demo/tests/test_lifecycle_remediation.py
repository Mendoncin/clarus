"""Regressions for persistent identity, mounted volumes and safe recovery."""

import hashlib
import io
import json
import os
import sys
import tarfile
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import demo_backup  # noqa: E402
import volume_tool  # noqa: E402
from demo_identity import (  # noqa: E402
    StateMismatch,
    atomic_json,
    matches_volume_generation,
    read_journal,
    volume_generation,
    write_journal,
)
from lifecycle import CONFIG, NOCOPY_CONFIGS, Demo, Failure, digest  # noqa: E402
from volume_guard import GuardError, VolumeGuard  # noqa: E402


class LifecycleRemediationTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)

    def test_pending_reset_status_warns_about_device_renumbering(self):
        demo = Mock(
            project="clarus-demo-test-e3",
            lock_path=self.root / "lock",
            plan=self.root / "reset.json",
            reuse=self.root / "reuse.json",
            restore_plan=self.root / "restore.json",
            identity=None,
        )
        plan = json.dumps(
            dict(
                version=2,
                project=demo.project,
                guard="a" * 24,
                resources={"volume": {}},
            )
        )
        demo.plan.write_text(plan)
        demo.inventory.return_value = {"volume": {}}
        demo.volume_difference.return_value = ""
        with patch("builtins.print") as output:
            self.assertEqual(Demo.operate(demo, "status"), 1)
        message = output.call_args.args[0]
        for text in (
            "renumerado",
            "não repita",
            "Preserve plano",
            "confirmação literal",
        ):
            self.assertIn(text, message)
        self.assertEqual(demo.plan.read_text(), plan)
        demo.reset.assert_not_called()

    def test_network_replacement_keeps_the_volume_proof_required(self):
        volumes = {"demo_media": ["creation", 27, {"project": "demo"}]}
        demo = SimpleNamespace(
            identity={"volume": volumes, "network": {"default": ["old"]}}
        )
        Demo.base_matches(demo, {"volume": volumes, "network": {}})
        Demo.base_matches(demo, {"volume": volumes, "network": {"default": ["new"]}})
        with self.assertRaisesRegex(Failure, "DEMO_VOLUME_MISMATCH"):
            Demo.base_matches(demo, {"volume": {}, "network": {"default": ["new"]}})

    def test_matching_docker_metadata_and_inode_require_matching_birth(self):
        name = "demo_media"
        volumes = {name: ["creation", 27, {"project": "demo"}]}
        demo = SimpleNamespace(
            identity={"volume": volumes, "volume_birth": {name: [1, "old"]}},
            volume_birth=Mock(return_value={name: [1, "new"]}),
        )
        with self.assertRaisesRegex(Failure, "geração física"):
            Demo.base_matches(demo, {"volume": volumes})

    def test_legacy_volume_device_is_historical_but_birth_and_inventory_must_match(
        self,
    ):
        name = "demo_media"
        volumes = {name: ["creation", 27, {"project": "demo"}]}
        previous = {name: [1, "birth"]}
        observed = {name: [2, "birth"]}
        demo = SimpleNamespace(
            identity={"volume": volumes, "volume_birth": previous},
            volume_birth=Mock(return_value=observed),
        )
        Demo.base_matches(demo, {"volume": volumes})
        self.assertEqual(demo.identity["volume_birth"], previous)
        for different in (
            ["later creation", 27, {"project": "demo"}],
            ["creation", 28, {"project": "demo"}],
            ["creation", 27, {"project": "other"}],
        ):
            with self.subTest(different=different):
                with self.assertRaisesRegex(
                    Failure, "volumes ausentes ou substituídos"
                ):
                    Demo.base_matches(demo, {"volume": {name: different}})
        demo.volume_birth.return_value = {name: [2, "different birth"]}
        with self.assertRaisesRegex(Failure, "geração física"):
            Demo.base_matches(demo, {"volume": volumes})

    def test_generation_format_rejects_missing_malformed_and_changed_proofs(self):
        current = {"demo_media": [7, "birth"], "demo_state": [7, "state birth"]}
        proof = volume_generation(current)
        self.assertEqual(
            proof,
            {
                "version": 2,
                "births": {"demo_media": "birth", "demo_state": "state birth"},
            },
        )
        self.assertTrue(
            matches_volume_generation(proof, {k: [8, v[1]] for k, v in current.items()})
        )
        for incorrect in (
            None,
            {},
            {"version": 3, "births": proof["births"]},
            {"version": 2, "births": {"demo_media": "birth"}},
            {"version": 2, "births": proof["births"] | {"demo_media": "new"}},
            {"demo_media": ["7", "birth"], "demo_state": [7, "state birth"]},
        ):
            with self.subTest(incorrect=incorrect):
                self.assertFalse(matches_volume_generation(incorrect, current))

    def test_receipt_uses_live_observation_after_device_renumbering(self):
        demo = Demo.__new__(Demo)
        demo.project = "demo"
        demo.reuse = self.root / "reuse.json"
        volumes = {
            f"demo_{key}": ["creation", 27, {}]
            for key in ("postgres", "broker", "cache", "media", "state")
        }
        current = {name: [2, name] for name in volumes}
        demo.volume_birth = Mock(return_value=current)
        inventory = {"volume": volumes, "container": {}, "network": {}}
        receipt = {"project": demo.project, "volumes": volumes}
        for generation in (
            {name: [1, name] for name in volumes},
            volume_generation(current),
        ):
            atomic_json(demo.reuse, receipt | {"volume_birth": generation})
            before = demo.reuse.read_bytes()
            self.assertEqual(demo.reuse_proof(inventory), (volumes, current))
            self.assertEqual(demo.reuse.read_bytes(), before)
        atomic_json(demo.reuse, receipt)
        with self.assertRaisesRegex(Failure, "Recibo sem prova"):
            demo.reuse_proof(inventory)

    def test_filesystem_without_birth_is_rejected(self):
        demo = SimpleNamespace(docker_root=self.root, run=Mock(return_value="2 27 -"))
        with self.assertRaisesRegex(Failure, "Geração física não comprovada"):
            Demo.volume_birth(demo, {"demo_media": ["creation", 27, {}]})

    def test_journal_and_database_still_require_installation_identity(self):
        journal = self.root / "demo-state.json"
        steps = {"operator": {"email": "operador@demo.example"}}
        write_journal(journal, "known", steps, "secret")
        self.assertEqual(read_journal(journal, "known", "secret"), steps)
        with self.assertRaises(StateMismatch):
            read_journal(journal, "foreign", "secret")
        journal.write_text(json.dumps(steps))
        self.assertEqual(read_journal(journal, "", "", legacy=True), steps)
        with self.assertRaises(StateMismatch):
            read_journal(journal, "known", "secret")
        demo = SimpleNamespace(
            identity={"installation": "known", "database": ["cluster", "db"]},
            db_proof=lambda: [
                "other cluster",
                "db",
                "clarus-demo:known",
                True,
                True,
                True,
            ],
        )
        with self.assertRaises(StateMismatch):
            Demo.validate_database(demo)

    def test_only_reviewed_compose_transition_accepts_older_manifest(self):
        import subprocess

        legacy = self.root / "legacy-compose.yaml"
        legacy.write_bytes(
            subprocess.check_output(
                ["git", "show", "be02978:compose.demo.yaml"], cwd=CONFIG.parent
            )
        )
        current = digest(legacy)
        self.assertIn(current, NOCOPY_CONFIGS)
        (predecessor,) = NOCOPY_CONFIGS - {current}
        demo = SimpleNamespace(config=legacy)
        Demo.require_config(demo, predecessor)
        with self.assertRaisesRegex(Failure, "Configuração Compose alterada"):
            Demo.require_config(demo, "0" * 64)

    def test_different_object_after_guard_creation_blocks_start_and_clean(self):
        name = "testvol_media"
        root = self.root / "volumes" / name / "_data"
        root.mkdir(parents=True)
        original_inode = root.stat().st_ino
        docker = Mock()
        demo = SimpleNamespace(project="testvol", docker_root=self.root, docker=docker)
        guard = VolumeGuard(
            demo,
            "guard",
            "local-image",
            {name: ["creation", original_inode]},
            writable=True,
        )
        foreign = "fixture outside the reset scope"

        def docker_call(*args, **kwargs):
            if args[0] == "create":
                root.rename(root.with_name("retained"))
                root.mkdir()
                (root / "sentinel").write_text(foreign)
                return "fixture-container-id"
            self.assertEqual(args[:3], ("rm", "-f", "fixture-container-id"))

        def verify():
            if root.stat().st_ino != original_inode:
                raise GuardError("Inventário divergente.")

        def find():
            if docker.called:
                guard.identifier = "fixture-container-id"
                return False

        docker.side_effect = docker_call
        with patch.object(guard, "find", side_effect=find):
            with self.assertRaises(GuardError):
                guard.run(verify, "clean")
        self.assertEqual((root / "sentinel").read_text(), foreign)
        self.assertEqual(
            [call.args[0] for call in docker.call_args_list], ["create", "rm"]
        )

    def test_inode_is_rechecked_inside_the_container(self):
        stat = self.root.stat()
        real_open = os.open
        with (
            patch.object(
                Path, "read_text", return_value="1 0 0:0 / /vol/media rw - ext4 x rw"
            ),
            patch.object(
                os, "open", side_effect=lambda _, flags: real_open(self.root, flags)
            ),
            ExitStack() as stack,
        ):
            for proof in (
                [stat.st_dev, stat.st_ino + 1],
                [stat.st_dev + 1, stat.st_ino],
            ):
                with self.subTest(proof=proof):
                    with self.assertRaisesRegex(ValueError, "Identidade da montagem"):
                        volume_tool.open_mounts({"media": proof}, stack)

    def test_failed_guard_inspection_releases_only_the_created_id(self):
        name = "testvol_media"
        root = self.root / "volumes" / name / "_data"
        root.mkdir(parents=True)
        docker = Mock(return_value="fixture-created-id")
        demo = SimpleNamespace(project="testvol", docker_root=self.root, docker=docker)
        guard = VolumeGuard(
            demo,
            "guard",
            "local-image",
            {name: ["creation", root.stat().st_ino]},
            writable=True,
        )
        with patch.object(guard, "find", side_effect=[None, GuardError("fixture")]):
            with self.assertRaises(GuardError):
                guard.run(lambda: None, "pin")
        self.assertEqual(
            docker.call_args_list[-1].args, ("rm", "-f", "fixture-created-id")
        )
        self.assertIsNone(guard.identifier)

    def test_all_markers_are_checked_before_any_cleanup(self):
        first = self.root / "first"
        second = self.root / "second"
        for directory, marker in [(first, "owned"), (second, "foreign")]:
            directory.mkdir()
            (directory / volume_tool.MARKER).write_text(marker)
            (directory / "payload").write_text(marker)
        first_fd = os.open(first, os.O_DIRECTORY)
        second_fd = os.open(second, os.O_DIRECTORY)
        self.addCleanup(os.close, first_fd)
        self.addCleanup(os.close, second_fd)
        spec = {"mounts": {}, "markers": {"first": "owned", "second": "owned"}}
        with (
            patch.object(
                volume_tool,
                "open_mounts",
                return_value={"first": first_fd, "second": second_fd},
            ),
            patch.object(sys, "argv", ["volume_tool", "clean"]),
            patch.object(sys, "stdin", io.StringIO(json.dumps(spec))),
        ):
            with self.assertRaisesRegex(ValueError, "Marcador"):
                volume_tool.main()
        self.assertEqual((first / "payload").read_text(), "owned")
        self.assertEqual((second / "payload").read_text(), "foreign")

    def test_cleanup_unlinks_symlinks_without_following_and_can_resume(self):
        volume = self.root / "volume"
        volume.mkdir()
        foreign = self.root / "sentinel"
        foreign.write_text("preserve")
        (volume / "link").symlink_to(foreign)
        (volume / volume_tool.MARKER).write_text("owned")
        fd = os.open(volume, os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        # The container runs as namespace root. This fixture is unprivileged.
        with patch.object(os, "fchown"):
            volume_tool.clean(fd)
            volume_tool.check_marker(fd, "owned", "clean")
            volume_tool.clean(fd)
        self.assertEqual(list(volume.iterdir()), [])
        self.assertEqual(foreign.read_text(), "preserve")

    def test_restore_never_overwrites_at_promotion(self):
        source = self.root / "staged"
        target = self.root / "volume"
        source.mkdir()
        target.mkdir()
        (source / "existing").write_text("archive")
        (target / "existing").write_text("current")
        source_fd = os.open(source, os.O_DIRECTORY)
        target_fd = os.open(target, os.O_DIRECTORY)
        self.addCleanup(os.close, source_fd)
        self.addCleanup(os.close, target_fd)
        with self.assertRaises(FileExistsError):
            volume_tool.rename_without_replace(
                source_fd, "existing", target_fd, "existing"
            )
        self.assertEqual((source / "existing").read_text(), "archive")
        self.assertEqual((target / "existing").read_text(), "current")

    def test_backup_integrity_and_unsupported_archive_members(self):
        archive = self.root / "backup.tar"
        with tarfile.open(archive, "w") as tar:
            entry = tarfile.TarInfo("link")
            entry.type = tarfile.SYMTYPE
            entry.linkname = "elsewhere"
            tar.addfile(entry)
        with self.assertRaisesRegex(ValueError, "backup divergente"):
            volume_tool.validate_tar(archive, "0" * 64)
        with self.assertRaisesRegex(ValueError, "não suportada"):
            volume_tool.validate_tar(
                archive, hashlib.sha256(archive.read_bytes()).hexdigest()
            )
        demo = SimpleNamespace(values={"DEMO_SECRET_KEY": "fixture"})
        self.assertNotEqual(
            demo_backup.signature(demo, {"installation": "first"}),
            demo_backup.signature(demo, {"installation": "second"}),
        )

    def test_completed_legacy_stage_is_retired_only_with_exact_payload(self):
        payload = self.root / "published"
        payload.write_bytes(b"authenticated content")
        fd = os.open(self.root, os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        checksum = hashlib.sha256()
        for chunk in volume_tool.archive_chunks(fd):
            checksum.update(chunk)
        stage = self.root / ".clarus-restore-legacy"
        stage.mkdir(mode=0o700)
        discard = stage.name + ".cleanup"
        payload.write_bytes(b"incompatible content")
        self.assertFalse(
            volume_tool.finish_restore(
                fd, stage.name, checksum.hexdigest(), retire_to=discard
            )
        )
        self.assertTrue(stage.is_dir())
        payload.write_bytes(b"authenticated content")
        # Archive identity includes file modification time with second precision.
        # Rebuild the expected digest with the correct payload and ignore staging.
        checksum = hashlib.sha256()
        for chunk in volume_tool.archive_chunks(fd, exclude=stage.name):
            checksum.update(chunk)
        self.assertTrue(
            volume_tool.finish_restore(
                fd, stage.name, checksum.hexdigest(), retire_to=discard
            )
        )
        self.assertEqual(list(self.root.iterdir()), [payload])
        self.assertEqual(payload.read_bytes(), b"authenticated content")

    def test_pending_discard_can_resume_after_last_entry_is_removed(self):
        payload = self.root / "published"
        payload.write_bytes(b"authenticated content")
        fd = os.open(self.root, os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        checksum = hashlib.sha256()
        for chunk in volume_tool.archive_chunks(fd):
            checksum.update(chunk)
        stage = self.root / ".clarus-restore-transaction"
        stage.mkdir(mode=0o700)
        (stage / "temporary").touch()
        discard = stage.with_name(stage.name + ".cleanup")
        original = os.rmdir

        def interrupt(name, *args, **kwargs):
            if name == discard.name:
                raise InterruptedError
            return original(name, *args, **kwargs)

        with patch.object(os, "rmdir", side_effect=interrupt):
            with self.assertRaises(InterruptedError):
                volume_tool.finish_restore(
                    fd, stage.name, checksum.hexdigest(), retire_to=discard.name
                )
        self.assertFalse(stage.exists())
        self.assertEqual(list(discard.iterdir()), [])
        self.assertTrue(
            volume_tool.finish_restore(fd, discard.name, checksum.hexdigest())
        )
        self.assertTrue(payload.is_file())

    def test_restore_can_resume_after_publication_before_cleanup(self):
        source = self.root / "backup-content"
        source.mkdir()
        (source / "one").write_bytes(b"one")
        (source / "two").write_bytes(b"two")
        source_fd = os.open(source, os.O_DIRECTORY)
        self.addCleanup(os.close, source_fd)
        package = b"".join(volume_tool.archive_chunks(source_fd))
        target = self.root / "volume"
        target.mkdir()
        target_fd = os.open(target, os.O_DIRECTORY)
        self.addCleanup(os.close, target_fd)
        spec = {"token": "fixture", "digest": hashlib.sha256(package).hexdigest()}

        with (
            patch.object(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(package))),
            patch.object(volume_tool, "finish_restore", side_effect=InterruptedError),
        ):
            with self.assertRaises(InterruptedError):
                volume_tool.restore(target_fd, spec)
        stage = target / ".clarus-restore-fixture"
        self.assertTrue((stage / "ready").is_file())
        published = {name: (target / name).stat().st_ino for name in ("one", "two")}
        with patch.object(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(package))):
            volume_tool.restore(target_fd, spec)
        self.assertFalse(stage.exists())
        self.assertEqual(
            {name: (target / name).stat().st_ino for name in published}, published
        )

    def test_restore_preserves_a_staging_directory_with_unexpected_mode(self):
        stage = self.root / ".clarus-restore-fixture"
        stage.mkdir(mode=0o755)
        (stage / "unknown").write_text("preserve")
        fd = os.open(self.root, os.O_DIRECTORY)
        self.addCleanup(os.close, fd)
        with self.assertRaisesRegex(ValueError, "Temporário de restauração inseguro"):
            volume_tool.restore(fd, {"token": "fixture", "digest": "0" * 64})
        self.assertEqual((stage / "unknown").read_text(), "preserve")


if __name__ == "__main__":
    unittest.main()
