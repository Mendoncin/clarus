"""Operational stdout is one JSON result; application logging stays in stderr."""

import json
import sys

from config.observability.events import emit, exception_fields, new_id, scoped_context
from config.observability.metrics import aggregate, read_events, validate_labels
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError


class Command(BaseCommand):
    help = "Derive observed M-01–M-11 from JSONL stdin; optional read-only backlog."

    def add_arguments(self, parser):
        parser.add_argument("--backlog", action="store_true")
        parser.add_argument("--request-id")

    def handle(self, *args, **options):
        with scoped_context(
            service="command", correlation_id=new_id(), correlation_origin="command"
        ):
            lines = list(sys.stdin)
            try:
                result = aggregate(lines, request_id=options["request_id"])
            except ValueError as error:
                raise CommandError("invalid_request_id") from error
            if options["backlog"]:
                from apps.documents.operational_backlog import snapshot

                events, _ = read_events(lines)
                observed = {
                    (row["document_id"], row["processing_generation"])
                    for row in events
                    if row["event"] == "document.processing"
                    and row["outcome"] != "obsolete"
                    and "document_id" in row
                    and "processing_generation" in row
                }
                try:
                    backlog = snapshot(observed_processing=observed)
                    for row in backlog["series"]:
                        validate_labels(row["name"], row["labels"])
                    result["coverage"]["backlog_scope"] = (
                        "current_database_all_documents"
                    )
                    result["backlog"] = backlog
                    result["metrics"].extend(backlog["series"])
                except DatabaseError as error:
                    result["backlog"] = {"status": "unavailable"}
                    emit(
                        "telemetry.degraded",
                        component="telemetry",
                        outcome="failure",
                        level="WARNING",
                        error_code="database_unavailable",
                        **exception_fields(error),
                    )
            self.stdout.write(json.dumps(result, sort_keys=True, allow_nan=False))
