"""Restricted operator process, not an HTTP action or release authorization."""

from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.institutions.ledger_integrity import recover_snapshot
from apps.institutions.operational_events import Operation, error_code


class Command(BaseCommand):
    help = "Restore a missing snapshot from accounted protected cells and trusted original external evidence."

    def add_arguments(self, parser):
        parser.add_argument("--institution", type=int, required=True)
        parser.add_argument("--month", required=True)
        parser.add_argument("--family", choices=list("HFT"), required=True)

    def handle(self, *args, **options):
        try:
            month = date.fromisoformat(options["month"] + "-01")
            if month.strftime("%Y-%m") != options["month"]:
                raise ValueError
        except ValueError:
            raise CommandError("Canonical YYYY-MM required.") from None
        operation = Operation(self.stdout, "snapshot_recovery", period=options["month"])
        try:
            with transaction.atomic(durable=True):
                recover_snapshot(
                    institution_id=options["institution"],
                    month=month,
                    family=options["family"],
                )
        except Exception as error:
            operation.emit("failed", code=error_code(error), failures=1)
            raise CommandError(
                "Snapshot recovery blocked; no draw or ledger change authorized."
            ) from None
        operation.emit("completed", failures=0)
