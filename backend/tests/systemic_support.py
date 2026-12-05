"""P1-only disposable-resource verification. No Django imports or side effects."""

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path


class EnvironmentRejected(RuntimeError):
    pass


def require(condition, resource):
    if not condition:
        raise EnvironmentRejected(f"ENV rejected: {resource}")


def docker(*args):
    result = subprocess.run(
        ["docker", *args], capture_output=True, text=True, timeout=25, check=False
    )
    require(result.returncode == 0, f"Docker {' '.join(args[:1])}: {result.stderr}")
    return result.stdout.strip()


def manifest():
    path = os.environ.get("BK023_MANIFEST")
    require(path, "BK023_MANIFEST missing (no .env fallback)")
    return json.loads(Path(path).read_text(encoding="utf-8"))


def validate_config(m, env):
    run = m.get("run", "")
    require(re.fullmatch(r"[a-f0-9]{32}", run), "run ownership")
    root = Path(m["root"]).resolve()
    require(root.parent == Path(tempfile.gettempdir()).resolve(), "temporary root")
    require(root.name == f"clarus-bk023-{run}", "root ownership")
    require((root / "owner").read_text() == run, "media ownership proof")
    media = Path(env.get("MEDIA_ROOT", "")).resolve()
    require(media == root / "media", "MEDIA_ROOT outside owned directory")
    require(media.is_dir() and not media.is_symlink(), "media directory")
    expected = {
        "DB_HOST": "127.0.0.1",
        "DB_PORT": str(m["pg_port"]),
        "DB_USER": "bk023",
        "DB_PASSWORD": run,
        "BK023_BROKER": f"redis://127.0.0.1:{m['redis_port']}/0",
        "BK023_CACHE": f"redis://127.0.0.1:{m['redis_port']}/1",
        "OPENAI_API_KEY": "bk023-synthetic-only",
    }
    for key, value in expected.items():
        require(env.get(key) == value, f"explicit {key}")
    if m.get("profile") == "r5-f07":
        from .systemic_r5 import BASE, TEST, validate_scope

        validate_scope(m, env)
        require(env.get("DB_NAME") in {BASE, TEST}, "R5 exact database identity")
    else:
        require(env.get("DB_NAME") in {"bk023", "test_bk023"}, "database identity")
    require(1024 < int(m["pg_port"]) < 65536, "PostgreSQL port")
    require(1024 < int(m["redis_port"]) < 65536, "Redis port")
    require(m["pg_port"] != m["redis_port"], "separate endpoints")
    return root


def validate_container(m, kind, info):
    image, internal, target = {
        "pg": ("pgvector/pgvector:pg18", "5432/tcp", "/var/lib/postgresql"),
        "redis": ("redis:7.4.11", "6379/tcp", "/data"),
    }[kind]
    require(info["Id"] == m[f"{kind}_id"], f"{kind} immutable container ID")
    require(info["Name"] == f"/bk023-{kind}-{m['run']}", f"{kind} name")
    require(info["Config"]["Image"] == image, f"{kind} image")
    labels = info["Config"].get("Labels") or {}
    require(labels.get("clarus.bk023.owner") == m["run"], f"{kind} owner label")
    require(labels.get("clarus.bk023.disposable") == "true", f"{kind} disposable label")
    require(info["State"]["Running"], f"{kind} running")
    require(not info["HostConfig"].get("Privileged"), f"{kind} privileged")
    require(info["HostConfig"]["NetworkMode"] == "bridge", f"{kind} network")
    mounts = info.get("Mounts", [])
    require(all(x["Type"] == "tmpfs" for x in mounts), f"{kind} ephemeral storage")
    require(
        target in (info["HostConfig"].get("Tmpfs") or {})
        or any(x["Destination"] == target for x in mounts),
        f"{kind} data tmpfs",
    )
    ports = info["NetworkSettings"]["Ports"]
    require(
        ports.get(internal)
        == [{"HostIp": "127.0.0.1", "HostPort": str(m[f"{kind}_port"])}],
        f"{kind} bound loopback port",
    )
    require(
        all(k == internal or v is None for k, v in ports.items()), f"{kind} extra port"
    )


def resources(m=None):
    """Must precede even the first connection to either service."""
    m = m or manifest()
    if m.get("profile") == "linux-prefork":
        from .systemic_linux_support import resources_local

        return resources_local(m)
    if m.get("profile") in {"ci-pg", "ci-redis"}:
        from .systemic_ci import validate_resources

        return validate_resources(m)
    validate_config(m, os.environ)
    for kind in (
        ("pg",) if m.get("profile") in {"pg-only", "r5-f07"} else ("pg", "redis")
    ):
        info = json.loads(docker("inspect", m[f"{kind}_id"]))[0]
        validate_container(m, kind, info)
        if m.get("profile") == "r5-f07":
            from .systemic_round import verify_f07_inspection

            verify_f07_inspection(m, info, os.environ)
    return m


def preflight():
    m = resources()
    # Historical regression suites install their own SDK-boundary factories.
    # Accept only unittest mock factories in explicit eager regression mode;
    # resource identity and the process network guard remain mandatory.
    from unittest.mock import Mock

    import openai

    from .systemic_provider import FakeOpenAI, network_installed

    sdk_fake = openai.OpenAI is FakeOpenAI or (
        os.environ.get("BK023_EAGER") == "1" and isinstance(openai.OpenAI, Mock)
    )
    require(
        sdk_fake and network_installed(),
        "provider/network guard not installed",
    )
    import psycopg
    import redis

    with psycopg.connect(
        host=m["pg_host"] if m.get("profile") == "linux-prefork" else "127.0.0.1",
        port=m["pg_port"],
        dbname="bk023",
        user="bk023",
        password=m["run"],
        connect_timeout=5,
    ) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT system_identifier::text FROM pg_control_system()")
            require(
                cursor.fetchone()[0] == m["pg_system_id"], "PostgreSQL server identity"
            )
            cursor.execute(
                "SELECT name FROM pg_available_extensions WHERE name='vector'"
            )
            require(cursor.fetchone() == ("vector",), "pgvector availability")
            cursor.execute("SELECT current_user, current_database()")
            require(
                cursor.fetchone() == ("bk023", "bk023"),
                "PostgreSQL credentials/database",
            )
    if m.get("profile") == "r5-f07":
        from .systemic_r5 import validate_database

        validate_database(m)
    if m.get("profile") in {"pg-only", "ci-pg", "r5-f07"}:
        return m
    client = redis.Redis(
        host=m["redis_host"] if m.get("profile") == "linux-prefork" else "127.0.0.1",
        port=m["redis_port"],
        db=2,
        socket_timeout=5,
    )
    try:
        require(
            client.info("server")["run_id"] == m["redis_run_id"],
            "Redis server identity",
        )
        require(
            client.get("bk023:owner") == m["run"].encode(), "Redis ownership sentinel"
        )
    finally:
        client.close()
    return m


def guarded(operation, *args, **kwargs):
    preflight()
    return operation(*args, **kwargs)


def configure(path):
    m = json.loads(Path(path).read_text(encoding="utf-8"))
    if m.get("profile") == "linux-prefork":
        from .systemic_linux_support import configure_linux

        return configure_linux(path)
    database = "bk023"
    if m.get("profile") == "r5-f07":
        from .systemic_r5 import validate_scope

        database = validate_scope(m, os.environ)
    os.environ.update(
        BK023_MANIFEST=str(Path(path).resolve()),
        DB_HOST="127.0.0.1",
        DB_PORT=str(m["pg_port"]),
        DB_NAME=database,
        DB_USER="bk023",
        DB_PASSWORD=m["run"],
        MEDIA_ROOT=str(Path(m["root"]) / "media"),
        OPENAI_API_KEY="bk023-synthetic-only",
        BK023_BROKER=f"redis://127.0.0.1:{m['redis_port']}/0",
        BK023_CACHE=f"redis://127.0.0.1:{m['redis_port']}/1",
        DJANGO_SETTINGS_MODULE="tests.systemic_settings",
    )
    return m


def cleanup_media():
    import shutil

    m = preflight()
    media = Path(m["root"]).resolve() / "media"
    for path in media.rglob("*"):
        require(
            not path.is_symlink() and path.resolve().is_relative_to(media),
            "media cleanup escape",
        )
    for path in media.iterdir():
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    require(not list(media.iterdir()), "media cleanup residue")


def child_environment():
    names = (
        "SYSTEMROOT",
        "WINDIR",
        "PATH",
        "TEMP",
        "TMP",
        "APPDATA",
        "LOCALAPPDATA",
        "USERPROFILE",
        "COMSPEC",
        "OS",
        "PROCESSOR_ARCHITECTURE",
        "DB_HOST",
        "DB_PORT",
        "DB_USER",
        "DB_PASSWORD",
        "DB_NAME",
        "MEDIA_ROOT",
        "OPENAI_API_KEY",
        "BK023_MANIFEST",
        "BK023_BROKER",
        "BK023_CACHE",
        "DJANGO_SETTINGS_MODULE",
        "GITHUB_ACTIONS",
        "GITHUB_RUN_ID",
        "GITHUB_RUN_ATTEMPT",
        "GITHUB_JOB",
        "BK023_PROFILE",
    )
    if os.environ.get("BK023_PROFILE") == "R5":
        from .systemic_round import controlled_environment

        return {
            **{key: os.environ[key] for key in names if key in os.environ},
            **controlled_environment(os.environ),
        }
    return {key: os.environ[key] for key in names if key in os.environ}


def publish_ready(path, payload):
    """Publish complete readiness JSON on the destination filesystem atomically."""
    path = Path(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=path.name + ".",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump(payload, stream)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def record_owned_worker(process, module):
    """Cross-process cleanup corroboration; never authorizes killing a PID."""
    root = Path(manifest()["root"])
    with (root / "owned-worker-pids.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"pid": process.pid, "module": module}) + "\n")


def main():
    import argparse

    from .systemic_provider import install

    parser = argparse.ArgumentParser(
        description="P1 resource identity bootstrap (containers are created manually)"
    )
    parser.add_argument("--identify", required=True, metavar="MANIFEST")
    args = parser.parse_args()
    m = configure(args.identify)
    resources(m)  # Docker ownership/ephemeral proof before ANY service operation.
    install(m)
    m["pg_system_id"] = docker(
        "exec",
        m["pg_id"],
        "psql",
        "-U",
        "bk023",
        "-d",
        "bk023",
        "-Atc",
        "SELECT system_identifier FROM pg_control_system()",
    )
    raw = docker("exec", m["redis_id"], "redis-cli", "INFO", "server")
    m["redis_run_id"] = next(
        row.split(":", 1)[1] for row in raw.splitlines() if row.startswith("run_id:")
    )
    resources(m)
    require(
        docker(
            "exec",
            m["redis_id"],
            "redis-cli",
            "-n",
            "2",
            "SET",
            "bk023:owner",
            m["run"],
            "NX",
        )
        == "OK",
        "fresh Redis ownership marker",
    )
    Path(args.identify).write_text(json.dumps(m, indent=2), encoding="utf-8")
    preflight()
    print("P1 identities established; full preflight passed")


if __name__ == "__main__":
    main()
