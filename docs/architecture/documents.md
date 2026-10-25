# Documents

Document is a logical knowledge-source record, not a physical File. File metadata
and storage belong to BK-006. Extracted content, processing execution/state details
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

Document hard deletion is currently permitted because no physical File/history
child exists yet. BK-006 must deliberately define File-to-Document deletion and
retention semantics before relying on Document DELETE. Documents protect their
Assistant from deletion; its API returns 409 while protected references remain.
