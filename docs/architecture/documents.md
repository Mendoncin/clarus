# Documents

Document is a logical knowledge-source record, not a physical File. File metadata
and storage belong to BK-006. Extracted content, processing execution/state details
and jobs belong to later EPICs; chunking, embeddings and RAG are later concerns.

Every Document belongs directly to one Institution and one Assistant, both required
with PROTECT. Assistant currently defines its knowledge scope; there is no shared
KnowledgeBase abstraction. The two relationships must refer to the same Institution.
The API scopes Assistant choices to the authenticated Institution, including
browsable forms. Model `clean()` enforces the same invariant during model/admin
validation. This is not a PostgreSQL cross-table constraint: direct internal ORM
callers must preserve the invariant, including when changing related ownership.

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
