"""Aggregate diagnostics for trusted command operators."""

import json

from config.readiness import migrations
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count, Q

from apps.documents.models import Document, StorageCleanup


class Command(BaseCommand):
    help = "Read recovery counts for one institution without probing storage."

    def add_arguments(self, parser):
        parser.add_argument("--institution-id", type=int, required=True)

    def handle(self, *args, institution_id, **options):
        if institution_id <= 0:
            raise CommandError("Use a positive institution ID.")
        if not migrations():
            raise CommandError("pending_migrations")
        counts = Document.objects.filter(institution_id=institution_id).aggregate(
            pending=Count(
                "pk",
                filter=~Q(recovery_kind="")
                & Q(recovery_exhausted_at=None)
                & (Q(source_block="") | Q(recovery_dispatched=True)),
            ),
            blocked_holding_slot=Count(
                "pk",
                filter=~Q(recovery_kind="")
                & ~Q(source_block="")
                & Q(recovery_exhausted_at=None, recovery_dispatched=True),
            ),
            waiting_for_slot=Count("pk", filter=Q(source_block="capacity")),
            unavailable=Count("pk", filter=Q(source_block="storage_unavailable")),
            internal_errors=Count("pk", filter=Q(source_block="internal_error")),
            confirming_absence=Count("pk", filter=Q(source_absent_since__isnull=False)),
            missing=Count("pk", filter=Q(processing_error="file_missing")),
            integrity=Count("pk", filter=Q(processing_error="corrupted_file")),
            exhausted=Count("pk", filter=Q(recovery_exhausted_at__isnull=False)),
            publication_failures=Count("pk", filter=Q(recovery_publish_failures__gt=0)),
        )
        counts["quarantined"] = StorageCleanup.objects.filter(
            institution_id=institution_id, quarantined_at__isnull=False
        ).count()
        self.stdout.write(json.dumps(counts, sort_keys=True))
