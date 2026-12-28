"""Opt-in PostgreSQL tests. Run via deploy/postgres/test.sh."""

import os
import re
import unittest
from contextlib import ExitStack

import django
import psycopg
from django.db import ProgrammingError, connections, migrations, models, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.state import ProjectState

INTERVAL = "public.conversations_knowledgegapcaptureinterval"
SCOPE = "public.conversations_knowledgegapretentionscope"
MARK = "public.conversations_knowledgegapmark"
COHORT = "public.institutions_analyticscohortrelease"
LEGACY = "public.institutions_analyticsprivacyrelease"
SNAPSHOT = "public.institutions_analyticscohortsnapshot"


def local_connection(role, database="clarus_local"):
    password = {
        "clarus_owner": "clarus-local-synthetic-owner",
        "clarus_app": "clarus-local-synthetic-app",
    }[role]
    connection = psycopg.connect(
        host="postgres",
        port=5432,
        dbname=database,
        user=role,
        password=password,
        connect_timeout=5,
        autocommit=True,
    )
    expected = os.environ.get("BK024_TEST_CLUSTER", "")
    if connection.execute("SHOW cluster_name").fetchone()[0] != expected:
        connection.close()
        raise RuntimeError("Disposable BK-024 cluster marker mismatch")
    return connection


class PostgreSQLRoles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not re.fullmatch(
            r"clarus-bk024-p1-test-[a-z0-9]+", os.environ.get("BK024_TEST_CLUSTER", "")
        ):
            raise RuntimeError("Run tests through the disposable Compose harness")
        sessions = ExitStack()
        cls.addClassCleanup(sessions.close)
        cls.app = sessions.enter_context(local_connection("clarus_app"))
        cls.owner = sessions.enter_context(local_connection("clarus_owner"))
        os.environ["DB_USER"] = "clarus_app"
        os.environ["DB_PASSWORD"] = "clarus-local-synthetic-app"
        django.setup()
        cls.addClassCleanup(connections.close_all)

    def assert_denied(self, query):
        with self.assertRaises(psycopg.Error) as raised:
            # Roll back even if a test operation is accidentally allowed.
            with self.app.transaction(force_rollback=True):
                self.app.execute(query)
        self.assertEqual(raised.exception.sqlstate, "42501", query)

    def test_runtime_cannot_administer_schema_objects(self):
        self.assertTrue(
            self.owner.execute(
                "SELECT EXISTS (SELECT FROM pg_available_extensions WHERE name = 'hstore')"
            ).fetchone()[0]
        )
        for query in (
            "CREATE TABLE public.bk024_denied (id integer)",
            "ALTER TABLE public.django_migrations ADD COLUMN denied integer",
            "DROP TABLE public.django_migrations",
            "CREATE INDEX bk024_denied ON public.django_migrations (name)",
            "ALTER INDEX public.django_migrations_pkey RENAME TO bk024_denied",
            "DROP INDEX public.django_migrations_pkey",
            "CREATE SCHEMA bk024_denied",
            "CREATE TEMP TABLE bk024_denied (id integer)",
            "CREATE EXTENSION hstore",
            "ALTER EXTENSION vector ADD FUNCTION pg_catalog.abs(integer)",
            "DROP EXTENSION vector",
            "TRUNCATE public.accounts_user",
            "CREATE TRIGGER bk024_denied BEFORE UPDATE ON public.django_migrations "
            "FOR EACH ROW EXECUTE FUNCTION public.analytics_release_immutable()",
            f"ALTER TABLE {COHORT} DISABLE TRIGGER analytics_release_immutable",
            f"DROP TRIGGER analytics_release_immutable ON {COHORT}",
            f"CREATE OR REPLACE TRIGGER analytics_release_immutable BEFORE DELETE ON {COHORT} "
            "FOR EACH ROW EXECUTE FUNCTION public.analytics_release_immutable()",
            "ALTER FUNCTION public.analytics_release_immutable() RENAME TO bk024_denied",
            "DROP FUNCTION public.analytics_release_immutable() CASCADE",
            "CREATE OR REPLACE FUNCTION public.analytics_release_immutable() "
            "RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RETURN NEW; END $$",
            "SELECT public.analytics_release_immutable()",
        ):
            with self.subTest(query=query):
                self.assert_denied(query)

    def test_runtime_cannot_escalate_or_administer_server(self):
        for query in (
            "CREATE ROLE bk024_denied",
            "ALTER ROLE clarus_app CREATEDB",
            "ALTER ROLE clarus_owner PASSWORD NULL",
            "CREATE DATABASE bk024_denied",
            "SET ROLE clarus_owner",
            "SET ROLE clarus_admin",
            "SET SESSION AUTHORIZATION clarus_owner",
            "GRANT clarus_owner TO clarus_app",
            "GRANT pg_read_server_files TO clarus_app",
            "SET session_replication_role = replica",
            "SELECT pg_read_file('PG_VERSION')",
            "SELECT pg_ls_dir('.')",
            "SELECT pg_create_restore_point('bk024_denied')",
            "SELECT pg_create_physical_replication_slot('bk024_denied')",
            "ALTER DEFAULT PRIVILEGES FOR ROLE clarus_owner GRANT INSERT ON TABLES TO clarus_app",
        ):
            with self.subTest(query=query):
                # CREATE DATABASE checks the transaction block before privileges.
                if query.startswith("CREATE DATABASE"):
                    with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                        self.app.execute(query)
                else:
                    self.assert_denied(query)
        with self.assertRaises(psycopg.OperationalError) as raised:
            local_connection("clarus_app", "postgres")
        self.assertIn("permission denied for database", str(raised.exception))

    def test_runtime_cannot_mutate_control_and_protected_fields(self):
        for query in (
            "INSERT INTO public.django_migrations (app, name, applied) VALUES ('probe', 'probe', now())",
            "UPDATE public.django_migrations SET name = 'probe' WHERE false",
            "DELETE FROM public.django_migrations WHERE false",
            f"INSERT INTO {LEGACY} (month) VALUES (DATE '2000-01-01')",
            f"UPDATE {LEGACY} SET month = month WHERE false",
            f"DELETE FROM {LEGACY} WHERE false",
            f"TRUNCATE {LEGACY}",
            f"UPDATE {COHORT} SET month = month WHERE false",
            f"DELETE FROM {COHORT} WHERE false",
            f"TRUNCATE {COHORT}",
            f"DELETE FROM {INTERVAL} WHERE false",
            f"UPDATE {INTERVAL} SET revision = revision WHERE false",
            f"UPDATE {SCOPE} SET month = month WHERE false",
            f"DELETE FROM {SCOPE} WHERE false",
            f"UPDATE {MARK} SET category = category WHERE false",
            f"UPDATE {SNAPSHOT} SET payload = payload WHERE false",
            f"DELETE FROM {SNAPSHOT} WHERE false",
            "UPDATE public.conversations_knowledgegapcaptureepoch SET started_at = now()",
            "UPDATE public.conversations_message SET content = 'probe' WHERE false",
            "DELETE FROM public.conversations_message WHERE false",
            "UPDATE public.integrations_integration SET assistant_id = assistant_id WHERE false",
            "UPDATE public.integrations_integrationcredential SET key_id = key_id WHERE false",
            "UPDATE public.integrations_integrationsession SET external_user_id = external_user_id WHERE false",
        ):
            with self.subTest(query=query):
                self.assert_denied(query)
        applied = self.app.execute("SELECT count(*) FROM public.django_migrations")
        self.assertGreater(applied.fetchone()[0], 0)

    def test_runtime_can_write_permitted_evidence_and_triggers_still_fire(self):
        with self.app.transaction(force_rollback=True):
            institution = self.app.execute(
                "INSERT INTO public.institutions_institution "
                "(name, slug, is_active, created_at, updated_at) "
                "VALUES ('BK-024', 'bk024-roles-probe', true, now(), now()) RETURNING id"
            ).fetchone()[0]
            self.assertGreater(institution, 0)  # IDENTITY works without sequence USAGE.
            release = self.app.execute(
                f"INSERT INTO {COHORT} "
                "(institution_id, family, month, partition, mechanism, profile_version, "
                "profile_digest, profile, charge_ratio, cohort_start, cohort_end, protected_cells, created_at) "
                "VALUES (%s, 'H', '2000-01-01', 'probe', 'probe', 'probe', 'probe', '{}', "
                "'unknown', '2000-01-01', '2000-01-01', '{}', now()) RETURNING id",
                (institution,),
            ).fetchone()[0]
            self.assertEqual(
                self.app.execute(
                    f"SELECT family FROM {COHORT} WHERE id = %s", (release,)
                ).fetchone(),
                ("H",),
            )
            self.app.execute(
                f"INSERT INTO {SNAPSHOT} (release_id, definitions_version, payload, published_at) "
                "VALUES (%s, 5, '{}', now())",
                (release,),
            )
            self.assertEqual(
                self.app.execute(
                    f"UPDATE {SNAPSHOT} SET published_at = now() WHERE release_id = %s",
                    (release,),
                ).rowcount,
                1,
            )
            self.app.execute(
                f"INSERT INTO {INTERVAL} (taxonomy_version, revision, configuration_digest, enabled, "
                "started_at, recorded_at, retention_checked_at, certified, published_retention_days, "
                "unpublished_retention_days) VALUES (2, 'probe', '', false, now(), now(), now(), false, 30, 45)"
            )
            with self.assertRaises(psycopg.errors.CheckViolation):
                with self.app.transaction():
                    self.app.execute(
                        f"UPDATE {INTERVAL} SET retention_checked_at = NULL WHERE revision = 'probe'"
                    )
            self.assertEqual(
                self.app.execute(
                    f"UPDATE {INTERVAL} SET retention_checked_at = now() + interval '1 second' "
                    "WHERE revision = 'probe'"
                ).rowcount,
                1,
            )
            self.app.execute(
                f"INSERT INTO {SCOPE} (institution_id, month, deadline, cohort_month, prepared_at) "
                "VALUES (%s, '2000-01-01', now(), NULL, NULL)",
                (institution,),
            )
            self.assertEqual(
                self.app.execute(
                    f"UPDATE {SCOPE} SET deadline = now() - interval '1 hour' WHERE institution_id = %s",
                    (institution,),
                ).rowcount,
                1,
            )
            with self.assertRaises(psycopg.errors.CheckViolation):
                with self.app.transaction():
                    self.app.execute(
                        f"UPDATE {SCOPE} SET deadline = now() + interval '1 hour' WHERE institution_id = %s",
                        (institution,),
                    )

    def test_future_objects_are_private_until_approved(self):
        self.assertEqual(
            self.owner.execute(
                "SELECT current_user, pg_get_userbyid(relowner) FROM pg_class "
                "WHERE oid = 'public.bk024_future'::regclass"
            ).fetchone(),
            ("clarus_owner", "clarus_owner"),
        )
        self.assertEqual(
            self.owner.execute(
                "INSERT INTO public.bk024_future DEFAULT VALUES RETURNING id"
            ).fetchone()[0],
            1,
        )
        self.assert_denied("SELECT * FROM public.bk024_future")
        self.assert_denied("INSERT INTO public.bk024_future DEFAULT VALUES")
        self.assert_denied("SELECT nextval('public.bk024_future_id_seq')")
        self.assert_denied("SELECT public.bk024_future_value()")

    def test_runtime_uses_only_the_approved_serial_sequence(self):
        with self.app.transaction(force_rollback=True):
            self.assertGreater(
                self.app.execute(
                    "INSERT INTO public.auth_group (name) VALUES ('BK-024 serial probe') "
                    "RETURNING bk024_probe"
                ).fetchone()[0],
                0,
            )
        self.assert_denied("SELECT setval('public.auth_group_bk024_probe_seq', 1)")

    def test_runtime_retention_cleanup_records_coverage_and_deletes_expired_marks(self):
        from datetime import date

        from apps.accounts.models import User
        from apps.assistants.models import Assistant
        from apps.conversations.models import (
            Conversation,
            KnowledgeGapCoverageFailure,
            KnowledgeGapMark,
        )
        from apps.institutions.models import Institution
        from apps.institutions.monthly import cleanup_scope
        from django.utils import timezone

        month = date(2000, 1, 1)
        with transaction.atomic():
            institution = Institution.objects.create(
                name="BK-024", slug="bk024-retention"
            )
            assistant = Assistant.objects.create(
                institution=institution, name="Synthetic"
            )
            user = User.objects.create_user(
                "retention@example.invalid", institution=institution, role="admin"
            )
            conversation = Conversation.objects.create(
                institution=institution, assistant=assistant, user=user
            )
            mark = KnowledgeGapMark.objects.create(
                institution=institution,
                conversation=conversation,
                month=month,
                category="unknown",
                taxonomy_version=2,
            )
            self.assertEqual(
                cleanup_scope(
                    institution_id=institution.pk, month=month, now=timezone.now()
                ),
                1,
            )
            self.assertFalse(KnowledgeGapMark.objects.filter(pk=mark.pk).exists())
            self.assertTrue(
                KnowledgeGapCoverageFailure.objects.filter(
                    institution=institution, month=month, taxonomy_version=2
                ).exists()
            )
            transaction.set_rollback(True)

    def test_runtime_cannot_apply_a_django_ddl_migration(self):
        db = connections["default"]
        try:
            with db.cursor() as cursor:
                cursor.execute("SELECT current_user, current_setting('cluster_name')")
                self.assertEqual(
                    cursor.fetchone(), ("clarus_app", os.environ["BK024_TEST_CLUSTER"])
                )
            executor = MigrationExecutor(db)
            migration = migrations.Migration("0001_probe", "bk024_roles")
            migration.operations = [
                migrations.CreateModel(
                    "DDLProbe", [("id", models.IntegerField(primary_key=True))]
                )
            ]
            with self.assertRaises(ProgrammingError) as raised:
                executor.apply_migration(ProjectState(), migration)
            self.assertEqual(raised.exception.__cause__.sqlstate, "42501")
            self.assertIn("permission denied for schema public", str(raised.exception))
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
