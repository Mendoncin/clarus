"""Read owner input from a private operator channel, then run one maintenance job."""

import fcntl
import json
import os
import runpy
import secrets
import subprocess
import sys
from pathlib import Path

LOCK = "/run/clarus-operation.lock"


def receive(stream, environment):
    try:
        payload = json.load(stream)
    except (ValueError, TypeError):
        raise ValueError("invalid maintenance payload") from None
    if (
        environment not in {"production", "staging"}
        or not isinstance(payload, dict)
        or payload.get("environment") != environment
    ):
        raise ValueError("maintenance environment mismatch")
    secret = payload.get("owner")
    if (
        not isinstance(secret, str)
        or not secret.strip()
        or any(ord(c) < 32 or ord(c) == 127 for c in secret)
    ):
        raise ValueError("invalid owner input")
    return secret


def run_maintenance(
    action,
    secret,
    host,
    runtime,
    *,
    compose_file="/opt/clarus-ops/compose.yaml",
    environment=None,
    capture=False,
    timeout=None,
):
    actions = {
        "migrate": ["migrate"],
        "migrate_check": ["migrate", "python", "manage.py", "migrate", "--check"],
        "grants": ["grants"],
        "verify_only": ["grants", "-v", "verify_only=1", "-f", "/policy/grants.sql"],
    }
    args = actions[action] if isinstance(action, str) else action
    service = args[0]
    runtime.mkdir(mode=0o700)
    env = runtime / (service + ".env")
    try:
        values = {"PGSSLMODE": "verify-full", "PGSSLROOTCERT": "/run/clarus/rds-ca.pem"}
        if service == "grants":
            values.update(
                PGUSER="clarus_owner",
                PGHOST=host,
                PGDATABASE="clarus_local",
                PGPASSWORD=secret,
            )
        else:
            values.update(
                CLARUS_PROCESS_ROLE="migrate",
                DB_USER="clarus_owner",
                DB_PASSWORD=secret,
                DB_HOST=host,
                DB_NAME="clarus_local",
                DB_PORT="5432",
                DJANGO_SECRET_KEY=secrets.token_urlsafe(48),
            )
        with os.fdopen(
            os.open(env, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
        ) as out:
            for key, value in values.items():
                out.write(f"{key}={value}\n")
        return subprocess.run(
            [
                "docker",
                "compose",
                "-f",
                str(compose_file),
                "run",
                "--pull",
                "never",
                "--rm",
                "--no-deps",
                "-T",
                *args,
            ],
            check=True,
            stdin=subprocess.DEVNULL,
            env=environment,
            text=True,
            capture_output=capture,
            timeout=timeout,
        )
    finally:
        env.unlink(missing_ok=True)
        runtime.rmdir()


def main():
    environment = os.environ["CLARUS_ENV"]
    secret = receive(sys.stdin, environment)
    host = os.environ["DB_HOST"]
    if not host or any(ord(c) < 32 or ord(c) == 127 for c in host):
        raise ValueError("invalid maintenance input")
    os.umask(0o077)
    if (
        subprocess.check_output(
            ["findmnt", "-n", "-o", "FSTYPE", "-T", "/run"], text=True
        ).strip()
        != "tmpfs"
    ):
        raise SystemExit("maintenance requires tmpfs at /run")
    # Shared with the stack unit: no start or recovery overlaps this operation.
    lock = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("another Clarus operation is in progress") from None
    subprocess.run(["/usr/local/sbin/clarus-mount-data"], check=True)
    subprocess.run(["mountpoint", "-q", "/srv/clarus"], check=True)
    if (
        json.loads(Path("/srv/clarus/.clarus-volume-v1").read_bytes())["environment"]
        != environment
    ):
        raise SystemExit("maintenance volume environment mismatch")
    root = Path(__file__).resolve().parents[1]
    subprocess.run([root / "systemd/check-phase"], check=True)
    stack = runpy.run_path(str(root / "systemd/stack"))
    stack["release_environment"]()
    if sys.argv[1:] not in (["migrate"], ["grants"], ["verify_only"]):
        raise SystemExit("unsupported standalone maintenance action")
    run_maintenance(
        sys.argv[1],
        secret,
        host,
        Path("/run/clarus-maintenance"),
        compose_file=stack["compose_command"]()[-1],
    )


if __name__ == "__main__":
    main()
