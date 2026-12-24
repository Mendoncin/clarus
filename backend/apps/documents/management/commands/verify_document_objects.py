"""Read-only bounded verification of known PostgreSQL S3 bindings."""

import json
from time import monotonic

from config.readiness import migrations
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from apps.documents.models import DocumentFile
from apps.documents.s3_storage import PREFIX, StorageIntegrityError, StorageUnavailable
from apps.documents.source_storage import probe_source


class Command(BaseCommand):
    help = "Verify metadata for known S3 bindings, without listing objects or reading full bytes."

    def add_arguments(self, parser):
        parser.add_argument("--after", type=int, default=0)
        parser.add_argument("--limit", type=int, default=100)
        parser.add_argument("--max-seconds", type=int, default=45)

    def handle(self, *args, after, limit, max_seconds, **options):
        if after < 0 or not 1 <= limit <= 1000 or not 1 <= max_seconds <= 120:
            raise CommandError("Invalid cursor, limit or time budget.")
        if not migrations():
            raise CommandError("pending_migrations")
        bindings = list(
            DocumentFile.objects.filter(pk__gt=after)
            .filter(Q(storage_token__isnull=False) | Q(file__startswith=PREFIX))
            .select_related("document")
            .order_by("pk")[: limit + 1]
        )
        totals = dict(verified=0, missing=0, divergent=0, unavailable=0)
        deadline = monotonic() + max_seconds
        cursor = after
        processed = 0
        for source in bindings[:limit]:
            if monotonic() >= deadline:
                break
            try:
                probe_source(source, source.document.institution_id)
            except FileNotFoundError:
                totals["missing"] += 1
            except StorageIntegrityError:
                totals["divergent"] += 1
            except StorageUnavailable:
                totals["unavailable"] += 1
            else:
                totals["verified"] += 1
            cursor = source.pk
            processed += 1
        self.stdout.write(
            json.dumps(
                {
                    **totals,
                    "next_after": cursor,
                    "complete": processed == len(bindings),
                },
                sort_keys=True,
            )
        )
        if any(totals[key] for key in ("missing", "divergent", "unavailable")):
            raise CommandError("object_verification_failed")
