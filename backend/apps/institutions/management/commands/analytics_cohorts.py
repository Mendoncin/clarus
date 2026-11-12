"""Internal fixed-month writer. No force/profile/approval switches."""

from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.institutions.cohort_reporting import publish_family
from apps.institutions.models import Institution
from apps.institutions.operational_events import Operation, error_code


class Command(BaseCommand):
    help = "Publish an eligible cohort family under closed backend policy."

    def add_arguments(self, parser):
        parser.add_argument("--month", required=True)
        parser.add_argument("--family", choices=["H", "F", "T"], required=True)

    def handle(self, *args, **options):
        try:
            month = date.fromisoformat(options["month"] + "-01")
            if month.strftime("%Y-%m") != options["month"]:
                raise ValueError
        except ValueError:
            raise CommandError("Canonical YYYY-MM required") from None
        operation = Operation(
            self.stdout, "cohort_publication", period=options["month"]
        )
        available, failures = 0, 0
        reasons = {}
        for institution_id in (
            Institution.objects.filter(is_active=True)
            .values_list("pk", flat=True)
            .iterator()
        ):
            try:
                with transaction.atomic(durable=True):
                    snapshot = publish_family(
                        institution_id=institution_id,
                        month=month,
                        family=options["family"],
                        now=timezone.now(),
                    )
            except Exception as error:
                # The durable transaction has rolled back; report only a generic
                # failure and continue independent institutions, never payloads.
                failures += 1
                code = error_code(error)
                reasons[code] = reasons.get(code, 0) + 1
                self.stderr.write(
                    "Cohort institution attempt failed; audit accounting evidence."
                )
                continue
            available += int(snapshot is not None)
        operation.emit(
            "partial"
            if failures and available
            else "failed"
            if failures
            else "completed",
            failures=failures,
            available_snapshots=available,
            reasons=reasons,
        )
        self.stdout.write(
            f"Cohort publication: available_snapshots={available}; failures={failures}"
        )
        if failures:
            raise CommandError(
                "Cohort publication incomplete; institution failures recorded."
            )
