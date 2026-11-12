"""Prospective preparation and read-only verification of public operational scopes."""

from datetime import UTC, date, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from apps.conversations.knowledge_gap_coverage import effective_time, month_bounds
from apps.conversations.knowledge_gap_retention import (
    prepare_cohort_retention,
    prepared_deadline,
    validate_cohort_retention,
)
from apps.institutions.models import Institution
from apps.institutions.monthly import next_month
from apps.institutions.operational_events import Operation, error_code


class Command(BaseCommand):
    help = "Prepare all potential thematic event scopes before the consuming UTC cohort starts; --verify never writes."

    def add_arguments(self, parser):
        tenants = parser.add_mutually_exclusive_group(required=True)
        tenants.add_argument("--institution", type=int)
        tenants.add_argument("--all-institutions", action="store_true")
        cohorts = parser.add_mutually_exclusive_group(required=True)
        cohorts.add_argument("--cohort", help="YYYY-MM")
        cohorts.add_argument("--next-cohort", action="store_true")
        parser.add_argument("--verify", action="store_true")

    def handle(self, *args, **options):
        if bool(options["institution"]) == bool(options["all_institutions"]) or bool(
            options["cohort"]
        ) == bool(options["next_cohort"]):
            raise CommandError(
                "Choose one institution selector and one cohort selector."
            )
        if options["verify"] and connection.in_atomic_block:
            raise CommandError("Verification requires its own read-only transaction.")
        now = timezone.now().astimezone(UTC)
        try:
            if options["next_cohort"]:
                month = next_month(now.date().replace(day=1))
            else:
                month = date.fromisoformat(options["cohort"] + "-01")
                if month.strftime("%Y-%m") != options["cohort"]:
                    raise ValueError
        except (ValueError, TypeError):
            raise CommandError("Canonical YYYY-MM required.") from None
        operation = Operation(
            self.stdout,
            "retention_verify" if options["verify"] else "retention_prepare",
            period=month.strftime("%Y-%m"),
        )
        try:
            now = effective_time(now)
            if options["next_cohort"]:
                month = next_month(now.date().replace(day=1))
                operation.period = month.strftime("%Y-%m")
        except Exception:
            operation.emit(
                "failed", code="infrastructure", examined=0, failures=1, succeeded=0
            )
            raise CommandError("Retention metadata unavailable.") from None
        try:
            validate_cohort_retention(for_publication=True)
        except (ValueError, TypeError):
            operation.emit(
                "failed", code="configuration", examined=0, failures=1, succeeded=0
            )
            raise CommandError("Retention configuration incompatible.") from None
        institutions = Institution.objects.order_by("pk")
        if not options["all_institutions"]:
            institutions = institutions.filter(pk=options["institution"])
        examined = succeeded = failures = 0
        reasons = {}
        try:
            for institution_id in institutions.values_list("pk", flat=True).iterator():
                examined += 1
                try:
                    if options["verify"]:
                        with transaction.atomic():
                            with connection.cursor() as cursor:
                                cursor.execute(
                                    "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
                                )
                            self.verify(institution_id, month, now)
                    else:
                        with transaction.atomic():
                            prepare_cohort_retention(
                                institution_id=institution_id, cohort_month=month
                            )
                            self.verify(
                                institution_id,
                                month,
                                effective_time(timezone.now().astimezone(UTC)),
                            )
                except Exception as error:
                    failures += 1
                    code = (
                        "deadline_missed"
                        if now >= month_bounds(month)[0]
                        else error_code(error)
                    )
                    reasons[code] = reasons.get(code, 0) + 1
                else:
                    succeeded += 1
        except Exception:
            failures += 1
            reasons["infrastructure"] = reasons.get("infrastructure", 0) + 1
        if not examined and not options["all_institutions"]:
            failures += 1
            reasons["institution_unavailable"] = 1
        operation.emit(
            "partial"
            if failures and succeeded
            else "failed"
            if failures
            else "completed",
            examined=examined,
            succeeded=succeeded,
            failures=failures,
            reasons=reasons,
            deadline=month_bounds(month)[0].isoformat().replace("+00:00", "Z"),
        )
        if failures:
            raise CommandError(
                "Retention operation incomplete; inspect aggregate reason codes."
            )

    @staticmethod
    def verify(institution_id, month, now):
        # Only SELECTs. In particular, never call mark_deadline, preparation,
        # observe_operational_time, cleanup or classification in this path.
        from apps.conversations.knowledge_gap_domains import TAXONOMY_VERSION
        from apps.conversations.models import KnowledgeGapCaptureEpoch

        epoch = KnowledgeGapCaptureEpoch.objects.filter(
            taxonomy_version=TAXONOMY_VERSION
        ).first()
        if (
            epoch is None
            or epoch.retention_owned_from is None
            or month_bounds(month)[0] < epoch.retention_owned_from
        ):
            raise ValueError("Preparation precedes retention ownership")
        for event_month in (month, next_month(month)):
            deadline = prepared_deadline(
                institution_id=institution_id,
                cohort_month=month,
                event_month=event_month,
            )
            if (
                deadline is None
                or deadline <= now
                or deadline <= month_bounds(month)[1] + timedelta(days=8)
            ):
                raise ValueError("Preparation absent or expired")
