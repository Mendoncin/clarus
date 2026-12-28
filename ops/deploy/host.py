"""Docker/systemd adapter. External evidence uses an operator-controlled channel."""

import os
import re
import runpy
import stat
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from artifact import (
    extract,
    image_migrations,
    json_bytes,
    load_json,
    sha,
    verify_extracted,
)

ROOT = Path(__file__).resolve().parents[1]
VOLUME = Path("/srv/clarus")
STAGING_ROOT = Path("/run")
UNIT = "clarus-stack.service"
ATTESTOR = Path("/etc/clarus/deploy-evidence")
STACK = runpy.run_path(str(ROOT / "systemd/stack"))
MAINTENANCE = runpy.run_path(str(ROOT / "secrets/maintenance.py"))
SERVICES = STACK["STOP_ORDER"]
QUEUE = r"""
import json, os, redis
from kombu.transport.redis import Channel
connection = redis.Redis.from_url(
    os.environ["CELERY_BROKER_URL"], ssl_ca_certs="/run/clarus/valkey-ca.pem",
    ssl_cert_reqs="required", ssl_check_hostname=True, socket_timeout=3,
    socket_connect_timeout=3)
prefix = "clarus:broker:"
print(json.dumps({
    "queued": sum(connection.llen(prefix + "celery" + (Channel.sep + str(n) if n else ""))
                  for n in Channel.priority_steps),
    "unacked": connection.hlen(prefix + "unacked"),
    "unacked_index": connection.zcard(prefix + "unacked_index"),
}))
"""
SCHEMA = """
import json
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
e = MigrationExecutor(connection)
e.loader.check_consistent_history(connection)
plan = e.migration_plan(e.loader.graph.leaf_nodes())
assert not any(backwards for _, backwards in plan)
print(json.dumps({
    "applied": sorted(".".join(node) for node in e.loader.applied_migrations),
    "pending": [m.app_label + "." + m.name for m, _ in plan],
}))
"""


class HostError(ValueError):
    pass


def insist(value, message):
    if not value:
        raise HostError(message)


@contextmanager
def host_lock(wait=0):
    with STACK["operation"](wait=wait) as owned:
        insist(owned, "another operation holds the lock")
        yield


def run(*args, env=None, cwd=None, timeout=60, data=None, check=True, detached=False):
    result = subprocess.run(
        [str(arg) for arg in args],
        env=env,
        cwd=cwd,
        input=data,
        stdin=subprocess.DEVNULL if data is None else None,
        capture_output=True,
        timeout=timeout,
        start_new_session=detached,
    )
    if check:
        insist(result.returncode == 0, "failed host command: " + Path(args[0]).name)
    return result


class Host:
    def __init__(self, reference, manifest, files, owner_channel):
        self.plan = VOLUME / "deploy/plan.json"
        self.release = VOLUME / "deploy/releases" / reference
        self.manifest = manifest
        self.files = files
        self.root = self.release / "ops"
        self.owner_channel = owner_channel
        self.secret = None
        self.environment = os.environ["CLARUS_ENV"]
        self.repository = os.environ["APP_REPOSITORY"]
        insist(
            re.fullmatch(r"[a-z0-9./:_-]+", self.repository), "invalid image repository"
        )
        self.image = self.repository + "@" + manifest["image"]
        self.env = dict(os.environ, APP_SHA256=manifest["image"][7:])
        self.prepared_runtime = False
        self.staging = None

    def close(self):
        if self.staging is not None:
            self.staging.cleanup()
            self.staging = None

    def identity(self):
        run("mountpoint", "-q", VOLUME)
        run("/usr/local/sbin/clarus-mount-data")
        insist(not self.plan.parent.is_symlink(), "invalid deploy state directory")
        marker = VOLUME / ".clarus-volume-v1"
        insist(not marker.is_symlink(), "invalid volume marker")
        value = load_json(marker.read_bytes())
        insist(
            value["environment"] == self.environment,
            "environment and volume do not match",
        )
        settings = (
            "APP_REPOSITORY",
            "APP_SHA256",
            "AWS_DEFAULT_REGION",
            "DB_HOST",
            "PUBLIC_HOST",
            "CLARUS_INSTITUTION_AI_RATE",
            "CLARUS_S3_ENDPOINT",
            "CLARUS_S3_REGION",
            "CLARUS_S3_BUCKET",
        )
        configuration = {
            "env": {name: os.environ[name] for name in settings},
            "rds_ca": sha(Path("/etc/clarus/rds-ca.pem").read_bytes()),
            "tls": sha(Path("/etc/clarus/caddy-tls").read_bytes()),
        }
        return {
            "environment": self.environment,
            "volume": value["volume_id"],
            "uuid": value["uuid"],
            "configuration": sha(json_bytes(configuration)),
        }

    def verify(self):
        run(ROOT / "systemd/compose-version")
        inventory = image_migrations(
            lambda *args: run(*args).stdout, self.image, self.manifest
        )
        insist(inventory == self.manifest["migrations"], "image migration bytes differ")
        for image in self.manifest["third_party"]:
            run("docker", "image", "inspect", image)
        insist(
            not self.release.parent.is_symlink(), "invalid release installation path"
        )
        if self.release.exists():
            verify_extracted(self.files, self.release)
        else:
            self.staging = tempfile.TemporaryDirectory(
                prefix="clarus-release-", dir=STAGING_ROOT
            )
            verified = Path(self.staging.name) / "verified"
            extract(self.files, verified)
            self.root = verified / "ops"
        run(
            "docker",
            "compose",
            "-f",
            self.root / "compose.yaml",
            "config",
            "--quiet",
            env=self.env,
        )

    def install(self):
        if self.staging is not None:
            self.release.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            extract(self.files, self.release)
            self.root = self.release / "ops"
            self.close()

    def verify_installed(self):
        verify_extracted(self.files, self.release)

    def evidence(self, check, plan, **extra):
        status = ATTESTOR.lstat()
        insist(
            stat.S_ISREG(status.st_mode)
            and status.st_uid == 0
            and status.st_mode & 0o022 == 0
            and status.st_mode & 0o100,
            "invalid operator evidence channel",
        )
        # Only the request and structured response cross this boundary.
        result = run(
            ATTESTOR,
            check,
            data=json_bytes({"plan": plan, **extra}),
            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"},
            timeout=120,
        )
        return load_json(result.stdout)

    def preflight(self, plan, *, cancel=False):
        insist(
            run("docker", "info", "--format", "{{.LiveRestoreEnabled}}").stdout.strip()
            == b"false",
            "unexpected daemon live-restore setting",
        )
        run(
            "openssl",
            "x509",
            "-in",
            "/etc/clarus/rds-ca.pem",
            "-noout",
            "-checkend",
            "0",
        )
        insist(
            run("findmnt", "-n", "-o", "FSTYPE", "-T", "/run").stdout.strip()
            == b"tmpfs",
            "maintenance requires tmpfs",
        )
        insist(os.statvfs(VOLUME).f_bavail > 0, "volume lacks free space")
        evidence = self.evidence("preflight", plan, cancel=cancel)
        for key in (
            "rds",
            "s3",
            "secrets",
            "certificates",
            "compatibility",
            "writers_controlled",
        ):
            insist(evidence.get(key) is True, "preflight evidence failed: " + key)
        return evidence["origin_present"]

    def source(self, plan):
        return self.evidence("source", plan)["fingerprint"]

    def backup(self, plan):
        return self.evidence("backup", plan)

    def revalidate_backup(self, plan, schema, challenge):
        return self.evidence(
            "revalidate-backup", plan, schema=schema, challenge=challenge
        )

    def forward_compatible(self, plan, schema):
        return self.evidence("forward", plan, schema=schema).get("compatible") is True

    def origin_compatible(self, plan):
        return self.evidence("cancel", plan).get("compatible") is True

    @staticmethod
    def ingress_closed():
        # A DNAT-published port can have no listener in ss when the Docker
        # userland proxy is disabled. Check active Docker bindings as well.
        ids = STACK["query"]("ps", "-q").split()
        if ids:
            bindings = STACK["query"](
                "inspect",
                "--format",
                "{{json .NetworkSettings.Ports}}",
                *ids,
                timeout=15,
            ).splitlines()
            for mapping in bindings:
                for ports in (load_json(mapping) or {}).values():
                    if any(
                        binding["HostPort"] in {"80", "443"}
                        for binding in (ports or [])
                    ):
                        return False
        return not run("ss", "-H", "-ltn", "sport = :80 or sport = :443").stdout.strip()

    @staticmethod
    def stop_proof():
        try:
            state = run(
                "systemctl", "show", "-p", "ActiveState", "--value", UNIT
            ).stdout.strip()
            STACK["require_daemon"]()
            if state not in {b"inactive", b"failed"} or any(
                STACK["containers"](service)
                for service in (*SERVICES, "migrate", "grants")
            ):
                return "incomplete"
            return "stopped" if Host.ingress_closed() else "incomplete"
        except (
            OSError,
            KeyError,
            TypeError,
            subprocess.SubprocessError,
            ValueError,
            STACK["Unavailable"],
        ):
            return "UNKNOWN"

    def stop(self):
        try:
            status = STACK["stop"]()
            if status == STACK["STOPPED"]:
                run("systemctl", "stop", UNIT, timeout=550, check=False)
        except (OSError, subprocess.SubprocessError, ValueError):
            return "UNKNOWN"
        self.prepared_runtime = False
        if status == STACK["UNKNOWN"]:
            return "UNKNOWN"
        if status != STACK["STOPPED"]:
            return "incomplete"
        return self.stop_proof()

    def compose(self, *args, timeout=180, **options):
        return run(
            "docker",
            "compose",
            "-f",
            self.root / "compose.yaml",
            *args,
            env=self.env,
            timeout=timeout,
            **options,
        )

    def prepare(self):
        if not self.prepared_runtime:
            root = STACK["LIVE"].parent
            insist(not root.is_symlink(), "invalid runtime directory")
            root.mkdir(mode=0o700, exist_ok=True)
            status = root.stat()
            insist(
                stat.S_ISDIR(status.st_mode)
                and status.st_uid == os.geteuid()
                and stat.S_IMODE(status.st_mode) == 0o700,
                "runtime directory must be private",
            )
            STACK["clear_generations"]()
            run(self.root / "systemd/prepare", env=self.env, cwd=self.root, timeout=180)
            self.prepared_runtime = True

    def queue(self):
        self.prepare()
        self.compose("up", "-d", "--no-deps", "--wait", "broker")
        try:
            return load_json(
                self.compose(
                    "run",
                    "--pull",
                    "never",
                    "--rm",
                    "--no-deps",
                    "-T",
                    "worker",
                    "python",
                    "-c",
                    QUEUE,
                    timeout=45,
                ).stdout
            )
        finally:
            # The caller proves full shutdown again before accepting the point.
            self.compose("stop", "broker")

    def owner(self, action):
        if self.secret is None:
            self.secret = MAINTENANCE["receive"](self.owner_channel, self.environment)
        try:
            return MAINTENANCE["run_maintenance"](
                action,
                self.secret,
                self.env["DB_HOST"],
                Path("/run/clarus-maintenance"),
                compose_file=self.root / "compose.yaml",
                environment=self.env,
                capture=True,
                timeout=900,
            ).stdout
        except subprocess.SubprocessError:
            raise HostError(
                "owner operation failed; inspect the protected host records"
            ) from None

    def schema(self):
        return load_json(
            self.owner(
                ["migrate", "python", "manage.py", "shell", "-v", "0", "-c", SCHEMA]
            )
        )

    def verify_owner(self):
        result = self.owner(
            [
                "grants",
                "-Atq",
                "-c",
                "SELECT session_user = 'clarus_owner' AND current_user = 'clarus_owner' "
                "AND current_database() = 'clarus_local'",
            ]
        )
        insist(result.strip() == "t", "owner session is unavailable")

    def migrate(self):
        self.owner("migrate")

    def grants(self):
        self.owner("grants")

    def verify_grants(self):
        self.owner("verify_only")

    def migrate_check(self):
        self.owner("migrate_check")

    def health_before_start(self):
        self.prepare()
        self.compose("up", "-d", "--wait", "broker", "cache")
        for command in (
            ("readiness",),
            ("reconcile_jobs", "--dry-run"),
            ("document_recovery_status", "--all", "--check"),
        ):
            self.compose(
                "run",
                "--pull",
                "never",
                "--rm",
                "--no-deps",
                "-T",
                "api",
                "python",
                "manage.py",
                *command,
            )

    def start_internal(self):
        for service in ("worker", "reconciler", "api"):
            self.compose("up", "-d", "--no-deps", "--wait", service)

    def verify_internal(self):
        self.compose("exec", "-T", "api", "python", "manage.py", "readiness")
        self.compose(
            "exec",
            "-T",
            "reconciler",
            "python",
            "/opt/clarus/reconcile_periodic.py",
            "--health",
        )
        insist(
            not STACK["containers"]("ingress"),
            "ingress already open before internal verification",
        )

    def start_ingress(self):
        insist(self.ingress_closed(), "ingress ports are occupied")
        self.compose("up", "-d", "--no-deps", "--wait", "ingress")

    def smoke(self, plan):
        insist(
            self.evidence("smoke", plan).get("passed") is True,
            "authorized external smoke failed",
        )

    def close_ingress(self):
        try:
            # A terminal signal can reach the Compose child as well as Python.
            self.compose("stop", "ingress", detached=True, check=False)
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            return (
                "stopped"
                if not STACK["containers"]("ingress") and self.ingress_closed()
                else "incomplete"
            )
        except (
            OSError,
            KeyError,
            TypeError,
            subprocess.SubprocessError,
            ValueError,
            STACK["Unavailable"],
        ):
            return "UNKNOWN"

    def handoff(self):
        STACK["require_daemon"]()
        verify_extracted(self.files, self.release)
        compose_file = self.release / "ops/compose.yaml"
        services = {}
        for name in SERVICES:
            identifiers = STACK["containers"](name)
            insist(len(identifiers) == 1, "handoff could not identify each service")
            services[name] = identifiers[0]
        rows = load_json(run("docker", "inspect", *services.values()).stdout)
        insist(len(rows) == len(services), "incomplete service inspection")
        images = {}
        for (name, identifier), row in zip(services.items(), rows, strict=True):
            config, state = row["Config"], row["State"]
            labels, image = config["Labels"], config["Image"]
            insist(
                row["Id"].startswith(identifier)
                and labels["com.docker.compose.service"] == name
                and labels["com.docker.compose.project.config_files"]
                == str(compose_file)
                and (
                    image == self.image
                    if name in {"api", "worker", "reconciler"}
                    else image in self.manifest["third_party"]
                ),
                "service does not belong to the verified release",
            )
            if image not in images:
                images[image] = (
                    run("docker", "image", "inspect", "-f", "{{.Id}}", image)
                    .stdout.decode()
                    .strip()
                )
            insist(row["Image"] == images[image], "service image identity changed")
            insist(
                state["Running"]
                and state.get("Health", {}).get("Status", "healthy") == "healthy",
                "runtime degraded during handoff",
            )
        return services

    def supervise(self):
        run("systemctl", "reset-failed", UNIT, check=False)
        run("systemctl", "start", "--no-block", UNIT)

    def wait_supervision(self):
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            state = run(
                "systemctl", "show", "-p", "ActiveState", "--value", UNIT, timeout=5
            ).stdout.strip()
            if state == b"active":
                return
            insist(state != b"failed", "systemd refused the pending handoff")
            time.sleep(0.5)
        raise HostError("systemd did not confirm supervision")

    def supervision(self):
        result = (
            run(
                "systemctl",
                "show",
                "-p",
                "ActiveState,SubState,MainPID,InvocationID",
                UNIT,
                timeout=5,
            )
            .stdout.decode()
            .splitlines()
        )
        values = dict(line.split("=", 1) for line in result)
        invocation = values["InvocationID"]
        insist(
            values["ActiveState"] == "active"
            and values["SubState"] == "running"
            and int(values["MainPID"]) > 0
            and re.fullmatch("[0-9a-f]{32}", invocation)
            and STACK["invocation_file"]().read_text() == invocation,
            "systemd supervision is unverified",
        )
        return invocation
