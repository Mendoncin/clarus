"""Aggregate diagnostics for trusted command operators."""

import json

from config.readiness import migrations
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count, Q
from django.utils import timezone

from apps.documents.models import Document, StorageCleanup


class Command(BaseCommand):
    help = (
        "Read recovery counts globally or for one institution without probing storage."
    )

    def add_arguments(self, parser):
        scope = parser.add_mutually_exclusive_group(required=True)
        scope.add_argument("--institution-id", type=int)
        scope.add_argument("--all", action="store_true", dest="all_institutions")
        parser.add_argument(
            "--check", action="store_true", help="Fail if intervention is indicated."
        )

    def handle(self, *args, institution_id, all_institutions=False, **options):
        if institution_id is None and not all_institutions:
            raise CommandError("Select --all or --institution-id.")
        if institution_id is not None and (institution_id <= 0 or all_institutions):
            raise CommandError("Use a positive institution ID.")
        if not migrations():
            raise CommandError("pending_migrations")
        documents = Document.objects.all()
        cleanup = StorageCleanup.objects.all()
        if institution_id is not None:
            documents = documents.filter(institution_id=institution_id)
            cleanup = cleanup.filter(institution_id=institution_id)
        counts = documents.aggregate(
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
        counts["quarantined"] = cleanup.filter(quarantined_at__isnull=False).count()
        counts["cleanup_due"] = cleanup.filter(
            due_at__lte=timezone.now(), quarantined_at__isnull=True
        ).count()
        self.stdout.write(json.dumps(counts, sort_keys=True))
        if options["check"] and any(
            counts[key]
            for key in (
                "quarantined",
                "exhausted",
                "unavailable",
                "internal_errors",
                "integrity",
                "missing",
                "publication_failures",
                "blocked_holding_slot",
            )
        ):
            raise CommandError("intervention_required")
