"""Isolated F06 verification launcher; never reads .env secrets."""

import json
import os
import re
import runpy
import subprocess
import sys

meta = json.loads(
    subprocess.check_output(
        [
            "docker.exe" if os.name == "nt" else "docker",
            "inspect",
            "clarus-bk012-postgres",
        ],
        text=True,
    )
)[0]
if not meta["State"]["Running"] or "pgvector" not in meta["Config"]["Image"]:
    raise SystemExit("Dedicated pgvector test container is not running")
container_env = dict(
    item.split("=", 1) for item in meta["Config"]["Env"] if "=" in item
)
test_database = "clarus_f06"
if sys.argv[1:2] == ["--database"]:
    test_database = sys.argv[2]
    if not re.fullmatch(r"clarus_f06(?:_[a-z0-9]+)*", test_database):
        raise SystemExit("Only isolated clarus_f06 databases are permitted")
    del sys.argv[1:3]
ports = meta["NetworkSettings"]["Ports"].get("5432/tcp", [])
if not any(
    port["HostIp"] == "127.0.0.1" and port["HostPort"] == "55432" for port in ports
):
    raise SystemExit("Dedicated loopback test PostgreSQL port is not available")
os.environ.update(
    {
        "DJANGO_SETTINGS_MODULE": "config.settings.test",
        "DB_NAME": test_database,
        "DB_USER": container_env.get("POSTGRES_USER", "postgres"),
        "DB_PASSWORD": container_env.get("POSTGRES_PASSWORD", ""),
        "DB_HOST": "127.0.0.1",
        "DB_PORT": "55432",
        "OPENAI_API_KEY": "",
    }
)
sys.path.insert(0, os.path.abspath("backend"))
if sys.argv[1:] == ["--setup"]:
    import psycopg
    from psycopg import sql

    with psycopg.connect(
        host="127.0.0.1",
        port=55432,
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        dbname="postgres",
        autocommit=True,
    ) as conn:
        name = os.environ["DB_NAME"]
        if not conn.execute(
            "SELECT 1 FROM pg_database WHERE datname=%s", (name,)
        ).fetchone():
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        print(conn.execute("SELECT version()").fetchone()[0])
    with psycopg.connect(
        host="127.0.0.1",
        port=55432,
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        dbname=name,
        autocommit=True,
    ) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        print(
            "Isolated verification database ready; pgvector="
            + conn.execute(
                "SELECT extversion FROM pg_extension WHERE extname='vector'"
            ).fetchone()[0]
        )
else:
    args = sys.argv[1:]
    if args[0] == "-m":
        sys.argv = [args[1], *args[2:]]
        runpy.run_module(args[1], run_name="__main__", alter_sys=True)
    else:
        sys.argv = args
        runpy.run_path(args[0], run_name="__main__")
