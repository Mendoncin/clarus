"""Run one readiness probe in an isolated process with an exit-only result."""

import sys
from uuid import uuid4

import django
from django.core.cache import caches
from django.core.cache.backends.redis import RedisCache
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from config.celery import app
from config.process_role import require_runtime


def postgresql():
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        return cursor.fetchone() == (1,)


def vector():
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = %s)", ["vector"]
        )
        return cursor.fetchone() == (True,)


def migrations():
    executor = MigrationExecutor(connection)
    executor.loader.check_consistent_history(connection)
    if executor.migration_plan(executor.loader.graph.leaf_nodes()):
        return False
    return True


def compatible_storage():
    from apps.documents.models import DocumentFile, StorageCleanup
    from apps.documents.source_storage import selected_s3
    from django.db.models import Q

    linked = DocumentFile.objects.filter(
        Q(storage_token__isnull=False) | Q(file__startswith="d/s3/")
    )
    jobs = StorageCleanup.objects.all()
    storage = selected_s3()
    if storage is None:
        return not linked.exists() and not jobs.exists()
    return (
        not linked.exclude(
            file__startswith=f"d/s3/{storage.namespace}/", storage_token__isnull=False
        ).exists()
        and not jobs.exclude(namespace=storage.namespace).exists()
    )


def cache():
    backend = caches["default"]
    if not isinstance(backend, RedisCache):
        return False
    value = uuid4().hex
    key = f"readiness:{value}"
    backend.set(key, value, timeout=60)
    try:
        return backend.get(key) == value
    finally:
        backend.delete(key)


def broker():
    for connect in (app.connection_for_read, app.connection_for_write):
        with connect() as broker_connection:
            broker_connection.ensure_connection(max_retries=0)
    return True


PROBES = {
    probe.__name__: probe for probe in (postgresql, vector, migrations, cache, broker)
}


if __name__ == "__main__":
    require_runtime()
    django.setup()
    name = sys.argv[1]
    if not PROBES[name]():
        sys.exit(2)
    if name == "migrations" and not compatible_storage():
        sys.exit(3)
