"""Additive protections. Reversal refuses to discard consumed v2 evidence."""

from django.db import migrations
from django.db.migrations.exceptions import IrreversibleError

TABLES = ("institutions_analyticsprivacyrelease", "institutions_analyticscohortrelease")


def install(apps, schema_editor):
    schema_editor.execute("""
        CREATE FUNCTION analytics_release_immutable() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'Analytics release evidence is append-only'
                USING ERRCODE = '23514';
        END;
        $$ LANGUAGE plpgsql;
    """)
    for table in TABLES:
        schema_editor.execute(f"""
            CREATE TRIGGER analytics_release_immutable
            BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION analytics_release_immutable();
            CREATE TRIGGER analytics_release_truncate_guard
            BEFORE TRUNCATE ON {table}
            FOR EACH STATEMENT EXECUTE FUNCTION analytics_release_immutable();
        """)


def uninstall(apps, schema_editor):
    if (
        apps.get_model("institutions", "AnalyticsCohortRelease")
        .objects.using(schema_editor.connection.alias)
        .exists()
    ):
        raise IrreversibleError("Cannot discard consumed cohort privacy budgets")
    for table in TABLES:
        schema_editor.execute(f"DROP TRIGGER analytics_release_immutable ON {table}")
        schema_editor.execute(
            f"DROP TRIGGER analytics_release_truncate_guard ON {table}"
        )
    schema_editor.execute("DROP FUNCTION analytics_release_immutable()")


class Migration(migrations.Migration):
    dependencies = [
        ("institutions", "0004_analyticscohortrelease_analyticscohortsnapshot_and_more")
    ]
    operations = [migrations.RunPython(install, uninstall)]
