import json

from config.readiness import migrations
from django.core.management.base import BaseCommand, CommandError

from apps.documents.s3_storage import StorageUnavailable
from apps.documents.source_storage import cleanup_sources, selected_s3


class Command(BaseCommand):
    help = "Retry bounded cleanup of unbound or deleted private document objects."

    def add_arguments(self, parser):
        parser.add_argument("--periodic", action="store_true")
        parser.add_argument("--limit", type=int, default=25)
        parser.add_argument("--max-seconds", type=int, default=45)

    def handle(self, *args, **options):
        limit, seconds = options["limit"], options["max_seconds"]
        if not 1 <= limit <= 200 or not 1 <= seconds <= 120:
            raise CommandError(
                "Use a limit of 1–200 objects and a budget of 1–120 seconds."
            )
        if not migrations():
            raise CommandError("pending_migrations")
        if options["periodic"] and selected_s3() is None:
            self.stdout.write(json.dumps({"applicable": False}))
            return
        try:
            totals = cleanup_sources(limit=limit, max_seconds=seconds)
        except StorageUnavailable as error:
            raise CommandError(str(error)) from None
        self.stdout.write(json.dumps(totals, sort_keys=True))
