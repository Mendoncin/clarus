"""Explicit DBA privileges for disposable test teardown/adversarial corruption.

This code is never imported by the application. No runtime setting/GUC can bypass
release triggers. Production application roles must not own tables or ALTER them.
"""

from contextlib import contextmanager

from django.db import connection


@contextmanager
def owner_maintenance(*, trigger):
    assert connection.vendor == "postgresql"
    assert connection.settings_dict["NAME"].startswith("test_")
    assert trigger in {
        "analytics_release_truncate_guard",
        "analytics_release_immutable",
        "kg_integrity_truncate_guard",
        "kg_retention_monotonic",
        "kg_prepared_owner_guard",
    }
    with connection.cursor() as cursor:
        if connection.in_atomic_block:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cursor.execute(
            "SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=current_schema() AND relname IN ('institutions_analyticsprivacyrelease','institutions_analyticscohortrelease','conversations_knowledgegapretentionscope','conversations_knowledgegapcaptureepoch','conversations_knowledgegapcaptureinterval','conversations_knowledgegapmark')"
        )
        tables = [row[0] for row in cursor.fetchall()]
        # Historical migration states may not yet have these triggers.
        protected = []
        for table in tables:
            cursor.execute(
                "SELECT 1 FROM pg_trigger WHERE tgrelid=%s::regclass AND tgname=%s",
                [table, trigger],
            )
            if cursor.fetchone():
                cursor.execute(f'ALTER TABLE "{table}" DISABLE TRIGGER "{trigger}"')
                protected.append(table)
        try:
            yield
        finally:
            for table in protected:
                cursor.execute(f'ALTER TABLE "{table}" ENABLE TRIGGER "{trigger}"')
            if connection.in_atomic_block:
                cursor.execute("SET CONSTRAINTS ALL DEFERRED")
