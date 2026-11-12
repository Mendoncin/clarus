"""Retention cleanup; historical v4 publication writer permanently retired."""

from datetime import UTC, date

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, transaction
from django.utils import timezone

from apps.conversations.knowledge_gap_retention import (
    capture_authorized,
    retention_days,
)
from apps.institutions.models import Institution
from apps.institutions.monthly import (
    CleanupStats,
    available_months,
    cleanup_marks,
    publish_month,
)
from apps.institutions.operational_events import Operation, error_code


class Command(BaseCommand):
    help = (
        "Clean expired derived marks. v4 publication is permanently retired by D-N1(a)."
    )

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
        if options["cleanup_only"] and options["month"]:
            raise CommandError("Use --cleanup-only without --month.")
        months = []
        available = skipped = 0
        if not options["cleanup_only"]:
            months = available_months(now=now)
            if options["month"]:
                if options["month"] not in months:
                    raise CommandError("Month is invalid or not eligible.")
                months = [options["month"]]
        # Cleanup never depends on successfully publishing anything, on release
        # flags, or on an active Institution. A later publication failure cannot
        # roll back a completed retention transaction.
        operation = Operation(self.stdout, "retention_cleanup")
        stats = CleanupStats()
        try:
            retention_days()
        except (ValueError, TypeError):
            operation.emit("failed", failures=1, code="configuration")
            self.cleanup_result("failure", stats, self.stderr)
            raise CommandError(
                "Analytics retention configuration incompatible."
            ) from None
        try:
            cleanup_marks(now=now, stats=stats, continue_on_error=True)
        except Exception as error:
            operation.emit("failed", failures=1, code=error_code(error))
            self.cleanup_result("failure", stats, self.stderr)
            # Never echo a database exception: it may contain private SQL values.
            raise CommandError("Analytics retention cleanup failed.") from None
        if stats.failed_scopes:
            operation.emit(
                "partial" if stats.processed_scopes else "failed",
                failures=stats.failed_scopes,
                processed_scopes=stats.processed_scopes,
                reasons=stats.errors,
            )
            self.cleanup_result("failure", stats, self.stderr)
            raise CommandError("Analytics retention cleanup incomplete.")
        operation.emit("completed", failures=0, processed_scopes=stats.processed_scopes)
        self.cleanup_result("success", stats, self.stdout)
        if not options["cleanup_only"]:
            self.stdout.write(
                "D-N1(a): v4 publication permanently retired; historical reads preserved."
            )
            publication = Operation(
                self.stdout, "v4_publication", period=options["month"]
            )
            for institution_id in (
                Institution.objects.filter(is_active=True)
                .values_list("pk", flat=True)
                .iterator()
            ):
                for value in months:
                    try:
                        # A successful inner savepoint is not a committed release.
                        # Reject enclosing application transactions; report success
                        # only after this scope's outer durable commit succeeds.
                        with transaction.atomic(durable=True):
                            snapshot = publish_month(
                                institution_id=institution_id,
                                month=date.fromisoformat(value + "-01"),
                                now=now,
                            )
                    except (DatabaseError, ValueError, KeyError, TypeError) as error:
                        publication.emit("failed", failures=1, code=error_code(error))
                        raise CommandError("Analytics publication failed.") from None
                    available += int(snapshot is not None)
                    skipped += int(snapshot is None)
            publication.emit(
                "completed", failures=0, available_snapshots=available, skipped=skipped
            )
            self.stdout.write(
                f"Analytics publication results: available_snapshots={available}; skipped={skipped}."
            )
        self.stdout.write(
            "Analytics policy evaluated; eligible derived records cleaned."
        )

    def cleanup_result(self, status, stats, output):
        completed_at = timezone.now().astimezone(UTC).isoformat().replace("+00:00", "Z")
        output.write(
            "Analytics retention cleanup completed\n"
            f"status={status}\n"
            f"completed_at={completed_at}\n"
            f"deleted_marks={stats.deleted_marks}\n"
            f"processed_scopes={stats.processed_scopes}\n"
            f"affected_scopes={stats.affected_scopes}"
        )
