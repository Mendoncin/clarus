"""Privilege checks on an explicitly pinned disposable PostgreSQL cluster only."""

import ast
import os
from contextlib import contextmanager

import pytest
from apps.documents.evaluation import corpus as corpus_module
from apps.documents.evaluation.adapters import ContractFailure
from apps.documents.evaluation.budget import TokenBudget
from apps.institutions.models import Institution
from django.db import connection
from psycopg import sql

from .test_evaluation_phase_c_hardening import mutated_function
from .test_evaluation_phase_c_postgres import live_options as live_options

pytestmark = pytest.mark.django_db


@pytest.fixture
def privilege_context(live_options):
    expected_cluster = os.environ.get("CLARUS_DISPOSABLE_PG_CLUSTER", "")
    if not expected_cluster.startswith("clarus_hc_"):
        pytest.skip(
            "Privilege DDL requires an explicitly provisioned disposable HC cluster"
        )
    with connection.cursor() as cursor:
        cursor.execute("SHOW cluster_name")
        assert cursor.fetchone()[0] == expected_cluster, (
            "Disposable cluster identity mismatch"
        )
        cursor.execute("SELECT current_database(), current_user, session_user")
        database, role, session_role = cursor.fetchone()
    assert database.startswith("test_clarus_eval_")
    assert role == session_role == "clarus_eval_phasec_runner"
    loaded = corpus_module.load_corpus(live_options)
    assert loaded.validation["valid"]
    assert TokenBudget(live_options["max_tokens"]).maximum > 0
    slug = corpus_module.evaluation_slug(loaded)
    Institution.objects.create(slug=slug, name=loaded.manifest["institution"]["name"])
    assert corpus_module.inspect_corpus(loaded, slug)[0].slug == slug
    # All identity, profile, pgvector, storage and namespace checks pass first.
    assert (
        corpus_module.guard_environment(live_options["database_identity"])["user"]
        == role
    )
    return live_options, database, role


@contextmanager
def prohibited_privilege(context, privilege):
    _, database, role = context
    with connection.cursor() as cursor:
        cursor.execute("RESET SESSION AUTHORIZATION")
        cursor.execute(
            "SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=current_database()"
        )
        owner = cursor.fetchone()[0]
        assert owner != role
        if privilege == "owner":
            cursor.execute(
                sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                    sql.Identifier(database), sql.Identifier(role)
                )
            )
        else:
            assert privilege in {"SUPERUSER", "CREATEDB", "CREATEROLE"}
            cursor.execute(
                sql.SQL("ALTER ROLE {} {}").format(
                    sql.Identifier(role), sql.SQL(privilege)
                )
            )
        cursor.execute(
            sql.SQL("SET SESSION AUTHORIZATION {}").format(sql.Identifier(role))
        )
    try:
        yield
    finally:
        # Reset role and ownership before the existing fixture/transaction cleanup.
        # Even a failed Python assertion leaves no privileged role behind.
        with connection.cursor() as cursor:
            cursor.execute("RESET SESSION AUTHORIZATION")
            if privilege == "owner":
                cursor.execute(
                    sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                        sql.Identifier(database), sql.Identifier(owner)
                    )
                )
            cursor.execute(
                sql.SQL("ALTER ROLE {} NOSUPERUSER NOCREATEDB NOCREATEROLE").format(
                    sql.Identifier(role)
                )
            )
            cursor.execute(
                sql.SQL("SET SESSION AUTHORIZATION {}").format(sql.Identifier(role))
            )


def assert_privilege_rejected(context):
    options, _, _ = context
    try:
        corpus_module.guard_environment(options["database_identity"])
    except ContractFailure as error:
        assert error.outcome == "corpus_incompatible"
        assert error.incident["type"] == "unprivileged_evaluation_role_required"
        assert error.incident["component"] == "environment"
    else:
        raise AssertionError(
            "privileged role accepted despite valid independent guards"
        )


def remove_privilege_guard(tree):
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.If)
            and isinstance(node.test, ast.Call)
            and isinstance(node.test.func, ast.Name)
            and node.test.func.id == "any"
        ):
            assert len(node.test.args) == 1
            node.test = ast.BoolOp(
                op=ast.And(), values=[node.test, ast.Constant(False)]
            )
            return 1
    return 0


def test_HC05_unprivileged_role_passes_all_guards(privilege_context):
    options, database, role = privilege_context
    observed = corpus_module.guard_environment(options["database_identity"])
    assert observed["database"] == database and observed["user"] == role
    assert observed["pgvector"]


@pytest.mark.parametrize("privilege", ["SUPERUSER", "owner", "CREATEDB", "CREATEROLE"])
@pytest.mark.parametrize(
    "mutated", [False, True], ids=["guard-active", "guard-removed-killed"]
)
def test_HC06_07_08_privilege_guard_is_independently_sensitive(
    privilege_context, monkeypatch, privilege, mutated
):
    with prohibited_privilege(privilege_context, privilege):
        if mutated:
            mutant = mutated_function(
                corpus_module.guard_environment, remove_privilege_guard
            )
            with monkeypatch.context() as scope:
                scope.setattr(corpus_module, "guard_environment", mutant)
                with pytest.raises(AssertionError, match="privileged role accepted"):
                    assert_privilege_rejected(privilege_context)
        else:
            assert_privilege_rejected(privilege_context)
    # Restoration itself is checked, not merely left to fixture teardown.
    assert (
        corpus_module.guard_environment(privilege_context[0]["database_identity"])[
            "user"
        ]
        == privilege_context[2]
    )
