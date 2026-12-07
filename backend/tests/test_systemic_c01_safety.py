"""B1 rejection controls: no Docker mutation or SQL write may be reached."""

import copy
import os
import unittest
from unittest.mock import MagicMock, Mock, patch

from .systemic_c01 import C01Boundary, GuardedAdmin
from .systemic_support import EnvironmentRejected, validate_container


class C01SafetyTests(unittest.TestCase):
    def setUp(self):
        self.m = {
            "profile": "pg-only",
            "run": "a" * 32,
            "root": "owned-test-root",
            "pg_id": "b" * 64,
            "pg_port": 19901,
            "pg_system_id": "own-cluster",
        }
        self.proof = patch("tests.systemic_c01.preflight", return_value=self.m)
        self.preflight = self.proof.start()
        self.addCleanup(self.proof.stop)
        environment = patch.dict(os.environ, DB_HOST="127.0.0.1", DB_PORT="19901")
        environment.start()
        self.addCleanup(environment.stop)
        self.boundary = C01Boundary(self.m, "test_bk023")
        self.boundary.raw_run = Mock()
        self.boundary.raw_connect = Mock()

    def assert_no_access(self, operation):
        with self.assertRaises(EnvironmentRejected):
            operation()
        self.boundary.raw_run.assert_not_called()
        self.boundary.raw_connect.assert_not_called()

    def test_foreign_container_id(self):
        self.preflight.return_value = {**self.m, "pg_id": "c" * 64}
        self.assert_no_access(
            lambda: self.boundary.run_owned(self.boundary.command("dump"))
        )

    def test_mismatched_container_label_is_rejected_before_commands(self):
        info = {
            "Id": self.m["pg_id"],
            "Name": "/bk023-pg-" + self.m["run"],
            "Config": {
                "Image": "pgvector/pgvector:pg18",
                "Labels": {"clarus.bk023.owner": "other"},
            },
        }
        self.preflight.side_effect = lambda: validate_container(self.m, "pg", info)
        self.assert_no_access(lambda: self.boundary.prepare())

    def test_reserved_port_changed(self):
        self.preflight.return_value = {**self.m, "pg_port": 19902}
        self.assert_no_access(lambda: self.boundary.prepare())

    def test_worker_targets_another_service(self):
        with patch.dict(os.environ, DB_HOST="192.0.2.1", DB_PORT="55432"):
            self.assert_no_access(lambda: self.boundary.prepare())

    def test_unproven_ownership(self):
        self.preflight.side_effect = EnvironmentRejected("ownership unavailable")
        self.assert_no_access(lambda: self.boundary.prepare())

    def test_direct_historical_container_command_is_never_executed(self):
        command = self.boundary.command("dump")
        command[2] = "clarus-bk012-postgres"
        self.assert_no_access(
            lambda: self.boundary.run_owned(
                command, capture_output=True, check=True, timeout=45
            )
        )

    def test_unexpected_docker_command_or_options(self):
        for command in (
            ["docker", "rm", self.m["pg_id"]],
            [*self.boundary.command("dump"), ";", "docker", "rm", "other"],
            "docker exec arbitrary",
        ):
            with self.subTest(command=command):
                self.assert_no_access(lambda: self.boundary.historical_run(command))
        self.assert_no_access(
            lambda: self.boundary.run_owned(
                self.boundary.command("dump"),
                capture_output=True,
                check=True,
                timeout=45,
                shell=True,
            )
        )

    def test_foreign_host_port_or_credentials_in_local_facade(self):
        original = {
            "host": "127.0.0.1",
            "port": 55432,
            "dbname": "postgres",
            "user": "bk023",
            "password": self.m["run"],
            "autocommit": True,
        }
        for key, value in (
            ("host", "localhost"),
            ("port", 55433),
            ("dbname", "shared"),
            ("user", "postgres"),
        ):
            with self.subTest(key=key):
                self.assert_no_access(
                    lambda: self.boundary.historical_connect(**{**original, key: value})
                )
        # The literal historical port can only enter the narrow local facade;
        # no general psycopg connection is patched or authorized to reach it.
        self.assertNotEqual(self.m["pg_port"], original["port"])

    def test_database_outside_allowlist(self):
        self.assert_no_access(lambda: C01Boundary(self.m, "test_clarus_f07_bk023"))
        connection = Mock()
        with self.assertRaises(EnvironmentRejected):
            self.boundary._database(connection, "shared_database")
        connection.execute.assert_not_called()

    def test_wrong_cluster_closes_connection_before_docker_or_writes(self):
        connection = MagicMock()
        connection.execute.return_value.fetchone.return_value = ("foreign-cluster",)
        self.boundary.raw_connect.return_value = connection
        with self.assertRaises(EnvironmentRejected):
            self.boundary._connect("postgres")
        connection.close.assert_called_once()
        self.boundary.raw_run.assert_not_called()
        self.assertEqual(
            connection.execute.call_args.args[0],
            "SELECT system_identifier::text FROM pg_control_system()",
        )

    def test_preexisting_restore_is_never_overwritten_or_cleaned(self):
        connection = MagicMock()
        connection.execute.side_effect = AssertionError("destructive SQL reached")
        with (
            patch.object(self.boundary, "_connect", return_value=connection),
            patch.object(
                self.boundary, "_database", side_effect=[(10, "bk023"), (11, "bk023")]
            ),
            self.assertRaisesRegex(EnvironmentRejected, "already exists"),
        ):
            self.boundary.prepare()
        self.boundary.close()
        connection.execute.assert_not_called()
        self.boundary.raw_run.assert_not_called()
        self.assertFalse(self.boundary.creation_authorized)

    def test_sql_outside_exact_create_drop_allowlist(self):
        connection = Mock()
        admin = GuardedAdmin(self.boundary, connection)
        for sql in (
            "DROP DATABASE shared WITH (FORCE)",
            "CREATE DATABASE shared",
            "SELECT pg_terminate_backend(1)",
        ):
            with self.subTest(sql=sql), self.assertRaises(EnvironmentRejected):
                admin.execute(sql)
        connection.execute.assert_not_called()

    def test_clone_identity_change_blocks_drop(self):
        connection = Mock()
        self.boundary.creation_authorized = True
        self.boundary.clone_oid = 17
        with (
            patch.object(self.boundary, "_database", return_value=(18, "bk023")),
            self.assertRaisesRegex(EnvironmentRejected, "OID changed"),
        ):
            self.boundary._owned_clone(connection)
        connection.execute.assert_not_called()

    def test_only_complete_historical_dump_restore_shapes_are_mapped(self):
        with patch.object(self.boundary, "run_owned", return_value="mapped") as run:
            for operation in ("dump", "restore"):
                owned = self.boundary.command(operation)
                old = copy.copy(owned)
                old[3 if operation == "restore" else 2] = "clarus-bk012-postgres"
                self.assertEqual(
                    self.boundary.historical_run(old, timeout=45), "mapped"
                )
                self.assertEqual(run.call_args.args[0], owned)
