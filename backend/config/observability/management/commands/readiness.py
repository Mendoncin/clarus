import subprocess
import sys

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from config.readiness import PROBES

FAILED_CHECK = {
    "vector": "missing_extension",
    "migrations": "pending_migrations",
    "cache": "redis_read_write_failed",
}


class Command(BaseCommand):
    help = "Check PostgreSQL, pgvector, applied migrations, Redis cache and broker."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument(
            "--timeout", type=int, default=5, help="Seconds per probe (1–30)."
        )

    def handle(self, *args, timeout, **options):
        if not 1 <= timeout <= 30:
            raise CommandError("Probe timeout must be between 1 and 30 seconds.")
        if settings.CLARUS_PROCESS_ROLE == "migrate":
            raise CommandError("Readiness requires runtime settings.")

        ready = True
        database_ok = False
        for name in PROBES:
            if name in {"vector", "migrations"} and not database_ok:
                self.stdout.write(f"{name}: skipped (postgresql failed)")
                continue
            status = self.probe(name, timeout)
            if name == "postgresql":
                database_ok = status == "ok"
            ready &= status == "ok"
            self.stdout.write(f"{name}: {status}")
        if not ready:
            raise CommandError("Readiness failed.")

    def probe(self, name, timeout):
        try:
            result = subprocess.run(
                [sys.executable, "-m", "config.readiness", name],
                cwd=settings.BASE_DIR,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return "timeout"
        except OSError:
            return "probe_start_failed"
        if result.returncode == 0:
            return "ok"
        if name == "migrations" and result.returncode == 3:
            return "incompatible_document_storage"
        if result.returncode == 2:
            return FAILED_CHECK.get(name, "failed")
        return "unavailable_or_probe_failed"
