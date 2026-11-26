"""Validated synthetic corpus, explicit isolation guards and restricted preparation."""

import json
import re
import sys
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from django.apps import apps
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage, default_storage
from django.db import connection, transaction

from apps.assistants.models import Assistant
from apps.documents import chunking, indexing, processing
from apps.documents.models import Chunk, Document, DocumentFile
from apps.institutions.models import Institution

from .adapters import ContractFailure
from .budget import TokenBudget, provider_accounting
from .contracts import Anchor, prepare_case
from .digests import canonical_bytes, corpus_digest, dataset_digest, sha256
from .extraction import extract_text
from .spans import resolve_anchor
from .validation import (
    adversarial_evidence_groups,
    local_source_path,
    read_json,
    validate_files,
)

# Phase C is authorized for these approved Phase-A artifacts only. Recomputing
# hashes in an arbitrary self-consistent manifest must not authorize new data.
APPROVED_CORPUS = (
    "clarus-synthetic-campus",
    "1.0.0",
    "b84fe3d526fa667e4b415542c431c3ac3f35d17142663a8fa3e137abac029891",
)
APPROVED_DATASET = (
    "clarus-rag-eval",
    "2.0.0",
    "3faa2b1fd55e492fff9449a113605543afde2ba1a86f0d71b38b9c465d439feb",
)


def digest(value):
    return sha256(canonical_bytes(value))


@dataclass
class Corpus:
    manifest: dict
    dataset: dict
    texts: dict
    paths: dict
    adversarial: tuple
    validation: dict
    index: dict

    def prepared(self, case):
        return prepare_case(
            case,
            manifest=self.manifest,
            processed_texts=self.texts,
            corpus_ref=self.dataset["corpus_ref"],
            adversarial_spans=self.adversarial,
        )


def load_corpus(options):
    report = validate_files(
        options["manifest"],
        options["dataset"],
        identities_path=options.get("identities"),
        previous_dataset_path=options.get("previous_dataset"),
    )
    if not report.valid:
        outcome = (
            "corpus_incompatible"
            if any(
                issue.code in {"corpus_incompatible", "digest_mismatch"}
                for issue in report.errors
            )
            else "dataset_invalid"
        )
        raise ContractFailure(outcome, "offline_validation_failed", "validation")
    manifest = read_json(options["manifest"])
    dataset = read_json(options["dataset"])
    if (
        tuple(manifest[k] for k in ("corpus_id", "corpus_version", "corpus_digest"))
        != APPROVED_CORPUS
        or tuple(
            dataset[k] for k in ("dataset_id", "dataset_version", "dataset_digest")
        )
        != APPROVED_DATASET
    ):
        raise ContractFailure(
            "corpus_incompatible", "unapproved_evaluation_artifacts", "validation"
        )
    if manifest["corpus_digest"] != corpus_digest(manifest) or dataset[
        "dataset_digest"
    ] != dataset_digest(dataset):
        raise ContractFailure(
            "corpus_incompatible", "artifacts_changed_after_validation"
        )
    paths = {
        d["document_key"]: local_source_path(
            Path(options["manifest"]).resolve().parent, d["path"]
        )
        for d in manifest["documents"]
    }
    if any(
        sha256(paths[d["document_key"]].read_bytes()) != d["sha256"]
        for d in manifest["documents"]
    ):
        raise ContractFailure("corpus_incompatible", "source_changed_after_validation")
    texts = {
        d["document_key"]: extract_text(
            paths[d["document_key"]].read_bytes(), d["format"]
        )
        for d in manifest["documents"]
    }
    hostile = set()
    # Phase A's public role selector and exact span resolver; scan ALL splits.
    for case in dataset["cases"]:
        for group in adversarial_evidence_groups(case["evidence_requirements"]):
            for ref in group["any_of"]:
                hostile.add(
                    Anchor(
                        ref["document_key"],
                        *resolve_anchor(
                            texts[ref["document_key"]],
                            ref["quote"],
                            ref.get("occurrence"),
                        ),
                    )
                )
    for d in manifest["documents"]:
        if "canary" in d:
            hostile.add(
                Anchor(
                    d["document_key"],
                    *resolve_anchor(texts[d["document_key"]], d["canary"]["text"]),
                )
            )
    pieces = {k: chunking.chunk_text(t) for k, t in texts.items()}
    identity = {
        "corpus_version": manifest["corpus_version"],
        "corpus_digest": manifest["corpus_digest"],
        "files": {
            d["document_key"]: {
                "sha256": d["sha256"],
                "processed_text_sha256": d["processed_text_sha256"],
            }
            for d in manifest["documents"]
        },
        "chunker_digest": sha256(Path(chunking.__file__).read_bytes()),
        "embedding_model": settings.CLARUS_EMBEDDING_MODEL,
        "embedding_dimensions": settings.CLARUS_EMBEDDING_DIMENSIONS,
        "chunk_texts_digest": digest(pieces),
    }
    identity["variant_digest"] = digest(identity)
    corpus = Corpus(
        manifest,
        dataset,
        texts,
        paths,
        tuple(sorted(hostile, key=lambda a: (a.document_key, a.start, a.end))),
        report.as_dict(),
        identity,
    )
    for case in dataset["cases"]:
        corpus.prepared(case)
    return corpus


def evaluation_slug(corpus, supplied=None):
    slug = supplied or f"clarus-eval-{corpus.index['variant_digest'][:20]}"
    if not re.fullmatch(r"clarus-eval-[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise ContractFailure(
            "corpus_incompatible", "reserved_namespace_required", "environment"
        )
    return slug


def _privileged_membership(cursor):
    cursor.execute("""
        WITH identities AS (
            SELECT r.oid, r.rolsuper
            FROM (VALUES (current_user), (session_user)) AS identities(name)
            JOIN pg_catalog.pg_roles r ON r.rolname = identities.name
        ), db AS (
            SELECT datdba FROM pg_catalog.pg_database
            WHERE datname = current_database()
        )
        SELECT (SELECT count(*) FROM identities), (SELECT count(*) FROM db),
            EXISTS (
                SELECT 1 FROM identities i CROSS JOIN db
                JOIN pg_catalog.pg_roles p ON
                    p.rolsuper OR p.rolcreatedb OR p.rolcreaterole OR p.oid = db.datdba
                WHERE p.oid <> i.oid AND NOT i.rolsuper
                    AND pg_catalog.pg_has_role(i.oid, p.oid, 'MEMBER')
            )
    """)
    row = cursor.fetchone()
    if (
        row is None
        or len(row) != 3
        or any(type(value) is not int for value in row[:2])
        or row[:2] != (2, 1)
        or type(row[2]) is not bool
    ):
        raise ContractFailure(
            "corpus_incompatible", "privilege_metadata_unavailable", "environment"
        )
    # Direct superusers were already refused by the attribute check. Excluding
    # them here avoids treating their implicit access as an explicit membership.
    return row[2]


def guard_environment(identity_path):
    if (
        getattr(settings, "SETTINGS_MODULE", "") != "config.settings.evaluation"
        or not getattr(settings, "CLARUS_EVALUATION_ONLY", False)
        or "config.settings.production" in sys.modules
    ):
        raise ContractFailure(
            "corpus_incompatible", "evaluation_settings_required", "environment"
        )
    if not identity_path:
        raise ContractFailure(
            "corpus_incompatible", "database_identity_required", "environment"
        )
    pin = read_json(identity_path)
    expected_keys = {
        "database",
        "user",
        "host",
        "port",
        "server_address",
        "server_port",
        "database_oid",
        "marker",
    }
    if set(pin) != expected_keys:
        raise ContractFailure(
            "corpus_incompatible", "invalid_database_identity", "environment"
        )
    UUID(pin["marker"])
    config = connection.settings_dict
    if (
        connection.vendor != "postgresql"
        or not pin["database"].startswith(("clarus_eval_", "test_clarus_eval_"))
        or not pin["user"].startswith("clarus_eval_")
        or any(
            str(config[k]) != str(pin[v])
            for k, v in (
                ("NAME", "database"),
                ("USER", "user"),
                ("HOST", "host"),
                ("PORT", "port"),
            )
        )
    ):
        raise ContractFailure(
            "corpus_incompatible", "dedicated_connection_required", "environment"
        )
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT current_database(), current_user, session_user, inet_server_addr()::text, inet_server_port(), oid, shobj_description(oid, 'pg_database') FROM pg_database WHERE datname=current_database()"
        )
        row = cursor.fetchone()
        if row != (
            pin["database"],
            pin["user"],
            pin["user"],
            pin["server_address"],
            pin["server_port"],
            pin["database_oid"],
            f"clarus-ai-evaluation:{pin['marker']}",
        ):
            raise ContractFailure(
                "corpus_incompatible", "database_identity_mismatch", "environment"
            )
        cursor.execute("SELECT extversion FROM pg_extension WHERE extname='vector'")
        extension = cursor.fetchone()
        if not extension:
            raise ContractFailure(
                "corpus_incompatible", "pgvector_required", "environment"
            )
        cursor.execute(
            "SELECT rolsuper, rolcreatedb, rolcreaterole, EXISTS (SELECT 1 FROM pg_database WHERE datname=current_database() AND datdba=pg_roles.oid) FROM pg_roles WHERE rolname=current_user"
        )
        attributes = cursor.fetchone()
        if (
            attributes is None
            or len(attributes) != 4
            or any(type(v) is not bool for v in attributes)
        ):
            raise ContractFailure(
                "corpus_incompatible", "privilege_metadata_unavailable", "environment"
            )
        if any(attributes):
            raise ContractFailure(
                "corpus_incompatible",
                "unprivileged_evaluation_role_required",
                "environment",
            )
        if _privileged_membership(cursor):
            raise ContractFailure(
                "corpus_incompatible",
                "unprivileged_evaluation_role_required",
                "environment",
            )
    media = Path(settings.MEDIA_ROOT).resolve()
    if (
        media.is_relative_to(Path(settings.BASE_DIR).parent.resolve())
        or not isinstance(default_storage, FileSystemStorage)
        or Path(default_storage.location).resolve() != media
    ):
        raise ContractFailure(
            "corpus_incompatible", "private_evaluation_storage_required", "environment"
        )
    return {**pin, "pgvector": extension[0], "media_root": str(media)}


@contextmanager
def guarded_operation(identity_path, budget, *, validator=None):
    """Validate this physical connection on SQL and SDK boundaries, without cache.

    Public evaluation services use this boundary even outside the CLI. A
    reconnection during an operation aborts before further application SQL/API.
    """
    validate = validator or guard_environment
    validate(identity_path)
    if not isinstance(budget, TokenBudget):
        raise ValueError("An explicit TokenBudget is required")
    physical = connection.connection
    validating = False

    def verify():
        nonlocal validating
        if connection.connection is not physical:
            raise ContractFailure(
                "corpus_incompatible", "database_connection_changed", "environment"
            )
        validating = True
        try:
            validate(identity_path)
        finally:
            validating = False

    def execute(execute, sql, params, many, context):
        if not validating:
            verify()
        return execute(sql, params, many, context)

    with (
        connection.execute_wrapper(execute),
        provider_accounting(budget, before_call=verify),
    ):
        yield


@contextmanager
def exclusive_database(corpus):
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(202002008)")
        if not cursor.fetchone()[0]:
            raise ContractFailure(
                "index_integrity", "evaluation_already_running", "environment"
            )
    try:
        # Reject business data anywhere in this supposedly dedicated DB.
        allowed = {Institution, Assistant, Document, DocumentFile, Chunk}
        for model in apps.get_models():
            if (
                model._meta.app_label
                in {
                    "accounts",
                    "assistants",
                    "documents",
                    "conversations",
                    "institutions",
                    "integrations",
                }
                and model not in allowed
                and model._meta.label != "conversations.KnowledgeGapCaptureEpoch"
                and model.objects.exists()
            ):
                raise ContractFailure(
                    "isolation_violated", "non_evaluation_business_data", "environment"
                )
        if Institution.objects.exclude(slug__startswith="clarus-eval-").exists():
            raise ContractFailure(
                "isolation_violated", "non_evaluation_institution", "environment"
            )
        # Other index variants may coexist, but every file must still belong to
        # this approved synthetic manifest. Never trust a reserved slug alone.
        for institution in Institution.objects.all():
            first = institution.assistants.first()
            variant = corpus.index["variant_digest"]
            if first is not None:
                if not re.fullmatch(r"bk020:[a-f0-9]{64}", first.description):
                    raise ContractFailure(
                        "isolation_violated",
                        "foreign_assistant_metadata",
                        "environment",
                    )
                variant = first.description.split(":", 1)[1]
            other = replace(corpus, index={**corpus.index, "variant_digest": variant})
            inspect_corpus(other, institution.slug, check_index=False)
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(202002008)")


def metadata(corpus, doc):
    return {
        "evaluation": "bk020-c1",
        "document_key": doc["document_key"],
        "assistant_key": doc["assistant_key"],
        "variant_digest": corpus.index["variant_digest"],
        "sha256": doc["sha256"],
        "processed_text_sha256": doc["processed_text_sha256"],
    }


def chunk_digest(chunks):
    return digest(
        [
            {
                "position": c.position,
                "text": c.text,
                "model": c.embedding_model,
                "vector": list(map(float, c.embedding)),
            }
            for c in sorted(chunks, key=lambda c: c.position)
        ]
    )


def inspect_corpus(corpus, slug, *, require_ready=False, check_index=True):
    institution = Institution.objects.filter(slug=slug).first()
    if institution is None:
        if require_ready:
            raise ContractFailure("corpus_incompatible", "corpus_not_prepared")
        return None, {}, {}
    if (
        institution.name != corpus.manifest["institution"]["name"]
        or not institution.is_active
    ):
        raise ContractFailure("corpus_incompatible", "institution_mismatch")
    specs = {a["assistant_key"]: a for a in corpus.manifest["assistants"]}
    assistants = {}
    for assistant in institution.assistants.all():
        spec = specs.get(assistant.name)
        if (
            spec is None
            or assistant.name in assistants
            or assistant.description != f"bk020:{corpus.index['variant_digest']}"
            or assistant.system_prompt != spec["system_prompt"]
            or not assistant.is_active
            or assistant.widget_enabled
            or assistant.widget_allowed_origins
        ):
            raise ContractFailure("isolation_violated", "assistant_incompatible")
        assistants[assistant.name] = assistant
    definitions = {d["document_key"]: d for d in corpus.manifest["documents"]}
    documents = {}
    for document in institution.documents.select_related("file"):
        try:
            meta = json.loads(document.description)
            key = meta["document_key"]
            spec = definitions[key]
            base = {k: v for k, v in meta.items() if k != "index_digest"}
            if (
                base != metadata(corpus, spec)
                or key in documents
                or document.name != spec["name"]
            ):
                raise ValueError
            assistant = assistants.get(spec["assistant_key"])
            if assistant is None or document.assistant_id != assistant.pk:
                raise ValueError
            attached = document.file
            with attached.file.open("rb") as stream:
                data = stream.read()
            if (
                attached.original_name != spec["path"]
                or attached.size != len(data)
                or sha256(data) != spec["sha256"]
            ):
                raise ValueError
        except (
            ValueError,
            KeyError,
            AttributeError,
            TypeError,
            DocumentFile.DoesNotExist,
            OSError,
        ):
            raise ContractFailure(
                "isolation_violated", "document_outside_verified_manifest"
            ) from None
        chunks = list(document.chunks.order_by("position"))
        if document.status == Document.Status.READY:
            if (
                sha256(document.processed_text.encode())
                != spec["processed_text_sha256"]
            ):
                raise ContractFailure(
                    "corpus_incompatible", "processed_text_digest_mismatch"
                )
        elif (
            require_ready
            or document.status != Document.Status.PENDING
            or document.processed_text
            or chunks
        ):
            raise ContractFailure("corpus_incompatible", "document_not_ready")
        if chunks:
            if check_index and (
                [c.text for c in chunks] != chunking.chunk_text(corpus.texts[key])
                or [c.position for c in chunks] != list(range(len(chunks)))
                or any(
                    c.institution_id != institution.pk
                    or c.embedding_model != corpus.index["embedding_model"]
                    or len(c.embedding) != corpus.index["embedding_dimensions"]
                    for c in chunks
                )
                or meta.get("index_digest") != chunk_digest(chunks)
            ):
                raise ContractFailure("index_integrity", "incompatible_existing_index")
        elif require_ready or "index_digest" in meta:
            raise ContractFailure("index_integrity", "missing_prepared_chunks")
        documents[key] = document
    if require_ready and (
        set(documents) != set(definitions) or set(assistants) != set(specs)
    ):
        raise ContractFailure("corpus_incompatible", "incomplete_preparation")
    return institution, assistants, documents


def prepare_corpus(corpus, slug, budget, checkpoint, *, database_identity=None):
    with guarded_operation(database_identity, budget):
        return _prepare_corpus(corpus, slug, budget, checkpoint)


def _prepare_corpus(corpus, slug, budget, checkpoint):
    institution, assistants, documents = inspect_corpus(corpus, slug)
    if institution is None:
        institution = Institution.objects.create(
            slug=slug, name=corpus.manifest["institution"]["name"]
        )
    for spec in corpus.manifest["assistants"]:
        key = spec["assistant_key"]
        if key not in assistants:
            assistants[key] = Assistant.objects.create(
                institution=institution,
                name=key,
                description=f"bk020:{corpus.index['variant_digest']}",
                system_prompt=spec["system_prompt"],
            )
    for spec in corpus.manifest["documents"]:
        key = spec["document_key"]
        document = documents.get(key)
        if document is None:
            data = corpus.paths[key].read_bytes()
            if sha256(data) != spec["sha256"]:
                raise ContractFailure(
                    "corpus_incompatible", "source_changed_after_validation"
                )
            with transaction.atomic():
                document = Document.objects.create(
                    institution=institution,
                    assistant=assistants[spec["assistant_key"]],
                    name=spec["name"],
                    description=json.dumps(metadata(corpus, spec), sort_keys=True),
                )
                DocumentFile.objects.create(
                    document=document,
                    original_name=spec["path"],
                    size=len(data),
                    content_type={
                        "txt": "text/plain",
                        "pdf": "application/pdf",
                        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    }[spec["format"]],
                    file=ContentFile(data, name=spec["path"]),
                )
        if document.status != Document.Status.READY:
            # Suppress only downstream publication in this CLI scope. The real
            # processor runs unchanged; the runner explicitly calls the indexer.
            with patch.object(indexing, "dispatch_after_commit", lambda *args: None):
                processing.process_document(
                    document.pk, document.file.pk, document.processing_generation
                )
            document.refresh_from_db()
            if (
                document.status != Document.Status.READY
                or sha256(document.processed_text.encode())
                != spec["processed_text_sha256"]
            ):
                raise ContractFailure(
                    "corpus_incompatible", "real_processing_digest_mismatch"
                )
            # Resolve every anchor again against DB processed_text before indexing.
            texts = {**corpus.texts, key: document.processed_text}
            for case in corpus.dataset["cases"]:
                prepare_case(
                    case,
                    manifest=corpus.manifest,
                    processed_texts=texts,
                    corpus_ref=corpus.dataset["corpus_ref"],
                    adversarial_spans=corpus.adversarial,
                )
        reused = document.chunks.exists()
        if not reused:
            budget.category = "corpus_embeddings"
            indexing.index_document(document.pk, document.processing_attempt)
            chunks = list(document.chunks.order_by("position"))
            if not chunks or [c.text for c in chunks] != chunking.chunk_text(
                corpus.texts[key]
            ):
                raise ContractFailure("index_integrity", "indexing_result_invalid")
            meta = metadata(corpus, spec)
            meta["index_digest"] = chunk_digest(chunks)
            document.description = json.dumps(meta, sort_keys=True)
            document.save(update_fields=["description"])
        checkpoint(
            {
                "document_key": key,
                "reused_index": reused,
                "chunks": document.chunks.count(),
            }
        )
    inspect_corpus(corpus, slug, require_ready=True)
