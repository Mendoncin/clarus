"""Internal CLI only. No API, tenant action, automatic enable or supplied dates."""

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, transaction
from django.utils import timezone

from apps.conversations.knowledge_gap_coverage import (
    coverage_lock,
    current_interval,
    record_transition,
)


class Command(BaseCommand):
    help = "Record global capture configuration after a drained deployment; does not enable publication."

    def add_arguments(self, parser):
        parser.add_argument("--check", action="store_true")
        parser.add_argument("--attest-workers-quiesced", action="store_true")
        parser.add_argument("--certify-previous", action="store_true")

    def handle(self, *args, **options):
        if options["check"]:
            if options["attest_workers_quiesced"] or options["certify_previous"]:
                raise CommandError("Use --check alone.")
            with transaction.atomic():
                coverage_lock()
                matched = current_interval(now=timezone.now()) is not None
            from apps.conversations.knowledge_gap_retention import (
                validate_cohort_retention,
            )

            try:
                validate_cohort_retention(for_publication=True)
                feasible = True
            except ValueError:
                feasible = False
            self.stdout.write(
                f"cohort_retention_feasible={str(feasible).lower()}; "
                f"configuration_matches={str(matched).lower()}; certification=external_operator_attestation; publication=not_authorized"
            )
            return
        try:
            record_transition(
                workers_quiesced=options["attest_workers_quiesced"],
                certify_previous=options["certify_previous"],
            )
        except ValueError as error:
            raise CommandError(str(error)) from None
        except DatabaseError:
            raise CommandError("Capture configuration transition failed.") from None
        self.stdout.write(
            "Capture configuration recorded; current interval is provisional; publication not authorized."
        )
