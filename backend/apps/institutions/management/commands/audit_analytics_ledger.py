"""Read-only audit; exported candidates need independent external acceptance."""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from apps.institutions.ledger_integrity import audit_ledger, build_manifest
from apps.institutions.operational_events import Operation, error_code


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

    def handle(self, *args, **options):
        operation = Operation(self.stdout, "ledger_audit")
        try:
            if connection.in_atomic_block:
                raise ValueError("Audit requires its own read-only transaction")
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
                    )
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
            else "external_checkpoint_compared",
        )
        if result["findings"]:
            raise CommandError(
                "Ledger audit found integrity gaps; publication remains fenced."
            )
