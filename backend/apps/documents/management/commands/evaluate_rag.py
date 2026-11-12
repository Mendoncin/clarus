"""Only Phase A validation; deliberately no runner or preparation operation."""

import json

from django.core.management.base import BaseCommand, CommandError

from apps.documents.evaluation.__main__ import add_validation_arguments
from apps.documents.evaluation.validation import validate_files


class Command(BaseCommand):
    help = "Validate the versioned synthetic evaluation corpus/dataset offline."
    requires_system_checks = []
    requires_migrations_checks = False

    def add_arguments(self, parser):
        add_validation_arguments(parser)

    def handle(self, *args, **options):
        report = validate_files(
            options["manifest"],
            options["dataset"],
            identities_path=options["identities"],
            previous_dataset_path=options["previous_dataset"],
        )
        self.stdout.write(json.dumps(report.as_dict(), ensure_ascii=False, indent=2))
        if not report.valid:
            raise CommandError(f"{len(report.errors)} offline validation error(s)")
