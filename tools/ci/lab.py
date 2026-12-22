"""Run one qualification against services created, labelled and removed here.

lab.py lot LOT --output DIR       one lot of the global suite, or "postgres"
lab.py collect --output DIR       inventory of the global suite, nothing executed
lab.py profile R4 --output DIR    a named BK-023 profile, with PostgreSQL and Redis
lab.py migrations                 empty database, all migrations, no model drift
lab.py p5                         HTTP, Celery and MotoServer process-level proof

Data directories are tmpfs, ports are loopback only, credentials are synthetic and
removal is by unique name. Without --pull, images must already be present.
"""

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import ExitStack
from importlib.util import find_spec
from pathlib import Path

import lots

ROOT = lots.ROOT
# Tag used by the BK-023 identity checks, and the digest it must resolve to.
IMAGES = {
    "pgvector/pgvector:pg18": "sha256:2358fcba361ed2233a5ed81b5fe4ca779ccb304120ce531a3bf51c0ed7e2bc11",
    "redis:7.4.11": "sha256:44960b3100c48159a66d28c18b0588c193492e25f7551d60e51dd464fc3eca5b",
    "valkey/valkey:8.1.13": "sha256:714a930c76d0122f7233ef9a8a86341156e08db5cbeecb3ba8ca745d4e41d7cf",
}
POSTGRES, REDIS, VALKEY = IMAGES


def docker(*args, check=True):
    result = subprocess.run(
        ["docker", *args], capture_output=True, text=True, timeout=120
    )
    if check and result.returncode:
        raise SystemExit(f"docker {args[0]} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def provide(image, pull):
    """Return the pinned image. BK-023 checks its two services by tag."""
    reference = f"{image.split(':')[0]}@{IMAGES[image]}"
    if pull:
        docker("pull", "--quiet", reference)
    if image == VALKEY:
        return reference
    if pull:
        docker("tag", reference, image)
    digests = docker("image", "inspect", "--format", "{{json .RepoDigests}}", image)
    if not any(entry.endswith("@" + IMAGES[image]) for entry in json.loads(digests)):
        raise SystemExit(f"{image} is not the pinned digest")
    return image


class Resources(ExitStack):
    """Owned resources, released in reverse order even when a step fails."""

    pull = False


def service(stack, run, kind, image, port, options, command=()):
    image = provide(image, stack.pull)
    name = f"bk023-{kind}-{run}"
    # Registered first: a failed start still leaves a created container behind.
    stack.callback(docker, "rm", "--force", name, check=False)
    container = docker(
        "run", "--pull", "never", "--detach",
        "--name", name,
        "--label", f"clarus.bk023.owner={run}",
        "--label", "clarus.bk023.disposable=true",
        "--network", "bridge",
        "--publish", f"127.0.0.1::{port}",
        *options, image, *command,
    )  # fmt: skip
    address = docker("port", container, str(port)).splitlines()[0]
    return container, int(address.rsplit(":", 1)[1])


def wait_ready(container, user, database):
    # The TCP listener only opens after the image finishes its initialization.
    deadline = time.monotonic() + 90
    ready = ("exec", container, "pg_isready", "-h", "127.0.0.1", "-U", user)
    while "accepting" not in docker(*ready, "-d", database, check=False):
        if time.monotonic() > deadline:
            raise SystemExit("PostgreSQL did not become ready")
        time.sleep(0.5)


def postgres(stack, run, *, user, database, cluster=None):
    container, port = service(
        stack, run, "pg", POSTGRES, 5432,
        ("--tmpfs", "/var/lib/postgresql", "--env", f"POSTGRES_USER={user}",
         "--env", f"POSTGRES_PASSWORD={run}", "--env", f"POSTGRES_DB={database}"),
        ("postgres", "-c", f"cluster_name={cluster}") if cluster else (),
    )  # fmt: skip
    wait_ready(container, user, database)
    docker(
        "exec", container, "psql", "-U", user, "-d", "template1", "-qc",
        "CREATE EXTENSION IF NOT EXISTS vector",
    )  # fmt: skip
    return container, port


def test_environment(directory, port, run, database, **extra):
    """Nothing inherited but the tools: no credential of the caller reaches a test."""
    keep = ("PATH", "HOME", "LANG", "DOCKER_CONTEXT", "DOCKER_HOST")
    return {
        **{name: os.environ[name] for name in keep if name in os.environ},
        "TMPDIR": str(directory),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHON_DOTENV_DISABLED": "1",
        "PYTHONPATH": f"{ROOT / 'backend'}{os.pathsep}{ROOT / 'tools/ci'}",
        "DJANGO_SETTINGS_MODULE": "config.settings.test",
        "DJANGO_SECRET_KEY": "ci-synthetic",
        "OPENAI_API_KEY": "",
        "EMAIL_HOST_PASSWORD": "",
        "DB_HOST": "127.0.0.1",
        "DB_PORT": str(port),
        "DB_NAME": database,
        "DB_USER": "clarus_ci",
        "DB_PASSWORD": run,
        **extra,
    }


def execute(command, env):
    print("+", " ".join(command[:6]), "...", flush=True)
    return subprocess.run(command, cwd=ROOT, env=env).returncode


def pytest_command(output, *args):
    return [
        sys.executable, "-m", "pytest", "-p", "record", "-p", "no:cacheprovider",
        "-q", "-rfE", f"--junitxml={output / 'pytest.xml'}",
        *(f"--deselect={nodeid}" for nodeid in lots.DESELECTED), *args,
    ]  # fmt: skip


def require_environment(lot):
    """Moto brings setuptools, which the EF03 scorer refuses. Keep them apart."""
    if lot == "moto" and not find_spec("moto"):
        raise SystemExit("The moto lot needs requirements-p5-test.lock")
    if lot != "moto" and (find_spec("setuptools") or find_spec("moto")):
        raise SystemExit("This lot needs requirements-dev.lock, without setuptools")


def run_lot(stack, args, run, directory):
    require_environment(args.name)
    output = args.output.resolve() / args.name
    output.mkdir(parents=True)
    extra = {"CLARUS_CI_RECORD": str(output)}
    cluster = f"clarus_hc_{run}"
    # The F07 tests accept only clarus_f07 databases. The specialized ones accept
    # only clarus_eval databases on a cluster whose name proves it is disposable.
    database = "clarus_f07_ci"
    if args.name == "postgres":
        database = "clarus_eval_ci"
        extra["CLARUS_DISPOSABLE_PG_CLUSTER"] = cluster
    _, port = postgres(stack, run, user="clarus_ci", database=database, cluster=cluster)
    env = test_environment(directory, port, run, database, **extra)
    return execute(pytest_command(output, *lots.files(args.name)), env)


def run_collect(stack, args, run, directory):
    require_environment("moto")  # without Moto the S3 modules are not collected
    output = args.output.resolve() / "inventory"
    output.mkdir(parents=True)
    env = test_environment(directory, 1, run, "none", CLARUS_CI_RECORD=str(output))
    return execute(pytest_command(output, "--collect-only", "-qq", lots.TESTS), env)


def run_profile(stack, args, run, directory):
    root = Path(tempfile.gettempdir()) / f"clarus-bk023-{run}"
    root.mkdir(mode=0o700)
    stack.callback(shutil.rmtree, root)
    (root / "media").mkdir()
    (root / "owner").write_text(run)
    pg, pg_port = postgres(stack, run, user="bk023", database="bk023")
    redis, redis_port = service(
        stack, run, "redis", REDIS, 6379,
        ("--tmpfs", "/data"), ("redis-server", "--appendonly", "no"),
    )  # fmt: skip
    manifest = root / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "run": run,
                "root": str(root),
                "pg_id": pg,
                "redis_id": redis,
                "pg_port": pg_port,
                "redis_port": redis_port,
            }
        )
    )
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT / "backend"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHON_DOTENV_DISABLED": "1",
    }
    python = [sys.executable, "-m"]
    code = execute(
        [*python, "tests.systemic_support", "--identify", str(manifest)], env
    )
    return code or execute(
        [*python, "tests.run_systemic", "--profile", args.name,
         "--manifest", str(manifest), "--output", str(args.output)],
        env,
    )  # fmt: skip


def run_migrations(stack, args, run, directory):
    _, port = postgres(stack, run, user="clarus_ci", database="clarus_ci")
    env = test_environment(directory, port, run, "clarus_ci")
    manage = [sys.executable, "backend/manage.py"]
    for command in (
        ("makemigrations", "--check", "--dry-run"),
        ("migrate", "--noinput", "--verbosity=0"),
        ("migrate", "--check"),
    ):
        code = execute([*manage, *command], env)
        print(command[0], *command[1:], f"exit={code}", flush=True)
        if code:
            return code
    return 0


def run_p5(stack, args, run, directory):
    require_environment("moto")
    owner, admin = ("clarus_owner", f"owner-{run}"), f"admin-{run}"
    scripts = ROOT / "deploy/postgres"
    pg, pg_port = service(
        stack, run, "pg", POSTGRES, 5432,
        ("--tmpfs", "/var/lib/postgresql", "--env", "POSTGRES_USER=clarus_admin",
         "--env", f"POSTGRES_PASSWORD={admin}", "--env", "POSTGRES_DB=clarus_local",
         "--env", f"CLARUS_OWNER_PASSWORD={owner[1]}",
         # Synthetic markers that deploy/bk024-p5/verify.py requires.
         "--env", "CLARUS_APP_PASSWORD=p5-local-synthetic-app",
         "--volume", f"{scripts}:/opt/clarus-postgres:ro",
         "--volume", f"{scripts / 'initdb'}:/docker-entrypoint-initdb.d:ro"),
    )  # fmt: skip
    _, valkey_port = service(
        stack, run, "valkey", VALKEY, 6379, ("--tmpfs", "/data"),
        ("valkey-server", "--save", "", "--requirepass", "p5-local-synthetic-broker"),
    )  # fmt: skip
    wait_ready(pg, "clarus_admin", "clarus_local")
    env = test_environment(
        directory, pg_port, owner[1], "clarus_local",
        DB_USER=owner[0], CLARUS_PROCESS_ROLE="migrate",
        DJANGO_SETTINGS_MODULE="config.settings.production",
    )  # fmt: skip
    code = execute(
        [sys.executable, "backend/manage.py", "migrate", "--noinput", "-v0"], env
    )
    if code:
        return code
    docker(
        "exec", "--env", f"PGPASSWORD={owner[1]}", pg, "psql", "-X", "--quiet",
        "-h", "127.0.0.1", "-U", owner[0], "-d", "clarus_local",
        "--file=/opt/clarus-postgres/grants.sql",
    )  # fmt: skip
    return execute(
        [sys.executable, "deploy/bk024-p5/verify.py", "--pg-port", str(pg_port),
         "--valkey-port", str(valkey_port),
         "--moto-server", str(Path(sys.executable).with_name("moto_server"))],
        test_environment(directory, pg_port, run, "clarus_local"),
    )  # fmt: skip


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--pull", action="store_true", help="fetch the pinned images first (CI)"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, choices in (
        ("lot", ("postgres", *lots.SUITES["global"])),
        ("collect", None),
        ("profile", ("R2", "R3", "R4")),
        ("migrations", None),
        ("p5", None),
    ):
        command = commands.add_parser(name)
        if choices:
            command.add_argument("name", choices=choices)
        if name not in {"migrations", "p5"}:
            command.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    # Remove the containers also when CI cancels the job.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    with Resources() as stack:
        stack.pull = args.pull
        directory = stack.enter_context(
            tempfile.TemporaryDirectory(prefix="clarus-ci-")
        )
        runner = globals()["run_" + args.command]
        return runner(stack, args, uuid.uuid4().hex, directory)


if __name__ == "__main__":
    raise SystemExit(main())
