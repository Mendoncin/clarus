"""D-14/B1: narrow C01 I/O boundary, never a general Docker/SQL proxy.

The reviewed historical function is executed with its original code object and
assertions. Only its local subprocess/psycopg dependencies receive facades.
No process-wide patch can accidentally intercept preflight or other tests.
"""

import builtins
import hashlib
import os
import re
import subprocess
from types import FunctionType, SimpleNamespace

from .systemic_support import preflight, require

ORIGINAL = "backend/tests/test_f07_remediation.py::test_C01_real_pg_dump_restore_keeps_authority_current"
ADAPTED = "backend/tests/test_systemic_c01.py::test_C01_owned_dump_restore_keeps_authority_current"


class C01Boundary:
    def __init__(self, owned_manifest, test_database):
        import psycopg

        self.m = dict(owned_manifest)
        expected = (
            "test_clarus_f07_bk023"
            if self.m.get("profile") == "r5-f07"
            else "test_bk023"
        )
        require(test_database == expected, "C01 exact source database")
        self.source = test_database
        self.clone = self.source + "_restore"
        require(len(self.clone.encode()) <= 63, "C01 restore identifier length")
        self.raw_connect = psycopg.connect
        self.raw_run = subprocess.run
        self.sql = psycopg.sql
        self.creation_authorized = False
        self.clone_oid = None
        self.dump_digest = None
        self.events = []
        self._proof()

    def _proof(self):
        actual = preflight()  # validates resource ownership before any access
        for key in ("run", "root", "pg_id", "pg_port", "pg_system_id"):
            require(actual.get(key) == self.m.get(key), "C01 manifest identity: " + key)
        require(re.fullmatch(r"[a-f0-9]{64}", self.m["pg_id"]), "C01 immutable PG ID")
        require(
            self.m.get("profile") in {"pg-only", "r5-f07"}, "C01 dedicated PG profile"
        )
        require(os.environ.get("DB_HOST") == "127.0.0.1", "C01 worker host")
        require(os.environ.get("DB_PORT") == str(self.m["pg_port"]), "C01 worker port")
        return actual

    def _connect(self, database):
        self._proof()
        require(
            database in {"postgres", self.source, self.clone}, "C01 database allowlist"
        )
        connection = self.raw_connect(
            host="127.0.0.1",
            port=self.m["pg_port"],
            dbname=database,
            user="bk023",
            password=self.m["run"],
            autocommit=True,
            connect_timeout=5,
            options="-c statement_timeout=15000 -c lock_timeout=10000",
        )
        try:
            identity = connection.execute(
                "SELECT system_identifier::text FROM pg_control_system()"
            ).fetchone()[0]
            require(
                identity == self.m["pg_system_id"], "C01 PostgreSQL cluster identity"
            )
            require(
                connection.execute("SELECT current_user, current_database()").fetchone()
                == ("bk023", database),
                "C01 authenticated database identity",
            )
            require(
                connection.execute(
                    "SELECT rolsuper OR rolcreatedb FROM pg_roles WHERE rolname=current_user"
                ).fetchone()
                == (True,),
                "C01 own-role database privileges",
            )
        except BaseException:
            connection.close()
            raise
        return connection

    def _database(self, connection, name):
        require(name in {self.source, self.clone}, "C01 catalog name allowlist")
        return connection.execute(
            "SELECT oid, pg_get_userbyid(datdba) FROM pg_database WHERE datname=%s",
            (name,),
        ).fetchone()

    def prepare(self):
        self._proof()
        with self._connect("postgres") as connection:
            source = self._database(connection, self.source)
            require(source and source[1] == "bk023", "C01 source database ownership")
            require(
                not self._database(connection, self.clone), "C01 restore already exists"
            )
        for binary in ("pg_dump", "pg_restore"):
            result = self.run_owned(
                [self.docker_binary, "exec", self.m["pg_id"], binary, "--version"],
                capture_output=True,
                check=True,
                timeout=10,
            )
            require(
                result.stdout.startswith(binary.encode() + b" "),
                "C01 tool availability",
            )

    @property
    def docker_binary(self):
        return "docker.exe" if os.name == "nt" else "docker"

    def command(self, operation):
        if operation == "dump":
            return [
                self.docker_binary,
                "exec",
                self.m["pg_id"],
                "pg_dump",
                "-Fc",
                "-U",
                "bk023",
                self.source,
            ]
        require(operation == "restore", "C01 operation allowlist")
        return [
            self.docker_binary,
            "exec",
            "-i",
            self.m["pg_id"],
            "pg_restore",
            "--exit-on-error",
            "-U",
            "bk023",
            "-d",
            self.clone,
        ]

    def run_owned(self, command, **kwargs):
        self._proof()
        require(
            type(command) is list and all(type(x) is str for x in command),
            "C01 structured Docker command",
        )
        dump, restore = self.command("dump"), self.command("restore")
        versions = [
            [self.docker_binary, "exec", self.m["pg_id"], binary, "--version"]
            for binary in ("pg_dump", "pg_restore")
        ]
        require(command in [dump, restore, *versions], "C01 Docker command allowlist")
        require(
            set(kwargs) <= {"capture_output", "check", "timeout", "input"},
            "C01 subprocess options",
        )
        require(
            kwargs.get("capture_output") is True and kwargs.get("check") is True,
            "C01 captured checked command",
        )
        require(
            type(kwargs.get("timeout")) is int and 0 < kwargs["timeout"] <= 60,
            "C01 bounded command",
        )
        if command == restore:
            require(self.creation_authorized, "C01 restore before own CREATE")
            require(type(kwargs.get("input")) is bytes, "C01 binary dump input")
            require(
                hashlib.sha256(kwargs["input"]).hexdigest() == self.dump_digest,
                "C01 exact dump input",
            )
        else:
            require("input" not in kwargs, "C01 unexpected stdin")
        # Recheck the real cluster before invoking any client inside the proven ID.
        with self._connect("postgres") as connection:
            if command == restore:
                self._owned_clone(connection)
        result = self.raw_run(command, **kwargs)
        if command == dump:
            self.dump_digest = hashlib.sha256(result.stdout).hexdigest()
        self.events.append(
            {
                "operation": "dump"
                if command == dump
                else "restore"
                if command == restore
                else "tool-version",
                "owned_id_verified": True,
            }
        )
        return result

    def historical_run(self, command, **kwargs):
        # Match two whole argv structures; never replace strings in arbitrary commands.
        for operation in ("dump", "restore"):
            owned = self.command(operation)
            historical = [*owned]
            historical[3 if operation == "restore" else 2] = "clarus-bk012-postgres"
            if command == historical:
                return self.run_owned(owned, **kwargs)
        require(False, "C01 unexpected historical Docker command")

    def historical_connect(self, **kwargs):
        require(
            kwargs
            == {
                "host": "127.0.0.1",
                "port": 55432,
                "dbname": "postgres",
                "user": "bk023",
                "password": self.m["run"],
                "autocommit": True,
            },
            "C01 unexpected historical connection",
        )
        return GuardedAdmin(self, self._connect("postgres"))

    def _owned_clone(self, connection):
        require(self.creation_authorized, "C01 clone was not created by this boundary")
        row = self._database(connection, self.clone)
        require(row and row[1] == "bk023", "C01 clone ownership")
        require(
            self.clone_oid is None or row[0] == self.clone_oid, "C01 clone OID changed"
        )
        return row

    def close(self):
        if self.creation_authorized:
            with self._connect("postgres") as connection:
                if self._database(connection, self.clone):
                    self._owned_clone(connection)
                    connection.execute(
                        self.sql.SQL("DROP DATABASE {} WITH (FORCE)").format(
                            self.sql.Identifier(self.clone)
                        )
                    )
                require(
                    not self._database(connection, self.clone), "C01 cleanup residue"
                )
            self.creation_authorized = False
            self.events.append({"operation": "cleanup", "clone_absent": True})

    def invoke(self, historical_function, *args):
        self.prepare()
        import psycopg

        facade = SimpleNamespace(connect=self.historical_connect, sql=psycopg.sql)

        def local_import(name, *args, **kwargs):
            return (
                facade
                if name == "psycopg"
                else builtins.__import__(name, *args, **kwargs)
            )

        namespace = {
            **historical_function.__globals__,
            "subprocess": SimpleNamespace(run=self.historical_run),
            "__builtins__": {**vars(builtins), "__import__": local_import},
        }
        adapted = FunctionType(historical_function.__code__, namespace)
        require(
            adapted.__code__ is historical_function.__code__,
            "C01 unchanged logical body",
        )
        try:
            return adapted(*args)
        finally:
            self.close()


class GuardedAdmin:
    def __init__(self, boundary, connection):
        self.boundary, self.connection = boundary, connection

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.connection.close()

    def execute(self, statement, params=None):
        b, connection = self.boundary, self.connection
        b._proof()
        text = (
            statement if isinstance(statement, str) else statement.as_string(connection)
        )
        if text == "SELECT 1 FROM pg_database WHERE datname=%s":
            require(params == (b.clone,), "C01 catalog query target")
            return connection.execute(statement, params)
        create = (
            b.sql.SQL("CREATE DATABASE {}")
            .format(b.sql.Identifier(b.clone))
            .as_string()
        )
        drop = (
            b.sql.SQL("DROP DATABASE {} WITH (FORCE)")
            .format(b.sql.Identifier(b.clone))
            .as_string()
        )
        require(
            params is None and text in {create, drop}, "C01 SQL operation allowlist"
        )
        if text == create:
            require(not b.creation_authorized, "C01 repeated CREATE")
            require(not b._database(connection, b.clone), "C01 restore already exists")
            # Intent is recorded before CREATE so timeout cleanup can recheck only
            # this exact, previously absent name in the same owned cluster.
            b.creation_authorized = True
            result = connection.execute(statement)
            b.clone_oid = b._owned_clone(connection)[0]
        else:
            b._owned_clone(connection)
            result = connection.execute(statement)
            b.creation_authorized = False
        b.events.append(
            {
                "operation": "create" if text == create else "drop",
                "owned_name_verified": True,
            }
        )
        return result
