"""P2 mutation recipes used by the existing disposable-copy mutation runner."""

P2_SCENARIOS = [
    (
        "M-P2-01",
        "apps/documents/tasks.py",
        [("autoretry_for=(TransientEmbeddingError,)", "autoretry_for=()")],
        "test_systemic_retry.py::test_S40_real_retry_then_success",
        "RETRY_NOT_EXECUTED",
    ),
    (
        "M-P2-02",
        "apps/documents/indexing.py",
        [
            (
                "                vectors = embed_texts(pieces)",
                """                Chunk.objects.create(
                    document_id=document_id, institution_id=snapshot["institution_id"],
                    position=0, text=pieces[0], embedding=[0.0]*1536,
                    embedding_model=settings.CLARUS_EMBEDDING_MODEL)
                vectors = embed_texts(pieces)""",
            )
        ],
        "test_systemic_provider_failures.py::test_S32_permanent_worker_embedding_failure_reindex",
        "PARTIAL_INDEX_AFTER_FAILURE",
    ),
    (
        "M-P2-03",
        "apps/documents/processing.py",
        [
            (
                "            or document.status\n            not in (Document.Status.PENDING, Document.Status.PROCESSING)",
                "",
            )
        ],
        "test_systemic_retry.py::test_S41_duplicate_processing_and_index_delivery",
        "DUPLICATE_PROCESSING_NOT_FENCED",
    ),
    (
        "M-P2-04",
        "apps/documents/indexing.py",
        [
            (
                "institution_id=document.institution_id,",
                'institution_id=Document.objects.exclude(institution_id=document.institution_id).values_list("institution_id", flat=True).first(),',
            )
        ],
        "test_systemic_concurrency.py::test_S04_simultaneous_tenants",
        "CHUNK_INSTITUTION_MISMATCH",
    ),
    (
        "M-P2-05",
        "apps/documents/indexing.py",
        [
            ("import logging", "import logging\nfrom contextlib import nullcontext"),
            (
                '            with stages.stage("index_write"):\n                with transaction.atomic():',
                '            with stages.stage("index_write"):\n                with nullcontext():',
            ),
            (
                'current.select_for_update().only("pk", "institution_id").first()',
                'current.only("pk", "institution_id").first()',
            ),
        ],
        "test_systemic_concurrency.py::test_S16_retrieval_during_atomic_swap",
        "PARTIAL_SWAP_VISIBLE",
    ),
    (
        "M-P2-06",
        "apps/assistants/generation.py",
        [
            (
                '    model = getattr(settings, "CLARUS_GENERATION_MODEL", None)',
                """    from apps.documents.models import Chunk
    if not Chunk.objects.filter(document__assistant_id=assistant.pk).exists():
        raise GenerationError("generation_invalid_response")
    model = getattr(settings, "CLARUS_GENERATION_MODEL", None)""",
            )
        ],
        "test_systemic_concurrency.py::test_S17_reset_between_retrieval_and_generation",
        "SNAPSHOT_RESET_HTTP_FAILURE",
    ),
    (
        "M-P2-07",
        "apps/documents/indexing.py",
        [("                    processing_attempt=processing_attempt,", "")],
        "test_systemic_concurrency.py::test_S18_obsolete_processing_and_indexing_converge",
        "OBSOLETE_INDEX_OVERWROTE_CURRENT",
    ),
    (
        "M-P2-08",
        "apps/documents/rag.py",
        [
            (
                "    chunks = search_chunks(\n        institution_id=assistant.institution_id,\n        assistant_id=assistant.pk,\n        query=question,\n        limit=top_k,\n    )",
                """    try:
        chunks = search_chunks(
            institution_id=assistant.institution_id, assistant_id=assistant.pk,
            query=question, limit=top_k)
    except Exception:
        generate_text(assistant=assistant, input=question)
        raise""",
            )
        ],
        "test_systemic_provider_failures.py::test_S30_question_embedding_failure[timeout]",
        "GENERATION_AFTER_EMBEDDING_FAILURE",
    ),
]
