"""Isolated F07 verification launcher; never reads .env secrets."""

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
test_database = "clarus_f07"
if sys.argv[1:2] == ["--database"]:
    test_database = sys.argv[2]
    if not re.fullmatch(r"clarus_f07(?:_[a-z0-9]+)*", test_database):
        raise SystemExit("Only isolated clarus_f07 databases are permitted")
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
elif sys.argv[1:] == ["--inspect"]:
    import django

    django.setup()
    from apps.institutions import cohort_reporting, disclosure
    from apps.institutions.models import AnalyticsCohortRelease, AnalyticsPrivacyRelease
    from django.conf import settings
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    with connection.cursor() as cursor:
        cursor.execute("SELECT version(), current_setting('TimeZone')")
        database = cursor.fetchone()
        cursor.execute("SELECT extversion FROM pg_extension WHERE extname='vector'")
        vector = cursor.fetchone()[0]
        uuid_checks = {}
        for table in ("conversations_conversation", "conversations_message"):
            cursor.execute(
                f"SELECT count(*), count(*) FILTER (WHERE public_id IS NULL), count(DISTINCT public_id) FROM {table}"
            )
            uuid_checks[table] = cursor.fetchone()
    executor = MigrationExecutor(connection)
    pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
    print(
        json.dumps(
            {
                "database": settings.DATABASES["default"]["NAME"],
                "server": database[0],
                "timezone": database[1],
                "vector": vector,
                "pending_migrations": len(pending),
                "uuid_counts": uuid_checks,
                "ledger_rows": AnalyticsCohortRelease.objects.count()
                + AnalyticsPrivacyRelease.objects.count(),
                "settings_gates": {
                    name: getattr(settings, name)
                    for name in (
                        "CLARUS_ANALYTICS_ACTIVITY_ENABLED",
                        "CLARUS_ANALYTICS_THEMES_ENABLED",
                        "CLARUS_ANALYTICS_COHORT_ENABLED",
                        "CLARUS_ANALYTICS_ISOLATED_TEST_MODE",
                        "CLARUS_KNOWLEDGE_CAPTURE_ENABLED",
                    )
                },
                "code_gates": {
                    name: getattr(disclosure, name)
                    for name in (
                        "ACTIVITY_RELEASE_APPROVED",
                        "THEMES_RELEASE_APPROVED",
                        "THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED",
                        "THEMES_PRODUCT_PRIVACY_APPROVED",
                    )
                },
                "cohort_gates": {
                    name: getattr(cohort_reporting, name)
                    for name in (
                        "COHORT_RELEASE_APPROVED",
                        "THEMATIC_COHORT_COVERAGE_APPROVED",
                    )
                },
                "production_profiles_absent": settings.CLARUS_ANALYTICS_COHORT_PROFILE
                is None
                and settings.CLARUS_ANALYTICS_PRIVACY_PROFILE is None,
                "external_anchor_configured": bool(
                    settings.CLARUS_ANALYTICS_INTEGRITY_ANCHOR
                ),
                "external_journal_configured": bool(
                    settings.CLARUS_ANALYTICS_INTEGRITY_JOURNAL
                ),
            },
            indent=2,
        )
    )
else:
    args = sys.argv[1:]
    if args[0] == "-m":
        sys.argv = [args[1], *args[2:]]
        runpy.run_module(args[1], run_name="__main__", alter_sys=True)
    else:
        sys.argv = args
        runpy.run_path(args[0], run_name="__main__")
