"""Run a bounded PostgreSQL reconciliation cycle independently of Celery Beat."""

import json
import os
from dataclasses import fields

from config.observability.events import new_id, scoped_context
from config.readiness import migrations
from django.core.management.base import BaseCommand, CommandError

from apps.documents.recovery import Policy, run


class Command(BaseCommand):
    help = "Recover pending document work using durable PostgreSQL intents."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--institution-id", type=int)
        for field in fields(Policy):
            parser.add_argument("--" + field.name.replace("_", "-"), type=int)

    def handle(self, *args, **options):
        institution = options["institution_id"]
        if institution is not None and institution <= 0:
            raise CommandError("--institution-id must be positive")
        try:
            values = {}
            for field in fields(Policy):
                setting = "CLARUS_RECONCILE_" + field.name.upper()
                value = options[field.name]
                if value is None and setting in os.environ:
                    try:
                        value = int(os.environ[setting])
                    except ValueError:
                        raise ValueError(f"{setting} must be an integer") from None
                if value is not None:
                    values[field.name] = value
            policy = Policy(**values)
        except ValueError as error:
            raise CommandError(str(error)) from None

        if not migrations():
            raise CommandError("pending_migrations")
        with scoped_context(
            service="command", correlation_id=new_id(), correlation_origin="command"
        ):
            totals = run(policy, institution_id=institution, dry_run=options["dry_run"])
        self.stdout.write(json.dumps(totals, sort_keys=True))
