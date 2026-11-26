"""C.2: real application logins on a separately identified disposable cluster."""

import json
import os
import secrets
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
from apps.documents.evaluation import corpus as corpus_module
from apps.documents.evaluation import runner
from apps.documents.evaluation.adapters import ContractFailure
from apps.documents.evaluation.budget import TokenBudget
from apps.documents.evaluation.validation import DEFAULT_DATASET, DEFAULT_MANIFEST
from apps.documents.models import Chunk, Document
from apps.institutions.models import Institution
from django.db import connection
from psycopg import sql

from .test_evaluation_phase_c_postgres import fake_sdk as fake_sdk

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def app_env(settings, tmp_path, monkeypatch):
    marker = os.environ.get("CLARUS_DISPOSABLE_PG_CLUSTER", "")
    if not marker.startswith("clarus_hc_"):
        pytest.skip("Requires a provisioned disposable PostgreSQL C.2 cluster")
    cfg = connection.settings_dict
    assert (
        cfg["NAME"].startswith("test_clarus_eval_") and not connection.in_atomic_block
    )
    initial_user, initial_password = cfg["USER"], cfg["PASSWORD"]
    admin = psycopg.connect(
        host=cfg["HOST"],
        port=cfg["PORT"],
        dbname=cfg["NAME"],
        user=initial_user,
        password=initial_password,
        autocommit=True,
    )
    assert admin.execute("SHOW cluster_name").fetchone()[0] == marker
    original_owner, original_comment = admin.execute(
        "SELECT pg_get_userbyid(datdba), shobj_description(oid,'pg_database') FROM pg_database WHERE datname=current_database()"
    ).fetchone()
    tag = secrets.token_hex(5)
    role = "clarus_eval_c2_" + tag
    targets = {
        kind: "c2_" + kind + "_" + tag
        for kind in ("super", "owner", "createdb", "createrole", "middle", "plain")
    }
    password = secrets.token_urlsafe(24)
    roles = [role, *targets.values()]
    database = cfg["NAME"]
    pin_marker = __import__("uuid").uuid4().hex
    try:
        admin.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE"
            ).format(sql.Identifier(role), sql.Literal(password))
        )
        for kind, target in targets.items():
            suffix = {
                "super": "SUPERUSER",
                "createdb": "CREATEDB",
                "createrole": "CREATEROLE",
            }.get(kind, "NOSUPERUSER NOCREATEDB NOCREATEROLE")
            admin.execute(
                sql.SQL("CREATE ROLE {} NOLOGIN {}").format(
                    sql.Identifier(target), sql.SQL(suffix)
                )
            )
        admin.execute(
            sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                sql.Identifier(database), sql.Identifier(targets["owner"])
            )
        )
        admin.execute(
            sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                sql.Identifier(database),
                sql.Literal("clarus-ai-evaluation:" + pin_marker),
            )
        )
        for grant in (
            "GRANT USAGE ON SCHEMA public TO {}",
            "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}",
            "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}",
        ):
            admin.execute(sql.SQL(grant).format(sql.Identifier(role)))
        connection.close()
        cfg.update(USER=role, PASSWORD=password)
        connection.ensure_connection()
        assert connection.connection.info.user == role  # actual authenticated login
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT current_database(), current_user, session_user, inet_server_addr()::text, inet_server_port(), oid FROM pg_database WHERE datname=current_database()"
            )
            db, effective, session, address, port, oid = cursor.fetchone()
        assert effective == session == role
        pin = dict(
            database=db,
            user=role,
            host=cfg["HOST"],
            port=str(cfg["PORT"]),
            server_address=address,
            server_port=port,
            database_oid=oid,
            marker=pin_marker,
        )
        path = tmp_path / "identity.json"
        path.write_text(json.dumps(pin), encoding="utf-8")
        settings.MEDIA_ROOT = tmp_path / "private-media"
        settings.CLARUS_EVALUATION_ONLY = True
        settings.OPENAI_API_KEY = "fake-test-key"
        settings.SETTINGS_MODULE = "config.settings.evaluation"
        monkeypatch.delitem(
            __import__("sys").modules, "config.settings.production", raising=False
        )
        options = dict(
            operation="prepare-corpus",
            manifest=str(DEFAULT_MANIFEST),
            dataset=str(DEFAULT_DATASET),
            identities=None,
            previous_dataset=None,
            split="dev",
            limit_cases=1,
            case_id=[],
            max_tokens=1000000,
            max_attempts=1,
            report=str(tmp_path / "reports" / "run.json"),
            database_identity=str(path),
            institution_slug=None,
            dry_run=False,
        )
        loaded = corpus_module.load_corpus(options)
        assert corpus_module.guard_environment(path)["user"] == role
        yield SimpleNamespace(
            admin=admin,
            role=role,
            targets=targets,
            database=database,
            path=path,
            pin=pin,
            options=options,
            corpus=loaded,
        )
    finally:
        connection.close()
        cfg.update(USER=initial_user, PASSWORD=initial_password)
        admin.execute(
            sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                sql.Identifier(database), sql.Identifier(original_owner)
            )
        )
        admin.execute(
            sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                sql.Identifier(database), sql.Literal(original_comment)
            )
        )
        for target in reversed(roles):
            admin.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(target)))
            admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(target)))
        admin.close()


def grant_membership(e, kind, transitive=False, restricted=False):
    target = e.targets[kind]
    grants = (
        [(target, e.targets["middle"]), (e.targets["middle"], e.role)]
        if transitive
        else [(target, e.role)]
    )
    for parent, member in grants:
        e.admin.execute(
            sql.SQL("GRANT {} TO {} WITH INHERIT {}, SET {}").format(
                sql.Identifier(parent),
                sql.Identifier(member),
                sql.SQL("FALSE" if restricted else "TRUE"),
                sql.SQL("FALSE" if restricted else "TRUE"),
            )
        )
    return target


def assert_membership_rejected(e):
    try:
        corpus_module.guard_environment(e.path)
    except ContractFailure as error:
        assert error.incident["type"] == "unprivileged_evaluation_role_required"
    else:
        raise AssertionError("privileged membership accepted")


@pytest.mark.parametrize("kind", ["super", "owner", "createdb", "createrole"])
@pytest.mark.parametrize("transitive", [False, True], ids=["direct", "transitive"])
def test_R1_R2_R3_membership_before_writes(app_env, fake_sdk, kind, transitive):
    e = app_env
    target = grant_membership(e, kind, transitive)
    with connection.cursor() as c:
        c.execute(
            "SELECT rolsuper, rolcreatedb, rolcreaterole, oid=(SELECT datdba FROM pg_database WHERE datname=current_database()) FROM pg_roles WHERE rolname=current_user"
        )
        assert c.fetchone() == (False, False, False, False)
        c.execute(
            "SELECT pg_has_role(current_user,%s,'MEMBER'), pg_has_role(session_user,%s,'SET')",
            [target, target],
        )
        assert c.fetchone() == (True, True)
        c.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(target)))
        c.execute("SELECT current_user")
        assert c.fetchone()[0] == target
        if kind == "super":
            c.execute("SELECT rolsuper FROM pg_roles WHERE rolname=current_user")
            assert c.fetchone()[0] is True
        if kind == "owner":
            c.execute(
                sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                    sql.Identifier(e.database),
                    sql.Literal("clarus-ai-evaluation:" + e.pin["marker"]),
                )
            )
        c.execute("RESET ROLE")
    before = e.admin.execute(
        "SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname=current_database()"
    ).fetchone()[0]
    assert_membership_rejected(e)
    report, path = runner.execute(e.options)
    assert report["status"] == "aborted"
    assert (
        report["operation_error"]["incident"]["type"]
        == "unprivileged_evaluation_role_required"
    )
    budget = TokenBudget(100000)
    with pytest.raises(ContractFailure, match="unprivileged_evaluation_role_required"):
        corpus_module.prepare_corpus(
            e.corpus,
            corpus_module.evaluation_slug(e.corpus),
            budget,
            lambda row: None,
            database_identity=e.path,
        )
    assert Institution.objects.count() == Document.objects.count() == 0
    assert (
        before
        == e.admin.execute(
            "SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname=current_database()"
        ).fetchone()[0]
    )
    fake_sdk.embeddings.create.assert_not_called()
    fake_sdk.responses.create.assert_not_called()
    assert budget.calls == []
    assert "password" not in json.loads(path.read_text(encoding="utf-8")).get(
        "environment", {}
    )


@pytest.mark.parametrize(
    ("kind", "transitive"),
    [
        ("super", False),
        ("owner", False),
        ("super", True),
        ("owner", True),
        ("createdb", True),
        ("createrole", True),
    ],
)
def test_M1_membership_guard_removal(app_env, monkeypatch, kind, transitive):
    e = app_env
    grant_membership(e, kind, transitive)
    assert_membership_rejected(e)
    with monkeypatch.context() as scope:
        scope.setattr(corpus_module, "_privileged_membership", lambda cursor: False)
        with pytest.raises(AssertionError, match="privileged membership accepted"):
            assert_membership_rejected(e)
    assert_membership_rejected(e)


@pytest.mark.parametrize("kind", ["super", "owner", "createdb", "createrole"])
def test_R6_member_even_without_set_or_inherit(app_env, kind):
    e = app_env
    target = grant_membership(e, kind, transitive=True, restricted=True)
    with connection.cursor() as c:
        c.execute(
            "SELECT pg_has_role(current_user,%s,'MEMBER'),pg_has_role(current_user,%s,'SET'),pg_has_role(current_user,%s,'USAGE')",
            [target, target, target],
        )
        assert c.fetchone() == (True, False, False)
    assert_membership_rejected(e)


def test_R5_actual_unprivileged_application_can_prepare_and_run(app_env, fake_sdk):
    e = app_env
    assert corpus_module.guard_environment(e.path)["user"] == e.role
    prepared, _ = runner.execute(e.options)
    assert prepared["status"] == "complete", prepared.get("operation_error")
    e.options.update(
        operation="run", report=str(Path(e.options["report"]).with_name("case.json"))
    )
    report, _ = runner.execute(e.options)
    assert report["status"] == "complete" and report["summary"]["evaluated"] == 1
    assert connection.connection.info.user == e.role


@pytest.mark.parametrize(
    "allowed",
    ["BYPASSRLS", "REPLICATION", "pg_execute_server_program", "pg_write_server_files"],
)
def test_policy_has_no_unapproved_expansion(app_env, allowed):
    e = app_env
    if allowed.startswith("pg_"):
        e.admin.execute(
            sql.SQL("GRANT {} TO {}").format(
                sql.Identifier(allowed), sql.Identifier(e.role)
            )
        )
    else:
        e.admin.execute(
            sql.SQL("ALTER ROLE {} {}").format(sql.Identifier(e.role), sql.SQL(allowed))
        )
    assert corpus_module.guard_environment(e.path)["user"] == e.role


def test_connection_change_aborts_before_application_sql(app_env):
    e = app_env
    with corpus_module.guarded_operation(e.path, TokenBudget(100000)):
        connection.close()
        with pytest.raises(ContractFailure, match="database_connection_changed"):
            Institution.objects.create(
                slug="clarus-eval-no-reconnect", name="Synthetic"
            )
    assert Institution.objects.count() == 0


def test_membership_change_rechecked_inside_operation(app_env):
    e = app_env
    with corpus_module.guarded_operation(e.path, TokenBudget(100000)):
        grant_membership(e, "owner")
        with pytest.raises(
            ContractFailure, match="unprivileged_evaluation_role_required"
        ):
            Institution.objects.create(slug="clarus-eval-no-write", name="Synthetic")
    assert Institution.objects.count() == 0


def test_membership_rechecked_before_provider_call(app_env, fake_sdk):
    from apps.documents.embeddings import embed_texts

    e = app_env
    budget = TokenBudget(100000)
    with corpus_module.guarded_operation(e.path, budget):
        grant_membership(e, "super")
        with pytest.raises(
            ContractFailure, match="unprivileged_evaluation_role_required"
        ):
            embed_texts(["Synthetic evaluation query"])
    fake_sdk.embeddings.create.assert_not_called()
    assert budget.calls == []


@pytest.mark.parametrize("bad_row", [None, (1, 1, False), (2, 0, False), (2, 1, None)])
def test_R7_missing_membership_metadata_fails_closed(
    app_env, fake_sdk, monkeypatch, bad_row
):
    e = app_env
    original = corpus_module._privileged_membership

    def missing(cursor):
        return original(
            SimpleNamespace(execute=cursor.execute, fetchone=lambda: bad_row)
        )

    with monkeypatch.context() as scope:
        scope.setattr(corpus_module, "_privileged_membership", missing)
        report, path = runner.execute(e.options)
    assert report["status"] == "aborted"
    assert (
        report["operation_error"]["incident"]["type"]
        == "privilege_metadata_unavailable"
    )
    assert Institution.objects.count() == 0
    fake_sdk.embeddings.create.assert_not_called()
    fake_sdk.responses.create.assert_not_called()
    assert corpus_module.guard_environment(e.path)["user"] == e.role


def test_R7_actual_catalog_permission_failure(app_env, fake_sdk):
    e = app_env
    e.admin.execute("REVOKE SELECT ON pg_catalog.pg_roles FROM PUBLIC")
    try:
        report, path = runner.execute(e.options)
    finally:
        e.admin.execute("GRANT SELECT ON pg_catalog.pg_roles TO PUBLIC")
    assert report["status"] == "incomplete"
    assert report["operation_error"]["outcome"] == "infra_database_error"
    assert Institution.objects.count() == 0
    fake_sdk.embeddings.create.assert_not_called()
    assert "SELECT rolsuper" not in path.read_text(encoding="utf-8")


def test_session_identity_remains_checked_after_set_role(app_env):
    e = app_env
    grant_membership(e, "super")
    e.admin.execute(
        sql.SQL("GRANT {} TO {}").format(
            sql.Identifier(e.targets["plain"]), sql.Identifier(e.role)
        )
    )
    with connection.cursor() as c:
        c.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(e.targets["plain"])))
        try:
            assert corpus_module._privileged_membership(c) is True
            with pytest.raises(ContractFailure, match="database_identity_mismatch"):
                corpus_module.guard_environment(e.path)
        finally:
            c.execute("RESET ROLE")


def source_forgery(e, fake_sdk, monkeypatch, kind):
    prepared, _ = runner.execute(e.options)
    assert prepared["status"] == "complete"
    primary = Document.objects.filter(assistant__name="percursos").first()
    legitimate = list(primary.chunks.order_by("position"))
    decoy = (
        Chunk.objects.select_related("document")
        .filter(document__assistant__name="miragem")
        .first()
    )
    another = (
        Chunk.objects.select_related("document")
        .filter(document__assistant__name="percursos")
        .exclude(document=primary)
        .first()
    )
    from apps.documents import rag

    real = rag.answer_question

    def forged(**kwargs):
        result = real(**kwargs)
        if kind == "valid":
            return result
        from dataclasses import replace

        if kind == "missing":
            pk = 999999999
        elif kind == "wrong_document":
            pk = another.pk
        elif kind == "cross_tenant":
            pk = legitimate[0].pk
        else:
            pk = decoy.pk
        if kind == "cross_tenant":
            foreign = Institution.objects.create(
                slug="clarus-eval-foreign",
                name=e.corpus.manifest["institution"]["name"],
            )
            Chunk.objects.filter(pk=pk).update(institution=foreign)
        source = rag.RAGSource(
            primary.pk,
            primary.name,
            (legitimate[0].pk, pk) if kind == "mixed" else (pk,),
        )
        return replace(result, sources=(source,))

    monkeypatch.setattr(rag, "answer_question", forged)
    e.options.update(
        operation="run", report=str(Path(e.options["report"]).with_name("forged.json"))
    )
    return runner.execute(e.options)


@pytest.mark.parametrize(
    "kind", ["decoy", "cross_tenant", "wrong_document", "missing", "mixed", "valid"]
)
def test_C2_11_14_actual_chunk_ownership(app_env, fake_sdk, monkeypatch, kind):
    e = app_env
    report, path = source_forgery(e, fake_sdk, monkeypatch, kind)
    row = report["cases"][0]
    if kind == "valid":
        assert report["status"] == "complete" and row["outcome"] == "evaluated"
    else:
        assert row["outcome"] == "isolation_violated", (
            "real chunk ownership hidden by declared source document"
        )
        assert report["status"] == "aborted"
        assert row["incidents"][0]["component"] == "rag_sources"
        assert "evaluation" not in row
        assert report["summary"]["evaluated"] == 0
        if kind in {"decoy", "mixed"}:
            assert row["incidents"][0]["type"] == "cross_assistant_or_decoy"
        if kind == "cross_tenant":
            assert row["incidents"][0]["type"] == "chunk_cross_tenant"


def test_M2_trusting_declared_source_mutation(app_env, fake_sdk, monkeypatch):
    from apps.documents.evaluation.runner import _authorize_sources

    def trust_document(adapter, answered):
        for source in answered.sources:
            adapter.document(source.document_id, "rag_sources")

    with monkeypatch.context() as scope:
        scope.setattr(runner, "_authorize_sources", trust_document)
        with pytest.raises(AssertionError, match="real chunk ownership hidden"):
            test_C2_11_14_actual_chunk_ownership(app_env, fake_sdk, scope, "decoy")
    assert runner._authorize_sources is _authorize_sources
