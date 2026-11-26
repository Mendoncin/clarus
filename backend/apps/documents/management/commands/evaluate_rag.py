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
        operation.choices = ["validate", "prepare-corpus", "run", "compare"]
        parser.add_argument("--split", choices=["dev", "holdout", "all"], default="dev")
        parser.add_argument("--limit-cases", type=int)
        parser.add_argument("--case-id", action="append", default=[])
        parser.add_argument("--max-tokens", type=int)
        parser.add_argument("--max-attempts", type=int, default=1)
        parser.add_argument("--report")
        parser.add_argument("--database-identity")
        parser.add_argument("--institution-slug")
        parser.add_argument("--dry-run", action="store_true")
        from apps.documents.evaluation.comparison import CHANGE_TYPES

        parser.add_argument("--baseline", action="append", default=[])
        parser.add_argument("--candidate", action="append", default=[])
        parser.add_argument("--change-type", choices=CHANGE_TYPES)
        parser.add_argument(
            "--purpose", choices=["audit", "release_review", "research"]
        )
        parser.add_argument("--output")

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
        if options["operation"] == "compare":
            from django.conf import settings

            from apps.documents.evaluation.comparison import (
                ComparisonError,
                compare_runs,
            )
            from apps.documents.evaluation.comparison_io import (
                envelope,
                load_sides,
                write_comparison,
            )

            try:
                baseline, candidate = load_sides(
                    options["baseline"], options["candidate"]
                )
                comparison = envelope(
                    compare_runs(
                        baseline,
                        candidate,
                        change_type=options["change_type"],
                        split=options["split"],
                        purpose=options["purpose"],
                    )
                )
                if options["output"] and options["report"]:
                    raise ComparisonError("Use only one comparison destination")
                path = write_comparison(
                    comparison,
                    options["output"] or options["report"],
                    inputs=options["baseline"] + options["candidate"],
                    forbidden_roots=[
                        settings.MEDIA_ROOT,
                        getattr(settings, "STATIC_ROOT", None),
                    ],
                )
            except ComparisonError as error:
                raise CommandError(str(error)) from None
            except (ValueError, OSError, TypeError, RecursionError):
                raise CommandError(
                    "Invalid comparison inputs, arguments or private destination"
                ) from None
            self.stdout.write(
                json.dumps(
                    {
                        "comparison_id": comparison["comparison_id"],
                        "comparability": comparison["analysis"]["comparability"][
                            "status"
                        ],
                        "conclusion": comparison["analysis"]["conclusion"]["status"],
                        "report": str(path),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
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
