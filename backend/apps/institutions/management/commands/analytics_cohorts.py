"""Internal fixed-month writer. No force/profile/approval switches."""

from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, transaction
from django.utils import timezone

from apps.institutions.cohort_reporting import publish_family
from apps.institutions.models import Institution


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
        available = 0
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
            except (DatabaseError, ValueError, KeyError, TypeError):
                raise CommandError(
                    "Cohort publication unavailable; audit accounting evidence."
                ) from None
            available += int(snapshot is not None)
        self.stdout.write(f"Cohort publication: available_snapshots={available}")
