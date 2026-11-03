"""No release/force/test switches: commands obey the exact API policy gate."""

from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.institutions.models import Institution
from apps.institutions.monthly import available_months, cleanup_marks, publish_month


class Command(BaseCommand):
    help = "Publish eligible Analytics months under backend policy, then clean derived marks."

    def add_arguments(self, parser):
        parser.add_argument(
            "--month", help="YYYY-MM; omit for all eligible calendar months"
        )
        parser.add_argument("--cleanup-only", action="store_true")

    def handle(self, *args, **options):
        now = timezone.now()
        if not options["cleanup_only"]:
            months = available_months(now=now)
            if options["month"]:
                if options["month"] not in months:
                    raise CommandError("Month is invalid or not eligible.")
                months = [options["month"]]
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
        cleanup_marks(now=now)
        self.stdout.write(
            "Analytics policy evaluated; eligible derived records cleaned."
        )
