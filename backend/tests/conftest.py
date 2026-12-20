from unittest.mock import Mock

import openai
import pytest


def pytest_configure():
    import os

    from .systemic_round import guard_direct_pytest

    guard_direct_pytest(os.environ)


@pytest.fixture
def production_http_env(monkeypatch):
    from .test_deploy_runtime import STORAGE_ENV

    for key, value in STORAGE_ENV.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "clarus.example")
    monkeypatch.setenv("CLARUS_PUBLIC_BASE_URL", "https://clarus.example")


@pytest.fixture(autouse=True)
def historical_v4_properties_only(request, monkeypatch):
    """Explicit pre-F08 algorithm regressions; NEVER the runtime contract.

    Restricted to old property suites and four historical protocol scenarios.
    F08 tests exercise the unchanged runtime prohibition without this substitution.
    No runtime flag, setting, CLI option or import of this harness exists.
    """
    files = {
        "test_analytics_v4.py",
        "test_analytics_v4_concurrency.py",
        "test_analytics_privacy.py",
        "test_analytics_privacy_concurrency.py",
        "test_analytics_f01.py",
        "test_analytics_f01_concurrency.py",
        "test_analytics_f01_fallback.py",
        "test_knowledge_gaps.py",
        "test_knowledge_gap_coverage.py",
        "test_knowledge_gap_coverage_concurrency.py",
        "test_knowledge_gap_retention.py",
        "test_knowledge_gap_retention_concurrency.py",
        "test_n2_publication_security.py",
        "test_f05_legacy_readonly.py",
        "test_f05_rr_legacy.py",
    }
    historical_protocol_cases = {
        "test_B18_v4_no_reservation_no_intent",
        "test_v4_sequential_and_both_history_barriers",
        "test_D09_cohort_history_blocks_v4_without_consuming_intent",
        "test_D14_v4_missing_snapshot_unrecoverable",
    }
    if request.node.path.name not in files and not (
        request.node.path.name == "test_f07_remediation.py"
        and request.node.originalname in historical_protocol_cases
    ):
        return
    from types import FunctionType

    from apps.institutions import monthly, privacy_accounting
    from apps.institutions.management.commands import analytics_monthly
    from django.db import connection

    from . import historical_v4

    assert connection.settings_dict["NAME"].startswith("test_")
    writer = FunctionType(historical_v4.publish_month.__code__, monthly.__dict__)
    reservation = FunctionType(
        historical_v4.reserve_release.__code__, historical_v4.__dict__
    )
    monkeypatch.setattr(monthly, "publish_month", writer)
    monkeypatch.setattr(analytics_monthly, "publish_month", writer)
    monkeypatch.setattr(privacy_accounting, "reserve_release", reservation)


@pytest.fixture(autouse=True)
def isolated_media(settings, tmp_path):
    import os

    settings.MEDIA_ROOT = (
        os.environ["MEDIA_ROOT"]
        if os.environ.get("DJANGO_SETTINGS_MODULE") == "tests.systemic_settings"
        else tmp_path
    )


@pytest.fixture(autouse=True)
def forbid_real_embedding_client(monkeypatch, settings):
    import os

    if os.environ.get("DJANGO_SETTINGS_MODULE") == "tests.systemic_settings":
        from .systemic_provider import FakeOpenAI

        settings.OPENAI_API_KEY = "bk023-synthetic-only"
        monkeypatch.setattr(openai, "OpenAI", FakeOpenAI)
        return
    settings.OPENAI_API_KEY = ""

    def forbidden(*args, **kwargs):
        raise AssertionError("Real OpenAI clients are forbidden in tests; use a fake")

    monkeypatch.setattr(openai.OpenAI, "__init__", forbidden)
    monkeypatch.setattr(openai.AsyncOpenAI, "__init__", forbidden)


@pytest.fixture
def mock_index_publication(monkeypatch):
    """BK-008 tests exercise processing, with downstream publication isolated."""
    from apps.documents.tasks import index_document

    publish = Mock()
    monkeypatch.setattr(index_document, "delay", publish)
    return publish


@pytest.fixture(autouse=True)
def isolated_throttle_cache():
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def setup_widget(monkeypatch):
    from types import SimpleNamespace

    from apps.accounts.models import User
    from apps.assistants.models import Assistant
    from apps.conversations import turns
    from apps.institutions.models import Institution
    from rest_framework.test import APIClient

    institution = Institution.objects.create(name="Public", slug="public")
    assistant = Assistant.objects.create(
        institution=institution,
        name="Public Assistant",
        widget_enabled=True,
        widget_allowed_origins=["https://host.example"],
        system_prompt="SECRET PROMPT",
    )
    user = User.objects.create_user(
        "widget@example.com", institution=institution, role="admin"
    )
    rag = Mock(
        return_value=SimpleNamespace(
            answer="Grounded answer",
            sources=[
                SimpleNamespace(
                    document_id=9, document_name="<b>Manual</b>", chunk_ids=(10,)
                )
            ],
        )
    )
    monkeypatch.setattr(turns, "answer_question", rag)
    return SimpleNamespace(
        institution=institution,
        assistant=assistant,
        user=user,
        rag=rag,
        client=APIClient(),
    )


@pytest.fixture(scope="session", autouse=True)
def append_only_database_owner_teardown():
    """Django flush uses privileged TRUNCATE; permit it only during teardown.

    Triggers remain enabled throughout every test, including ordinary TRUNCATE
    assertions. This harness exercises the documented schema-owner exception.
    """
    from django.test import TransactionTestCase

    from .analytics_db_owner import owner_maintenance

    original = TransactionTestCase._fixture_teardown

    def teardown(self):
        import os

        if os.environ.get("DJANGO_SETTINGS_MODULE") == "tests.systemic_settings":
            from .systemic_guards import WORKERS
            from .systemic_support import preflight, require

            require(
                not any(w.poll() is None for w in WORKERS),
                "live worker before owner maintenance",
            )
            preflight()
        with (
            owner_maintenance(trigger="analytics_release_truncate_guard"),
            owner_maintenance(trigger="kg_integrity_truncate_guard"),
        ):
            return original(self)

    TransactionTestCase._fixture_teardown = teardown
    yield
    TransactionTestCase._fixture_teardown = original


@pytest.fixture(autouse=True)
def historical_migration_uuid_schema_owner(request, monkeypatch):
    """Old migration regressions deliberately dismantle populated test schemas.

    Explicit test-only owner bypass of F06 downgrade guard, never available to
    application code. The new F06 rollback tests exercise the real guard.
    """
    if (
        "migration" not in request.node.path.name
        and request.node.path.name
        not in {"test_f05_rr_preparation.py", "test_feedback_transactions.py"}
    ) or request.node.path.name.startswith("test_f06"):
        return
    import importlib

    from django.db import connection

    assert connection.settings_dict["NAME"].startswith("test_")
    migration = importlib.import_module(
        "apps.conversations.migrations.0017_public_uuid_contract"
    )
    monkeypatch.setattr(
        migration.Migration.operations[-1], "reverse_code", lambda apps, editor: None
    )


@pytest.fixture
def external_checkpoint(monkeypatch):
    """Isolate downstream DP tests from external I/O, NOT integrity evidence.

    The protocol suites override this fixture and exercise real validators,
    fixed bases and a separately retained simulated latest-position authority.
    No dynamic self-pin is used even in this downstream isolation fixture.
    """
    from apps.institutions import ledger_integrity, privacy_accounting

    def isolated_permit(*, institution_id, month, kind="v4", **kwargs):
        ledger_integrity.ledger_lock()
        if ledger_integrity.audit_ledger(institution_id=institution_id)["findings"]:
            raise ValueError("Local accounting integrity incomplete")
        if (
            kind == "v4"
            and privacy_accounting.reserve_release(
                institution_id=institution_id, month=month
            )
            is None
        ):
            return None
        return "downstream-isolation-only"

    monkeypatch.setattr(
        ledger_integrity, "require_publication_integrity", isolated_permit
    )
    monkeypatch.setattr(ledger_integrity, "complete_publication", lambda **kwargs: None)


@pytest.fixture
def observed_events():
    import io
    import json
    import logging

    from config.observability.formatting import JsonFormatter, SafeStderrHandler

    stream = io.StringIO()
    handler = SafeStderrHandler(stream)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger()
    logger.addHandler(handler)
    try:

        def read():
            return [json.loads(line) for line in stream.getvalue().splitlines()]

        read.handler = handler
        read.stream = stream
        yield read
    finally:
        logger.removeHandler(handler)
