"""Pipe-controlled RV1 probes, only against disposable PostgreSQL databases."""

import json
import os
import sys
from contextlib import contextmanager
from datetime import UTC, date, datetime
from io import StringIO
from pathlib import Path


def barrier(name):
    print(name, flush=True)
    assert sys.stdin.readline().strip() == "resume"


def main():
    assert os.environ["DJANGO_SETTINGS_MODULE"] == "config.settings.test"
    assert os.environ["DB_NAME"].startswith("test_clarus_f07")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import django

    django.setup()
    import openai
    from apps.institutions import cohort_reporting as reporting
    from apps.institutions import privacy
    from apps.institutions import publication_journal as journal
    from apps.institutions.management.commands import audit_analytics_ledger as command
    from django.conf import settings
    from django.core.management import call_command
    from django.core.management.base import CommandError
    from django.db import DatabaseError, connection, transaction
    from django.utils import timezone

    from tests.cohort_privacy_fixtures import candidate

    def forbidden(*args, **kwargs):
        raise AssertionError("Real OpenAI clients forbidden")

    openai.OpenAI.__init__ = openai.AsyncOpenAI.__init__ = forbidden
    config = json.loads(Path(sys.argv[1]).read_text())
    for suffix, value in config["evidence"].items():
        setattr(settings, "CLARUS_ANALYTICS_INTEGRITY_" + suffix, value)
    settings.CLARUS_ANALYTICS_COHORT_ENABLED = True
    settings.CLARUS_ANALYTICS_ISOLATED_TEST_MODE = True
    settings.CLARUS_ANALYTICS_ACTIVITY_ENABLED = True
    settings.CLARUS_ANALYTICS_COHORT_PROFILE = candidate()
    now = datetime(2027, 2, 9, tzinfo=UTC)
    timezone.now = lambda: now

    def sample(q):
        with open(config["draw_log"], "ab", buffering=0) as stream:
            stream.write(b"sampler\n")
        return 0

    privacy.discrete_laplace = sample
    point = config.get("pause")
    if point in {"before_intent", "before_result"}:
        name = "consume_intent" if point == "before_intent" else "record_result"
        original = getattr(journal, name)

        def paused(**kwargs):
            barrier(point)
            return original(**kwargs)

        setattr(journal, name, paused)
    elif point == "partial_intent":
        original_append = journal._append

        def append(stream, value):
            original_append(stream, value)
            if value.get("type") == "intent":
                # Journal fsynced, receipt not yet appended; both files locked.
                barrier(point)

        journal._append = append

    original_lock = journal._locked_file
    if point == "audit_file":
        held = False

        @contextmanager
        def locked(path):
            nonlocal held
            with original_lock(path) as stream:
                if not held and path == config["evidence"]["JOURNAL"]:
                    held = True
                    barrier("audit_file")
                yield stream

        journal._locked_file = locked

    mutation = config.get("mutation")
    if mutation:

        @contextmanager
        def unsafe_transaction(*args, **kwargs):
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
                    )
                    if mutation == "stale":
                        cursor.execute("SELECT pg_advisory_xact_lock(1900701)")
                yield

        # Reproduce the old command / snapshot mutation without editing sources.
        command._audit_transaction = unsafe_transaction

    read_only = []
    write_rejected = []
    original_audit = command.audit_ledger

    def observed_audit(**kwargs):
        with connection.cursor() as cursor:
            cursor.execute("SHOW transaction_read_only")
            read_only.append(cursor.fetchone()[0])
        try:
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute("UPDATE institutions_institution SET name=name")
        except DatabaseError as error:
            write_rejected.append(error.__cause__.sqlstate)
        else:
            raise AssertionError("PostgreSQL did not enforce read-only audit")
        if point == "audit_read":
            barrier("audit_read")
        if point == "audit_query":
            barrier("audit_query")
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_sleep(30)")
        if config.get("audit_exception"):
            raise RuntimeError("controlled audit failure")
        return original_audit(**kwargs)

    command.audit_ledger = observed_audit
    print("ready", flush=True)
    assert sys.stdin.readline().strip() == "go"
    output = StringIO()
    error = None
    try:
        if config["operation"] == "audit":
            options = {"stdout": output}
            if "lock_timeout_ms" in config:
                options["lock_timeout_ms"] = config["lock_timeout_ms"]
            call_command("audit_analytics_ledger", **options)
        elif config["operation"] == "file":
            with original_lock(config["evidence"]["JOURNAL"]):
                barrier("file_locked")
        elif config["operation"] == "batch":
            call_command(
                "analytics_cohorts", month="2026-10", family="H", stdout=output
            )
        else:
            with transaction.atomic(durable=True):
                reporting.publish_family(
                    institution_id=config["institution"],
                    month=date(2026, 10, 1),
                    family="H",
                    now=now,
                )
                if config.get("rollback"):
                    raise RuntimeError("controlled rollback after result")
    except Exception as exception:
        error = type(exception).__name__
        if isinstance(exception, CommandError):
            error = "CommandError"
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM pg_locks WHERE pid=pg_backend_pid() AND locktype='advisory'"
        )
        remaining_locks = cursor.fetchone()[0]
        cursor.execute("SHOW lock_timeout")
        lock_timeout = cursor.fetchone()[0]
    print(
        json.dumps(
            {
                "error": error,
                "events": [
                    json.loads(line)
                    for line in output.getvalue().splitlines()
                    if line.startswith("{")
                ],
                "remaining_locks": remaining_locks,
                "atomic": connection.in_atomic_block,
                "read_only": read_only,
                "write_rejected": write_rejected,
                "lock_timeout": lock_timeout,
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
