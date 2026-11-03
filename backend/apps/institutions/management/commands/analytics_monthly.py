"""No release/force/test switches: commands obey the exact API policy gate."""

from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.conversations.knowledge_gap_retention import (
    capture_authorized,
    retention_days,
)
from apps.institutions.models import Institution
from apps.institutions.monthly import available_months, cleanup_marks, publish_month


class Command(BaseCommand):
    help = "Clean expired derived marks independently, then publish eligible months under backend policy."

    def add_arguments(self, parser):
        parser.add_argument(
            "--month", help="YYYY-MM; omit for all eligible calendar months"
        )
        parser.add_argument("--cleanup-only", action="store_true")
        parser.add_argument(
            "--check-retention",
            action="store_true",
            help="Read-only server policy check; does not verify/install an external schedule.",
        )

    def handle(self, *args, **options):
        now = timezone.now()
        if options["check_retention"]:
            if options["cleanup_only"] or options["month"]:
                raise CommandError("Use --check-retention alone.")
            try:
                published, unpublished = retention_days()
            except ValueError as error:
                raise CommandError(str(error)) from None
            self.stdout.write(
                f"capture_enabled={str(capture_authorized()).lower()}; "
                f"published_retention_days={published}; unpublished_retention_days={unpublished}; "
                "schedule=external_not_verified"
            )
            return
        months = []
        if not options["cleanup_only"]:
            months = available_months(now=now)
            if options["month"]:
                if options["month"] not in months:
                    raise CommandError("Month is invalid or not eligible.")
                months = [options["month"]]
        # Cleanup never depends on successfully publishing anything, on release
        # flags, or on an active Institution. A later publication failure cannot
        # roll back a completed retention transaction.
        cleanup_marks(now=now)
        if not options["cleanup_only"]:
            for institution_id in (
                Institution.objects.filter(is_active=True)
                .values_list("pk", flat=True)
                .iterator()
            ):
                for value in months:
                    publish_month(
                        institution_id=institution_id,
                        month=date.fromisoformat(value + "-01"),
                        now=now,
                    )
        self.stdout.write(
            "Analytics policy evaluated; eligible derived records cleaned."
        )
