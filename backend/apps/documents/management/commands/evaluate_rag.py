"""Offline validation and explicitly isolated, budgeted manual evaluation."""

import json

from django.core.management.base import BaseCommand, CommandError

from apps.documents.evaluation.__main__ import add_validation_arguments
from apps.documents.evaluation.validation import validate_files


class Command(BaseCommand):
    help = (
        "Validate offline, prepare a synthetic corpus or run isolated RAG evaluation."
    )
    requires_system_checks = []
    requires_migrations_checks = False

    def add_arguments(self, parser):
        add_validation_arguments(parser)
        # Standalone Phase A retains its original validate-only parser.
        operation = next(a for a in parser._actions if a.dest == "operation")
        operation.choices = ["validate", "prepare-corpus", "run"]
        parser.add_argument("--split", choices=["dev", "holdout", "all"], default="dev")
        parser.add_argument("--limit-cases", type=int)
        parser.add_argument("--case-id", action="append", default=[])
        parser.add_argument("--max-tokens", type=int)
        parser.add_argument("--max-attempts", type=int, default=1)
        parser.add_argument("--report")
        parser.add_argument("--database-identity")
        parser.add_argument("--institution-slug")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        if options["operation"] == "validate":
            report = validate_files(
                options["manifest"],
                options["dataset"],
                identities_path=options["identities"],
                previous_dataset_path=options["previous_dataset"],
            )
            self.stdout.write(
                json.dumps(report.as_dict(), ensure_ascii=False, indent=2)
            )
            if not report.valid:
                raise CommandError(f"{len(report.errors)} offline validation error(s)")
            return
        # Lazy import: validate never imports the runner, DB services or providers.
        from apps.documents.evaluation.runner import execute

        try:
            report, path = execute(options)
        except (ValueError, OSError):
            raise CommandError(
                "Invalid evaluation arguments or private report destination"
            ) from None
        self.stdout.write(
            json.dumps(
                {
                    "run_id": report["run_id"],
                    "status": report["status"],
                    "report": str(path),
                    "estimate": report.get("estimate"),
                    "summary": report.get("summary"),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        if report["status"] not in {"complete", "dry_run"}:
            raise CommandError(f"Evaluation {report['status']}; see private report")
