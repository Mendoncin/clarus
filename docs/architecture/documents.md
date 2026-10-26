# Documents

BK-007 introduces [asynchronous infrastructure](jobs.md) only. No BK-007 task
writes Documents. The internal-write boundary remains intentionally unresolved;
the first real Document-processing EPIC must define and apply the BK-005 shared
write boundary before modifying Document state.

Document is a logical knowledge-source record. DocumentFile is its physical stored
object, introduced in BK-006. Extracted content, processing execution/state details
and jobs belong to later EPICs; chunking, embeddings and RAG are later concerns.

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

Before introducing the first new internal Document writer, including
Jobs/processors, importers, management commands, services or background workers,
Clarus must define and apply an explicit shared write boundary or equivalent
enforcement strategy for Institution ↔ Assistant ↔ Document. No such writer may
be introduced without addressing this requirement. Choose the strategy when the
first writer and its write patterns are known; BK-005 does not prescribe one.

Members may read; institutional admins may create, patch and hard-delete within
an active Institution. Ownership comes from `request.user.institution` and is
immutable through the API and after creation in Admin. Moving a Document between
Assistants in the same Institution is allowed. Inactive Assistants may still
receive and retain Documents. Names may repeat within and across tenants/scopes.

Lifecycle vocabulary is pending, processing, ready and failed, with a database
CHECK restricting those values. Status is read-only in the API and Admin. Only
trusted internal processing code may change it. All API-created Documents start
pending and remain pending until real processing exists; creation does not mean
ready. No transition engine or jobs are implemented here.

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
Document status, timestamps, ownership, Assistant or metadata. No internal writer
of Document itself exists yet: BK-006 does not satisfy or replace BK-005's future
shared writer-boundary requirement. No extraction or processing occurs here.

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
