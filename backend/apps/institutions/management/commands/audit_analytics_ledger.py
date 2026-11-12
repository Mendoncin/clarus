"""Read-only audit; exported candidates need independent external acceptance."""

import json
from contextlib import contextmanager
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from apps.institutions.ledger_integrity import audit_ledger, build_manifest
from apps.institutions.operational_events import Operation, error_code


@contextmanager
def _audit_transaction(lock_timeout_ms):
    """Serialize before establishing the read snapshot, on one pinned session.

    A SELECT pg_advisory_xact_lock inside REPEATABLE READ fixes a snapshot
    BEFORE waiting. Instead discard the acquisition transaction's snapshot,
    retaining the session lock across the subsequent read-only transaction.
    Never take Institution/coverage locks here (writers take those first).
    Requires a direct connection or session pooling, not transaction pooling.
    """
    if connection.in_atomic_block or not connection.get_autocommit():
        raise ValueError("Audit requires its own read-only transaction")
    if not 1 <= lock_timeout_ms <= 60000:
        raise ValueError("Audit lock timeout must be between 1 and 60000 ms")
    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
                cursor.execute(
                    "SELECT set_config('lock_timeout', %s, true)",
                    [f"{lock_timeout_ms}ms"],
                )
                cursor.execute("SELECT pg_advisory_lock(%s)", [1900701])
    except BaseException:
        # Cancellation/commit failure can leave acquisition uncertain. Session
        # locks survive rollback: discard this connection rather than pool it.
        connection.close()
        raise
    session = connection.connection
    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
                )
                # All SQL lock waits are bounded; file locks remain nonblocking.
                # This SELECT may fix the snapshot, now AFTER serialization.
                cursor.execute(
                    "SELECT set_config('lock_timeout', %s, true), "
                    "set_config('statement_timeout', '60s', true)",
                    [f"{lock_timeout_ms}ms"],
                )
            yield
    finally:
        try:
            if connection.connection is not session:
                raise RuntimeError("Audit session changed while holding lock")
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [1900701])
                if not cursor.fetchone()[0]:
                    raise RuntimeError("Audit session lock unavailable")
        except BaseException:
            connection.close()
            raise


class Command(BaseCommand):
    help = "Audit ledger and external checkpoint without DB writes; never reconciles or publishes."

    def add_arguments(self, parser):
        parser.add_argument(
            "--local-only",
            action="store_true",
            help="Inspect local consistency only; does not attest freshness.",
        )
        parser.add_argument(
            "--export-candidate",
            help="New restricted file for external checkpoint review; never overwrites an anchor.",
        )
        parser.add_argument(
            "--lock-timeout-ms",
            type=int,
            default=5000,
            help="Maximum wait per PostgreSQL lock acquisition (1..60000 ms; default 5000).",
        )

    def handle(self, *args, **options):
        operation = Operation(self.stdout, "ledger_audit")
        try:
            with _audit_transaction(options["lock_timeout_ms"]):
                result = audit_ledger(check_external=not options["local_only"])
                candidate = build_manifest() if options["export_candidate"] else None
            if candidate is not None:
                # Exclusive create avoids destroying independently trusted evidence.
                with Path(options["export_candidate"]).open(
                    "x", encoding="utf8"
                ) as output:
                    output.write(json.dumps(candidate, sort_keys=True, indent=2) + "\n")
        except Exception as error:
            operation.emit("failed", code=error_code(error), failures=1)
            raise CommandError(
                "Ledger audit failed; no database repair performed."
            ) from None
        operation.emit(
            "failed" if result["findings"] else "completed",
            **result,
            failures=sum(result["findings"].values()),
            reconciliation="not_attested"
            if options["local_only"]
            else result["external_continuity"],
        )
        if result["findings"]:
            raise CommandError(
                "Ledger audit found integrity gaps; publication remains fenced."
            )
