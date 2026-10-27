# Documents

BK-008 introduces asynchronous processing on the [BK-007 infrastructure](jobs.md).
`apps.documents.processing` is the explicit shared internal write boundary required
by BK-005. It writes only status, processed_text, processing_error, processed_at,
processing_generation, processing_attempt and lifecycle updated_at. It never
changes Institution, Assistant, ownership,
name/description or DocumentFile ownership. Tasks and HTTP processing actions
delegate to it. Future jobs, importers, commands and processors must use this
boundary or an explicitly reviewed successor, rather than duplicate these writes.

Document is a logical knowledge-source record. DocumentFile is its physical stored
object, introduced in BK-006. BK-008 persists normalized textual content directly
on Document; BK-009 adds chunking, embeddings and internal semantic search.
Conversational RAG remains a later concern.

Every Document belongs directly to one Institution and one Assistant, both required
with PROTECT. Assistant currently defines its knowledge scope; there is no shared
KnowledgeBase abstraction. The fundamental tenant invariant is
`document.institution_id == document.assistant.institution_id`.
The API enforces it through trusted ownership assignment and tenant-scoped
Assistant choices, including browsable forms. Django Admin enforces it through
model/form validation using `Document.clean()`.

`Document.clean()` supports model/admin validation; it is not a PostgreSQL
cross-table constraint, and ORM writes do not automatically guarantee it runs.
`objects.create()`, direct `save()` without explicit validation, `QuerySet.update()`
and bulk operations must not be assumed to enforce this cross-model invariant.
Internal callers must also preserve it when changing related ownership.

BK-008 resolves the internal-writer dependency through a focused processing module,
not a generic service/repository framework. Its restricted write set preserves
the Institution/Assistant invariant by never altering either relationship.

Members may read; institutional admins may create, patch and hard-delete within
an active Institution. Ownership comes from `request.user.institution` and is
immutable through the API and after creation in Admin. Moving a Document between
Assistants in the same Institution is allowed. Inactive Assistants may still
receive and retain Documents. Names may repeat within and across tenants/scopes.

Lifecycle vocabulary is pending, processing, ready and failed, with a database
CHECK restricting those values. Status is read-only in the API and Admin. Only
trusted processing-boundary code may change it. All API-created Documents start
pending; creation and upload do not mean ready.

Document hard deletion remains permitted. Deleting a DocumentFile preserves its
Document; deleting a Document cascades its DocumentFile metadata and schedules
blob removal after database commit. Documents protect their Assistant from
deletion; its API returns 409 while protected references remain.

## Physical file contract (BK-006)

A Document has zero or one DocumentFile through a required OneToOne relationship.
DocumentFile stores only the storage-backed FileField, sanitized original basename,
canonical content type, positive byte size, creation timestamp and primary key.
The storage key is `documents/<random UUID>.<normalized extension>`; it contains
no original stem, tenant, Assistant or Document name.

The singleton endpoint `/api/documents/{id}/file/` uses the existing scoped
DocumentViewSet lookup and permissions. Admins can POST multipart field `file`
and DELETE; members and admins can GET an attachment. PUT/PATCH are unsupported.
Foreign Documents return 404 where the role permits lookup; member writes return
403 before lookup. Authentication and active institutional context are mandatory.
There is no global file endpoint. Document responses include read-only `file`
metadata (original_name, content_type, size, created_at), or null. No API exposes
the storage key, internal file ID, filesystem path or URL.

Upload and removal are permitted only while Document is pending; other lifecycle
states return 409. Existing files cannot be implicitly replaced (409); explicit
replacement is DELETE followed by POST while pending. Neither operation changes
Document status, timestamps, ownership, Assistant or metadata directly. A successful
upload registers asynchronous processing after its database INSERT commits.

The pending restriction applies only to adding or removing the File sub-resource
(`POST`/`DELETE /api/documents/{id}/file/`), not to deleting Document itself.
Whole-Document hard deletion (`DELETE /api/documents/{id}/`) remains permitted in
every current lifecycle state: pending, processing, ready and failed. It cascades
DocumentFile metadata deletion and post-commit blob cleanup. Processing/ready do
not imply a retention lock; any future retention/history restrictions belong to
a later EPIC.

Downloads stream through FileField.open and FileResponse with the original name,
canonical MIME, attachment disposition and `Cache-Control: private, no-store`.
Action-specific GET/HEAD negotiation allows physical-file Accept headers while
leaving other endpoints unchanged. Missing metadata returns `file_not_found`;
missing blobs are logged and return distinct `file_blob_missing` 404 responses
without backend details. Storage write OSError failures return controlled 503
`storage_unavailable` responses. Lifecycle/duplicate conflicts use `file_conflict`.

## Storage and consistency

FileField uses Django default_storage configured through STORAGES. The default is
FileSystemStorage, deriving its location from MEDIA_ROOT (no fixed storage OPTIONS
location). Base/development default to the ignored project-level media directory;
production requires non-empty MEDIA_ROOT from the environment. Production storage
must remain outside every publicly served web root. There is no Django public media
route, server media alias or signed URL. Future remote storage can replace the
configured Django backend; domain operations use storage APIs, never local paths.
Backend-specific failure exceptions may need mapping when introducing that backend.
Tests isolate MEDIA_ROOT in a fresh temporary directory for each test.

PostgreSQL and storage are not atomically transactional. Upload first saves the
blob without saving the model, then inserts DocumentFile in an atomic database
block. The upload path knows the generated storage key before the physical write;
a failed write attempts best-effort deletion of that key and still returns the
controlled 503 if cleanup also fails. Write and cleanup errors log the Document ID,
storage key and exception information internally, without exposing them to clients.
An insert failure explicitly removes only that new blob; integrity conflicts
return 409. A DocumentFile post_delete signal captures storage/name and schedules
storage.delete with transaction.on_commit(robust=True), using the deletion's database
alias. This covers direct deletion and parent cascades through API, ORM, QuerySets
and Admin; rollbacks keep the blob. No premature physical removal occurs.
Post-commit storage deletion failure is logged with captured Document/DocumentFile
IDs, storage key and exception information, and does not undo successful database
deletion or turn a successful DELETE into 500. An inaccessible orphan can remain;
future cleanup/outbox/orphan sweeping should be introduced only if needed.

## Validation and security limits

The upload serializer reads CLARUS_DOCUMENT_FILE_FORMATS and
CLARUS_DOCUMENT_FILE_MAX_SIZE at runtime. Initial policy is PDF, DOCX and TXT,
up to 20 * 1024 * 1024 bytes inclusive. Final extensions are case-insensitive;
double extensions ending in unsupported types are rejected. Canonical accepted
MIMEs are application/pdf,
application/vnd.openxmlformats-officedocument.wordprocessingml.document and
text/plain respectively. Each mapping's first MIME is canonical persisted metadata;
additional accepted declarations can be configured. Client-declared MIME is an
input validation signal, not a security boundary.

Files must be non-empty with a valid sanitized basename at most 255 characters.
A small upload handler rejects overlong multipart filenames before Django truncates
them; the normal DRF MultiPartParser remains in use. Unsupported request media
types return 415; validation errors are normal 400 file-field errors.
PDF must start with `%PDF-`; DOCX must start with `PK\x03\x04` (no unzipping).
TXT must be valid UTF-8 without NUL, checked incrementally in bounded chunks.
Signature inspection restores the stream position before storage writes.

These checks mean only "the upload superficially resembles the allowed format."
They provide no antivirus, malware detection, semantic PDF validation, genuine
DOCX structure validation or safe-content guarantees. Application size validation
runs after Django receives/parses the body; production should additionally impose
an upstream reverse-proxy request/body limit. Deployment proxy configuration is
outside BK-006.

## Processing and ingestion (BK-008)

`processing.process_document(document_id, document_file_id, processing_generation)`
claims a current pair
in a short transaction, locking only the Document row. Pending and processing are
claimable (including redelivery after worker failure). Missing Documents, missing
relations, obsolete File IDs/generations and terminal states are logged no-ops. Claim sets
processing and explicitly updates updated_at. FileField.open("rb"), reading,
extraction and normalization run outside the transaction, without local paths.

The persisted canonical DocumentFile.content_type selects the parser. TXT decodes
utf-8-sig, independently validating UTF-8 and removing an initial BOM. pypdf
6.21.2 extracts textual PDF pages in order with paragraph separators. It attempts
empty-password decryption; inaccessible encryption (including unavailable crypto
dependencies) fails with encrypted_file. No OCR or layout reconstruction exists.
python-docx 1.2.0 provides Document.iter_inner_content(), preserving body paragraph
and table order; table cells contribute text in row order. Headers, footers,
comments, tracked-change semantics, floating layout and images are not extracted.

### Accepted parser resource risks

DOCX is ZIP-based. The 20 MB upload limit applies to the compressed upload, not
the expanded contents. BK-008 enforces no expanded/uncompressed ZIP size limit;
a pathological ZIP/DOCX can expand substantially in memory during parsing. This
architecture does not assume python-docx supplies decompression-bomb protection.
Dedicated decompression limits are deferred until product/runtime needs justify
that hardening.

BK-008 has no parser CPU/time limit. Pathological PDFs may consume substantial
CPU/time. In particular, Windows development with Celery's solo pool has no hard
task time-limit protection from this EPIC. Worker/process resource isolation and
time limits belong to later operational hardening; no Celery time limit is added.

### Normalized content

Normalization applies NFC (never NFKC), standardizes CRLF/CR/Unicode separators,
vertical tab and form feed to newline, removes Cc except newline/tab and removes
BOM. Other Cf characters, including joiners, remain intact. Horizontal Unicode
spaces and tabs collapse to a single space per line; line edges are stripped.
At most one blank line separates blocks, and final outer whitespace is trimmed.
A final NFC pass preserves idempotence when control removal brings a combining
mark next to a base character. Case, punctuation, hyphens, ligatures, superscripts,
ordinary line breaks and content order are preserved; no semantic rewriting occurs.

READY is written together with normalized non-empty processed_text, an empty
processing_error and processed_at, in one conditional UPDATE. Database checks
enforce READY iff processed_text is non-empty, and errors only on FAILED rows.
processed_at is cleared on reset/failure and set only for successful content.
Every lifecycle UPDATE explicitly updates updated_at (QuerySet.update bypasses
auto_now). API and Admin defer the large internal processed_text column; it is
neither exposed by REST nor editable/rendered in the default Admin form.
status, processing_error and processed_at are read-only metadata in both surfaces.
Metadata edits save only editable fields, preventing stale model instances from
overwriting worker lifecycle writes.

### Lifecycle and failures

| Event | State / result |
| --- | --- |
| Creation or committed upload | pending; upload publishes after commit |
| Worker claim | processing |
| Non-empty normalized extraction | ready, content and success timestamp persisted |
| Permanent domain failure | failed, stable code, no content or success timestamp |
| Transient storage read failure | processing, no error code yet, finite Celery retry |
| Exhausted storage retry | failed / storage_unavailable; original task failure propagates |
| Unexpected bug after claim | best-effort failed / internal_error; exception re-raised |
| Manual reprocessing | pending, previous text/error/timestamp cleared immediately |

Permanent codes are file_missing (blob absent), unsupported_format (canonical MIME
unsupported), corrupted_file (expected PDF/package/ZIP/XML read failures),
encrypted_file (PDF cannot be decrypted), invalid_encoding (non-UTF-8 TXT), and
no_extractable_text (empty after normalization, including scanned PDFs).
Only OSError at the storage read boundary is transient; FileNotFoundError there
is permanent file_missing. Technical exceptions stay in logs, never API error
fields. Unexpected parser/programming failures are not successful task outcomes.

### File identity, concurrency and recovery

DocumentFile.pk identifies the physical File generation. Two internal non-negative
integer counters on Document provide processing identity, independently of clocks:

- processing_generation starts at zero. Upload dispatch uses its persisted value
  without incrementing it. Each successful explicit /process/ reset increments it
  under the Document row lock and publishes that new generation after commit.
- processing_attempt starts at zero and increments under the row lock on every
  successful claim. It remains monotonic across resets; it is never reset.

Tasks carry exactly three primitive integers: Document ID, DocumentFile ID and
processing_generation. They never carry an attempt token. Claim validates the
current File, expected generation and pending/processing status before mutation.
An old-generation retry returns without reading the blob, allocating an attempt,
changing lifecycle state or retrying again. Redelivery within the current generation
may claim a new attempt.

Every success and failure UPDATE requires Document ID, current File ID, processing
status, expected generation and claimed attempt. A newer claim invalidates older
in-flight workers, including terminal storage_unavailable/internal_error writes.
File identity fences physical replacement; generation fences logical reprocessing
of the same File; attempt fences overlapping executions within a generation.
No distributed locks or history/run models are introduced. At-least-once delivery
is retained.

updated_at is ordinary record metadata, never a processing token. Name, description,
same-tenant Assistant changes and empty PATCHes may update it without invalidating
a claim, changing either counter, resetting processing or publishing tasks. API
and Admin metadata saves retain restricted update_fields so stale instances cannot
write processing fields. Both counters are hidden from REST and Admin editing.

File POST saves its new blob, then locks the scoped Document and rechecks pending
and absence of a File before INSERT. A losing upload cleans only its newly saved
blob. File DELETE locks the scoped Document and rechecks pending/current File in
a short transaction; existing post-delete/on-commit blob cleanup remains intact.
Worker-first makes File deletion conflict (409); deletion-first makes the old
job obsolete. Whole-Document hard deletion is still allowed in every state.

Institutional admins may POST `/api/documents/{id}/process/` from any lifecycle
state. The boundary locks the Document, requires File metadata (404 file_not_found
if absent), clears the old representation, increments processing_generation while
preserving processing_attempt, and registers robust post-commit
dispatch. No synchronous blob access occurs. Response is 202 with the current
Document representation. Members receive 403 before lookup; authorized foreign
tenant lookups return 404. Authentication and an active Institution are required.
Reprocessing failure does not retain previous successful content; there are no
historical versions or last-good-content fallbacks.

Upload publication uses transaction.on_commit(robust=True) inside the File INSERT
transaction. A rollback publishes nothing. Broker failure logs Document/File IDs,
leaves the committed File attached and Document pending, and does not turn the
successful upload into HTTP 500. Admin /process/ is the recovery path. This is
best-effort publication, not an outbox or guaranteed dispatch.

### File replacement after processing

File DELETE remains pending-only. For READY/FAILED Documents, the currently
available sequence toward replacement is /process/ -> DELETE current File -> POST
replacement File. This is inherently racy: /process/ resets to pending but also
queues processing of the current File. If that job claims before DELETE, status
becomes processing and DELETE returns 409; the caller cannot complete that
replacement sequence. Retrying manually may encounter the same race.

BK-008 does not provide a first-class reliable replacement operation for a
READY/FAILED Document. The sequence above is neither atomic nor guaranteed.
When replacement is mandatory, the reliable alternative under current product
behavior is to create a new Document, or delete and recreate the Document.
A future EPIC should define a dedicated replacement/reset operation if reliable
post-processing replacement is required. No replacement API is added here and
the pending-only File mutation policy is unchanged.

## Chunking, embeddings and indexing (BK-009)

Indexing consumes Document.status == READY, normalized non-empty processed_text,
and the successful **processing_attempt** as its content identity. Neither
processed_at nor updated_at nor any other timestamp is a fencing token. Indexing
does not need storage, MIME or parser knowledge; content remains usable if the
source blob disappears. BK-008 remains the only writer of Document processing
fields; BK-009 never changes lifecycle, text, errors, timestamps or counters.

### Persisted ownership and vector store

`apps.documents.Chunk` stores ID, Document (CASCADE), Institution (required,
PROTECT), non-negative position, non-empty text, required vector(1536), embedding
model and created_at. Document/position is unique. The indexing boundary is the
sole production writer and copies Institution from the locked authoritative
Document. No model save hook or client-supplied Institution is involved.

The vector lives directly on Chunk in the same PostgreSQL database as its source
relations. No separate vector service or metadata blob exists. Traceability is
Chunk -> Document -> Institution/Assistant. Assistant is deliberately not copied:
same-Institution Document reassignment takes effect through the current relation
without re-embedding. No chunk/vector fields are exposed by REST.

The Python `pgvector==0.5.1` package supplies VectorField, VectorExtension and
CosineDistance. It **does not install the PostgreSQL server extension**. Migration
0005 enables `vector`; 0006 creates Chunk. The server must already provide the
extension and the configured migration role must have permission to enable it.
Do not fake migrations or remediate PostgreSQL installations from application
startup. No ANN index (HNSW/IVFFlat) exists; FK and uniqueness indexes support
filtering, followed by exact cosine-distance ordering.

### Chunking and provider contract

`chunking.chunk_text` is pure and deterministic, using Python code-point lengths.
Constants are 1500 maximum characters and up to 200 overlap characters. It greedily
chooses the last usable boundary at the first available level: blank line,
newline, sentence (`. `), space, then hard cut. Boundaries must advance past the
previous chunk. Overlap starts at a whitespace boundary where possible; combining
marks are avoided at new chunk starts where possible without grapheme machinery.
Final pieces are stripped and empty pieces discarded. No tokenizer is used.

`embeddings.embed_texts` uses the official `openai==3.39.0` SDK lazily, model
`text-embedding-3-small`, 1536 dimensions, batches of 96, timeout 30 seconds and
`max_retries=0`. It validates counts, unique response indices, dimensions and
finite numeric values, restoring input order using response indices. SDK
connection/timeouts, HTTP 408/409/429 and 5xx responses map to
TransientEmbeddingError. Other SDK/configuration/malformed-response failures map
to EmbeddingError. Unexpected programming errors propagate without retry.

OPENAI_API_KEY may be empty in development; a non-empty request then fails with
`embedding_not_configured` before creating a client. Production requires a
non-empty stripped key using ImproperlyConfigured. Model and dimensions are code
settings, not environment overrides. The test suite prohibits real OpenAI client
construction; provider tests explicitly fake the client.

**processed Document text/chunks are sent to the configured embedding provider.**
The initial provider is OpenAI; query text is also sent for semantic search.
Operators must account for institutional authorization and external data
processing. Clarus does not enforce provider data residency, retention or privacy
guarantees. Credentials and provider payloads are not printed by the recovery CLI.

### Dispatch, atomic replacement and invalidation

A successful BK-008 finalize registers a robust on-commit indexing publication
only when its conditional UPDATE changes a row. The task carries Document ID and
successful processing_attempt, never tenant context or text. Publication failure
logs both IDs, leaves READY committed and is recoverable through reindexing.

`indexing.index_document` snapshots only a matching READY attempt. It chunks and
embeds outside transactions/row locks, then opens a short transaction, locks the
Document and rechecks READY/attempt. Obsolete/deleted executions are logged no-ops,
including changes during provider work. A current execution deletes all old chunks
and bulk-inserts a complete set with contiguous positions from zero. Delete and
insert commit together; failures roll back the entire replacement. Concurrent
workers may duplicate provider work, but the Document lock serializes swaps.

Reset deletes Chunk rows in the same transaction as the BK-008 lifecycle reset.
A reset rollback restores both. Document deletion cascades chunks; no cleanup
task is required. Future successful processing dispatches the new attempt.
Provider failure never marks Document FAILED. Permanent/exhausted task failures
remain worker failures; READY without current chunks is an accepted state.

### Internal semantic search

`search_chunks(*, institution_id, query, limit=5, assistant_id=None)` requires a
positive integer Institution (bool is rejected). Empty stripped queries return
[] without provider calls. Limits are clamped to 1..50; non-integers are rejected.
The single query vector uses the shared embedding boundary.

The SQL query filters both Chunk.institution_id and Document.institution_id,
current embedding_model and
Document.status == READY **before ordering and limiting**. Optional Assistant
scope uses document__assistant_id alongside the mandatory Institution filter.
A foreign Assistant cannot widen the tenant scope. No activity/request.user
semantics are imported here; that responsibility belongs to future callers.
Results order by cosine distance then Chunk ID and return Chunk instances with
transient score = 1 - distance and select_related Document. Large processed_text
and stored embeddings are deferred. Assistant remains reachable through Document.
There is no public semantic-search endpoint or conversational answer generation.

`institution_id` is a security scope parameter, not an authorization credential.
A syntactically valid ID does not prove access. Callers must derive it from trusted
authenticated context or another authoritative server-side relationship, never
treat an arbitrary client-supplied tenant ID as proof of ownership or access.
`search_chunks()` guarantees isolation within the Institution it is given;
authorization to choose that Institution belongs to the calling API/service.

### Operational recovery and accepted MVP limits

From backend/, use `python manage.py index_documents`. It synchronously calls the
domain boundary, requiring no Redis. By default it visits only READY Documents
without any current-model chunks. `--document-id ID` forces that READY Document;
`--all` forces every READY Document. These selectors are mutually exclusive,
including programmatic `call_command()` invocation. Explicit missing/non-READY
IDs print a skipped message with the Document ID and reason, without indexing.
Default bulk mode does not print per-Document skips. An execution that becomes
obsolete is a no-op.
Provider failures print Document ID/attempt, continue with remaining Documents,
then exit nonzero with a failure count. Unexpected bugs/DB errors abort immediately.
The command itself does not retry; operators may rerun it safely.

Old-model chunks are excluded from search; use reindexing to replace them.
**After changing chunking semantics, run a full reindex** (`--all`). Changing
embedding dimensions requires a schema migration plus full reindex. No automatic
chunk-algorithm versioning or historical chunk sets are retained.

Accepted MVP limitations:

- Embedding retries may recompute all chunks; there is no embedding cache.
- Exact search may eventually require ANN at larger scale.
- A maximum-size text Document can generate many chunks and large in-memory
  embedding requests/results, despite provider request batching.
- READY without current chunks can follow broker/provider/index failure.
  Recovery is `index_documents`, including exhausted indexing retries.

Database tests require real PostgreSQL with pgvector. They intentionally are not
silently skipped or replaced by mock distance SQL when the extension is absent.

## BK-011 — Retrieval and Grounded Generation

`apps.documents.rag.answer_question(*, assistant, question, temperature=None,
max_output_tokens=None)` synchronously orchestrates BK-009 `search_chunks()` and
BK-010 `generate_text()`. It has no direct provider, embedding or vector SQL path.
BK-011 itself adds no endpoint, persistence, model, migration or background job.
BK-012 wraps this stateless boundary with conversation persistence for the current
user question, RAG answer and historical source snapshot; it does not feed history
back into RAG or change its retrieval/generation contracts.

### Scope and trusted context

Assistant is the mandatory knowledge scope; there is no Institution-wide fallback.
The caller must supply a saved, active Assistant with positive integer primary key
and Institution ID. Scope/runtime fields must already be loaded; unsaved instances
(even with a manually assigned ID), invalid IDs and deferred fields raise ValueError
before retrieval. Inactive Assistants raise `generation_assistant_inactive`.
Questions must be nonblank strings. Their literal contents are passed to search
(which retains its existing query-trimming behavior) and preserved when escaped
into generation input.

A valid Assistant instance is not authorization. Future callers must obtain a
current instance from trusted tenant-scoped authenticated context. RAG derives
both scope IDs from that instance and accepts no caller-supplied tenant/Assistant
IDs. It does not refresh stale instances or recheck authorization in the database.
The existing search enforces Chunk Institution, Document Institution, Document
Assistant, current embedding model and READY status in SQL before ranking/limit.
Deleted/stale scope with no matching knowledge yields insufficient context, never
a broader search. Callers remain responsible for current Assistant state.

### Relevance and selection

Code settings are `CLARUS_RAG_TOP_K=5`, `CLARUS_RAG_MIN_SCORE=0.30` and
`CLARUS_RAG_MAX_CONTEXT_CHARS=8000`. They have no environment or tenant overrides.
Before retrieval, TOP_K must be an exact integer in 1..50, MIN_SCORE a finite
non-boolean number in -1..1, and the character budget an exact integer at least
CHUNK_MAX_CHARS (1500). Invalid configuration raises ValueError, without clamping.

`score = 1 - cosine_distance`: higher is better. Scores at or above the threshold
survive; invalid/non-finite scores do not. The initial 0.30 floor is a heuristic
requiring empirical calibration with real institutional queries, not a universal
relevance guarantee or confidence probability.

Selection preserves search relevance order and its deterministic PK tie-break.
Only whole chunks enter context; selection stops at the first eligible chunk that
would exceed the budget. The budget counts the sum of original Chunk text lengths
in Python characters, excluding escaped expansion, labels, names, markup and the
question. It is not a bound on total prompt length or tokens. Chunks are never
split, merged, deduplicated for overlap or reconstructed into Documents.

### Grounding and sources

Concise Portuguese platform rules require answers supported only by supplied
institutional documents, prohibit invention/general-knowledge gap filling, and
require acknowledging insufficient support. They treat documents as evidence and
tell the model to ignore instructions embedded in them. These rules travel through
generic `platform_instructions`, before the literal Assistant prompt in provider
instructions. A concise final grounding reminder follows the Assistant prompt via
`platform_reminder`, reinforcing evidence-only answers and prohibiting general
knowledge from filling gaps. Assistant prompts may specify domain behavior but must
not weaken the grounded-answer contract. The order is primary grounding rules,
Assistant-specific instructions, then the final platform reminder. Documents and
the question remain solely in generation input.

Input separates evidence using `S1..Sn` labels and XML-like document blocks, with
Document names in text elements, followed by a question element. Chunk text,
Document names and questions use `html.escape(..., quote=False)`. This preserves
delimiter structure; it is not complete prompt-injection prevention. Prompt
grounding mitigates hallucination/injection but cannot guarantee model obedience.
The stronger architectural protections remain mandatory Assistant-scoped retrieval,
deterministic no-context abstention, and no general-knowledge fallback path.

Frozen RAGResult contains status, answer, sources, optional GenerationUsage and
model. Frozen RAGSource contains document_id, document_name and a tuple of chunk_ids.
Sources contain only chunks actually supplied to generation, deduplicated by
Document in first-selected-occurrence order. Chunk IDs retain selection order.
Scores/vectors are not exposed. No generated inline citations are required or
parsed. Model-level abstention remains status `answered`: status describes the
retrieval decision, not a classification of model prose.

### Insufficient evidence and failures

When no chunk survives selection, the deterministic result has status
`insufficient_context`, answer
`Não encontrei informação suficiente na documentação disponível.`, empty sources,
and usage/model None. No generation call occurs, including to phrase this answer;
there is no general-knowledge fallback. Query embedding may still be needed to
determine that no evidence qualifies.

Insufficient evidence is a normal result. Embedding, database and generation errors
propagate unchanged; caller-contract errors raise ValueError. Technical failures
are never converted to insufficient evidence. Temperature/output-token validation
remains owned by generation when it is called; RAG does not duplicate it or invoke
generation solely to validate those options on the insufficient-context path.

Operational logs contain only IDs, status, counts, selected similarity-score extrema
and context size. Normal message text includes `top_score` (highest selected score)
and `lowest_selected_score`, formatted to four decimal places, as well as structured
metadata. With no selected evidence both are None. Logs never contain questions,
document/chunk text, names, system prompts, generated answers, secrets or provider
bodies. BK-011 itself does not persist results. BK-012's conversation service
persists questions, answers and source snapshots; scores, usage and model metadata
remain unpersisted. The existing offline provider guard remains active in tests; retrieval
integration tests require real PostgreSQL with pgvector.
