"""D-11 job-service identity, without weakening the local D-12 preflight.

The workflow supplies immutable service IDs. Explicit per-job labels, a private
Docker network, exact membership, loopback port maps and tmpfs prove that these
are this job's disposable services. No host-wide cleanup exists here.
"""

import argparse
import json
import os
import re
import tempfile
import uuid
from pathlib import Path

from .systemic_support import docker, require, validate_config

CI_IMAGES = {
    "pg": "pgvector/pgvector:pg18@sha256:2358fcba361ed2233a5ed81b5fe4ca779ccb304120ce531a3bf51c0ed7e2bc11",
    "redis": "redis:7.4.11@sha256:44960b3100c48159a66d28c18b0588c193492e25f7551d60e51dd464fc3eca5b",
}


def validate_ci_container(m, kind, info):
    image, internal, target = {
        "pg": ("pgvector/pgvector:pg18", "5432/tcp", "/var/lib/postgresql"),
        "redis": ("redis:7.4.11", "6379/tcp", "/data"),
    }[kind]
    require(
        info["Id"] == m[kind + "_id"] and re.fullmatch(r"[a-f0-9]{64}", info["Id"]),
        "CI immutable service ID",
    )
    require(info["Config"]["Image"] == CI_IMAGES[kind], "CI service image")
    labels = info["Config"].get("Labels") or {}
    require(labels.get("clarus.bk023.ci-owner") == m["ci_owner"], "CI job ownership")
    require(labels.get("clarus.bk023.disposable") == "true", "CI disposable label")
    require(info["State"]["Running"], "CI running service")
    require(not info["HostConfig"].get("Privileged"), "CI privileged service")
    require(
        all(x["Type"] == "tmpfs" for x in info.get("Mounts", [])), "CI persistent mount"
    )
    require(target in (info["HostConfig"].get("Tmpfs") or {}), "CI tmpfs data")
    networks = info["NetworkSettings"]["Networks"]
    require(
        len(networks) == 1
        and next(iter(networks.values()))["NetworkID"] == m["network_id"],
        "CI isolated network",
    )
    ports = info["NetworkSettings"]["Ports"]
    require(
        ports.get(internal)
        == [{"HostIp": "127.0.0.1", "HostPort": str(m[kind + "_port"])}],
        "CI loopback port",
    )
    require(all(k == internal or v is None for k, v in ports.items()), "CI extra port")


def validate_resources(m):
    validate_config(m, os.environ)
    require(re.fullmatch(r"[0-9]+-[0-9]+-r[23]", m["ci_owner"]), "CI owner format")
    require(os.environ.get("GITHUB_ACTIONS") == "true", "CI context unavailable")
    require(
        m["ci_owner"]
        == "-".join(
            os.environ.get(key, "")
            for key in ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "GITHUB_JOB")
        ),
        "CI current job identity",
    )
    kinds = ("pg", "redis") if m["profile"] == "ci-redis" else ("pg",)
    for kind in kinds:
        validate_ci_container(
            m, kind, json.loads(docker("inspect", m[kind + "_id"]))[0]
        )
    network = json.loads(docker("network", "inspect", m["network_id"]))[0]
    require(
        network["Id"] == m["network_id"] and network["Driver"] == "bridge",
        "CI network identity",
    )
    require(network["Name"] not in {"bridge", "host", "none"}, "CI shared network")
    require(
        set(network.get("Containers", {})) == {m[k + "_id"] for k in kinds},
        "CI foreign network member",
    )
    return m


def identify(args):
    require(os.environ.get("GITHUB_ACTIONS") == "true", "CI context required")
    expected = (
        f"{os.environ['GITHUB_RUN_ID']}-{os.environ['GITHUB_RUN_ATTEMPT']}-{args.job}"
    )
    run = uuid.uuid4().hex
    root = Path(tempfile.gettempdir()) / ("clarus-bk023-" + run)
    root.mkdir()
    (root / "owner").write_text(run)
    (root / "media").mkdir()
    m = {
        "profile": "ci-redis" if args.redis_id else "ci-pg",
        "run": run,
        "root": str(root),
        "ci_owner": expected,
        "pg_id": args.pg_id,
    }
    if args.redis_id:
        m["redis_id"] = args.redis_id
    for kind in ("pg", "redis") if args.redis_id else ("pg",):
        info = json.loads(docker("inspect", m[kind + "_id"]))[0]
        networks = info["NetworkSettings"]["Networks"]
        require(len(networks) == 1, "CI service network count")
        network_id = next(iter(networks.values()))["NetworkID"]
        require(m.get("network_id", network_id) == network_id, "CI split network")
        m["network_id"] = network_id
        key = "5432/tcp" if kind == "pg" else "6379/tcp"
        bindings = info["NetworkSettings"]["Ports"][key]
        require(
            len(bindings) == 1 and bindings[0]["HostIp"] == "127.0.0.1",
            "CI loopback binding",
        )
        m[kind + "_port"] = int(bindings[0]["HostPort"])
    # PG-only keeps explicit inert broker/cache config, never authorizes its port.
    m.setdefault("redis_port", 19001 if m["pg_port"] != 19001 else 19002)
    path = root / "manifest.json"
    path.write_text(json.dumps(m))
    from .systemic_provider import install
    from .systemic_support import configure, preflight

    configure(path)
    validate_resources(m)  # before service access
    install(m)
    # Credential creation is confined to the proven tmpfs cluster. Job service
    # startup uses a separate synthetic password; never expose it in evidence.
    import psycopg
    from psycopg import sql

    with psycopg.connect(
        host="127.0.0.1",
        port=m["pg_port"],
        dbname="bk023",
        user="bk023",
        password="ci-bootstrap-only",
        connect_timeout=5,
        autocommit=True,
    ) as connection:
        m["pg_system_id"] = connection.execute(
            "SELECT system_identifier::text FROM pg_control_system()"
        ).fetchone()[0]
        connection.execute(
            sql.SQL("ALTER ROLE bk023 PASSWORD {} ").format(sql.Literal(run))
        )
    if args.redis_id:
        import redis

        with redis.Redis(
            host="127.0.0.1", port=m["redis_port"], db=2, socket_timeout=5
        ) as client:
            m["redis_run_id"] = client.info("server")["run_id"]
            require(client.set("bk023:owner", run, nx=True), "CI fresh sentinel")
    path.write_text(json.dumps(m))
    preflight()
    Path(args.output).write_text(str(path))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", choices=["r2", "r3"], required=True)
    parser.add_argument("--pg-id", required=True)
    parser.add_argument("--redis-id")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    require((args.job == "r3") == bool(args.redis_id), "CI profile/service mismatch")
    identify(args)


if __name__ == "__main__":
    main()
