"""Internal prospective retention preparation; no capture or release authority."""

from datetime import date

from django.core.management.base import BaseCommand, CommandError

from apps.conversations.knowledge_gap_retention import prepare_cohort_retention


class Command(BaseCommand):
    help = (
        "Prepare empty thematic retention scopes before a UTC consuming cohort starts"
    )

    def add_arguments(self, parser):
        parser.add_argument("--institution", type=int, required=True)
        parser.add_argument("--cohort", required=True, help="YYYY-MM")

    def handle(self, *args, **options):
        try:
            month = date.fromisoformat(options["cohort"] + "-01")
            prepare_cohort_retention(
                institution_id=options["institution"], cohort_month=month
            )
        except (ValueError, TypeError) as exc:
            raise CommandError(str(exc)) from None
        self.stdout.write(
            "Prospective retention scopes prepared; no domain or release authorized."
        )
