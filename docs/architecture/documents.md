# Documents

BK-008 introduces asynchronous processing on the [BK-007 infrastructure](jobs.md).
`apps.documents.processing` is the explicit shared internal write boundary required
by BK-005. It writes only status, processed_text, processing_error, processed_at
and lifecycle updated_at. It never changes Institution, Assistant, ownership,
name/description or DocumentFile ownership. Tasks and HTTP processing actions
delegate to it. Future jobs, importers, commands and processors must use this
boundary or an explicitly reviewed successor, rather than duplicate these writes.

Document is a logical knowledge-source record. DocumentFile is its physical stored
object, introduced in BK-006. BK-008 persists normalized textual content directly
on Document; chunking, embeddings and RAG remain later concerns.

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

`processing.process_document(document_id, document_file_id)` claims a current pair
in a short transaction, locking only the Document row. Pending and processing are
claimable (including redelivery after worker failure). Missing Documents, missing
relations, obsolete File IDs and terminal states are logged no-ops. Claim sets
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

DocumentFile.pk identifies the physical File generation. Final success/failure
requires the current Document ID, current File ID and processing status. A claim's
updated_at snapshot additionally prevents a result crossing a reset followed by
another claim of the same File. A later claim invalidates an older in-flight
attempt; only a valid conditional finalize changes state. A concurrent API/Admin
metadata edit also changes updated_at, so its save transaction asks the processing
boundary to schedule a fresh attempt if the Document is still processing. This
prevents a rename from stranding an invalidated claim. Publication has the same
robust semantics; /process/ remains recovery if publication fails. No run IDs, history models,
generation counters or distributed locks exist. At-least-once delivery is retained.

File POST saves its new blob, then locks the scoped Document and rechecks pending
and absence of a File before INSERT. A losing upload cleans only its newly saved
blob. File DELETE locks the scoped Document and rechecks pending/current File in
a short transaction; existing post-delete/on-commit blob cleanup remains intact.
Worker-first makes File deletion conflict (409); deletion-first makes the old
job obsolete. Whole-Document hard deletion is still allowed in every state.

Institutional admins may POST `/api/documents/{id}/process/` from any lifecycle
state. The boundary locks the Document, requires File metadata (404 file_not_found
if absent), clears the old representation, and registers robust post-commit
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

### BK-009 contract

Indexing consumes Document.status == READY, normalized non-empty processed_text,
processed_at identifying successful content generation, and the Institution and
Assistant relationships on Document. It requires no knowledge of storage, MIME,
parser selection, normalization or PDF/DOCX/TXT mechanics. Persisted content stays
usable even if the source blob subsequently disappears. BK-009 must react to
status/processed_at changes after reprocessing, including immediate content
invalidation on reset; this EPIC does not implement indexing.
