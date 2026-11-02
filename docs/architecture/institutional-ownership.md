# Institutional ownership

Institution is the fundamental ownership boundary of Clarus. Data belonging to
one institution must never be accessible from another institution.

## Model classification and ownership

Every future domain model must be consciously classified as global to Clarus or
owned by an institution. A resource logically belonging to a customer/institution
is institutional.

Institution-owned models should normally declare a direct, required relationship:

```python
institution = models.ForeignKey(Institution, on_delete=models.PROTECT)
```

The relationship must not be nullable. Do not infer ownership solely through a
chain of unrelated parent relationships unless a future design explicitly
justifies that exception. Relationships between institutional resources must
reference resources belonging to the same institution; reject cross-institution
references.

Values unique only within an institution should use institution-scoped uniqueness,
for example `UniqueConstraint(fields=["institution", "slug"], name=...)`, rather
than global uniqueness. Institution itself has a globally unique, non-empty,
lowercase slug intended as its stable human-readable identifier.

## Scoped access and trusted context

BK-012 Conversation is a personal institutional resource with direct required
Institution and Assistant relationships, all PROTECT. It originally required a
User; BK-015 adds WidgetSession ownership and BK-016 adds Integration/external
identity ownership, with mutually exclusive modes described below. The
User (when present) and Assistant must belong to that Institution. All history queries scope by both Institution and
User; an institutional admin has no override to read another user's conversations.
Ownership fields cannot be changed through any exposed Conversation surface.

BK-012 Message is a separate narrow exception to the direct Institution rule.
It has a strict child lifecycle under Conversation (CASCADE), is never independently
addressed, and is always read through an authorized Conversation. There is no
global Message endpoint. A duplicate tenant key would add an unused cross-table
invariant without improving isolation. This is not a general precedent for
arbitrary child models; direct Institution ownership remains the default.

BK-006 introduces a narrow, explicit exception: DocumentFile has no direct
Institution FK. Its required, strict 1:1 Document relationship determines ownership;
it cannot exist without that Document, is never independently addressed, and has
no global File endpoint. Every file API lookup begins with a tenant-scoped Document.
Duplicating Institution here would add a cross-table equality invariant without
current value. This is not a precedent for other institutional models: the default
direct, required Institution FK rule remains. Revisit this decision if stored
objects ever become independently queryable or addressable.

Queries retrieving institutional resources must include the institution in the
query itself, for example `filter(institution=current_institution, ...)` or
`get_object_or_404(Resource, institution=current_institution, pk=...)`.
Do not fetch globally by primary key and check ownership afterward. For HTTP
resources, access to another institution's object should normally return 404
without revealing that the object exists.

The current institution must come from trusted authenticated context. An
institution identifier supplied in a request body, query string, header, or path
must never establish ownership by itself. BK-003 establishes
`request.user.institution` as the trusted current institution for authenticated
product requests. User has a nullable, protected Institution relationship: internal
Clarus users may have no institution; institutional users belong to exactly one.
This intentional exception does not make future business-resource ownership nullable.

Future DRF institutional resources must filter list/query querysets by this
institution before object lookup. Retrieve objects within the filtered queryset,
so cross-institution IDs resolve as 404. Queryset scoping, not
`has_object_permission()`, enforces tenant isolation. Creation assigns institution
from the authenticated context; serializers must not trust writable `institution`
input. Validate related foreign keys against the same institution and reject
cross-institution relationships. Role permissions remain separate from scoping.

## Administration and inactive institutions

Django Admin remains a Clarus internal operational surface with global visibility.
Institution/customer users must not receive Django staff/admin access merely to
use the product. In particular, `is_staff=True` must not be granted as the
mechanism for normal product access.
BK-003 enforces that users with an institution have neither `is_staff` nor
`is_superuser`. Institutional `role="admin"` grants authority within one institution;
`is_staff` controls access to global Django Admin; `is_superuser` grants Django
superuser privileges. These are distinct authorities. Internal users have a blank
institutional role and do not become institutional administrators through Django
privileges. Institutional roles are explicitly `admin` or `member`.
BK-002 does not introduce institution-level admin scoping or future
staff/user authorization. Physical Institution deletion is disabled through normal admin
permissions. The bulk deactivate action preserves records and sets `is_active`
to false and `updated_at` to the current Django timezone-aware time in the same
bulk update.

Inactive institutions must remain preserved rather than deleted. Once trusted
institution context exists, inactive institutions must not resolve as an active
tenant context. BK-003 established authenticated identity and `HasActiveInstitution`
for institution APIs: authenticated users with no institution or an inactive
institution receive 403. `IsInstitutionAdmin` performs separate role authorization
and must be combined with the required institutional context. Django Admin retains
session authentication. BK-014 adds same-origin browser SessionAuthentication
with CSRF to product APIs, after TokenAuthentication. External token clients retain
`Authorization: Token <token>` and anonymous requests retain 401. Neither mechanism
changes the trusted `request.user.institution` boundary, role checks, personal
Conversation ownership, or cross-user/cross-Institution 404 behavior. Browser login
shares the existing auth/IP throttle; logging out a session does not revoke the
User's API token.
BK-002 does not override model deletion or introduce soft deletion.

## Abstraction threshold

Do not introduce an abstract institutional model, scoped manager, middleware,
thread/context local, repository abstraction, or similar infrastructure now.
Reconsider these only when actual institution-owned models exist, the mechanism
determining the current institution is known, and meaningful repetition appears.

## Mandatory isolation tests for institutional resources

BK-002 tests database-enforced Institution invariants and admin deletion protection
and deactivation. BK-004 introduces Assistant as the first real institution-owned
business resource. No fake production model or API should be added to claim
isolation coverage.
BK-003 tests authenticated institutional context through the read-only `/api/me/`
endpoint, including ignored client-supplied institution identifiers and denied
write methods. These tests do not establish resource-level cross-tenant isolation;
BK-004 now tests resource-level isolation through the Assistant API.

Institution-owned resources must include explicit executable cross-institution
isolation tests covering the following matrix wherever applicable:

1. Listing in institution A returns only A's resources, and vice versa.
2. Direct access from A to B's resource returns 404; attempted modification or
   deletion does not change or delete B's object.
3. When a create request operating in institution A supplies B's `institution_id`
   as ownership input, B's identifier is ignored or rejected. The client cannot
   make the new resource belong to B; if creation succeeds, it belongs to A.
4. Relationships between resources from different institutions are rejected.
5. Institution-unique values may coexist in A and B, while duplicates within the
   same institution are rejected.
6. Inactive institutions cannot operate as active tenant contexts once that
   concept exists.

7. Once multiple institution-owned models exist, an optional registry/introspection
   test may be useful to verify ownership conventions across the model set. If
   introduced, it must explicitly assert that the inspected institutional-model
   collection is not empty before checking the models, preventing a vacuous pass.
   Do not implement this machinery or create fake institutional models now.

BK-004 coverage in `backend/tests/test_assistants_api.py` verifies items 1, 2, 3
and 6: exact scoped lists in both institutions; foreign detail returning 404;
foreign update/delete returning 404 with unchanged database snapshots; ignored
client-supplied Institution on creation and patch; and denial of all CRUD
operations after Institution deactivation with an existing token. Role permissions
are separate: members can read but receive 403 for writes before object lookup,
regardless of whether the object is local, foreign or nonexistent.
Detail HEAD follows scoped retrieval (foreign IDs return 404). Normal DRF OPTIONS
returns only generic endpoint metadata, identical for own, foreign and nonexistent
IDs; it exposes no object data or existence. Both methods require authentication
and active institutional context, with focused regression coverage.

BK-005 adds Document as the second institutional resource and exercises matrix
item 4 through Document-to-Assistant ownership. Cross-tenant Assistant assignment
on POST and reassignment on PATCH are rejected with the same invalid-PK semantics
as nonexistent IDs. Relationship querysets and browsable API choices are scoped
to the authenticated Institution. Model/admin validation rejects mismatched
Institution/Assistant pairs; this is model validation, not a cross-table database
constraint. Direct internal ORM callers must preserve this invariant.

Document tests also verify items 1, 2, 3 and 6: scoped lists, foreign retrieval and
mutations denied with unchanged records, ignored supplied Institution ownership,
and blocked CRUD after Institution deactivation. HEAD is scoped; OPTIONS exposes
only generic metadata, independent of object existence.

Item 5 is not applicable to Assistant or Document because neither has an
institution-scoped unique business value. Model tests explicitly allow duplicate
names within and across institutions. The requirement remains mandatory for future
resources where applicable.

## Anonymous publication boundary (BK-015)

WidgetSession is an institutional resource with direct required Institution and
Assistant FKs (PROTECT), not an institutional User. Its hashed credential authorizes
exactly one Conversation for that Assistant/Institution. Conversation retains its
own direct Institution FK; nullable User and nullable protected OneToOne
WidgetSession originally satisfied the two-owner CHECK; BK-016 extends
`conversations_single_owner` to three exclusive modes.
Model validation and visitor services enforce matching Institutions and Assistants.
Authenticated Conversations and their existing scoped queries are unchanged;
an institutional admin cannot read anonymous histories via personal API routes.

Message's narrow inheritance exception is preserved: authorized parent access may
now come from a User/Institution or a valid WidgetSession, never a global Message
query or client-provided ownership. The public UUID identifies published config,
not an authorization secret. All Widget surfaces recheck Assistant publication,
Assistant activity and Institution activity. Browser frame-ancestors controls
framing only; Origin/Referer do not authorize API access. See [Widget](../widget.md).


## Institutional integration boundary (BK-016)

Integration has required protected Institution and Assistant relationships. Trusted
administrator creation derives Institution from User and scopes Assistant selection
to it; `clean()` checks equality. Institution, Assistant and public UUID are immutable
through model save/validation and all API surfaces. Internal bulk ORM writers must
preserve these invariants, as for existing cross-table relationships. There is no
Integration Admin registration or delete API.

IntegrationCredential is an explicit child exception to the direct Institution
rule: its required protected Integration supplies its entire immutable scope. It
has no independent/global endpoint; all management resolves the administrator's
Institution-scoped Integration first. Secret plaintext is disclosed once; only its
SHA-256 hash persists. Credentials grant no User RBAC.

IntegrationSession has direct protected Institution/Assistant/Integration and
issuing Credential relationships. Every authenticated request checks database
state and their consistency. Its external identity is asserted by the institution's
trusted backend; Clarus never authenticates that person's password or creates a
User. Metadata is descriptive only and has no authorization or RAG role.

External Conversations retain direct Institution/Assistant ownership and add a
protected Integration plus stable case-sensitive external identity. A PostgreSQL
CHECK permits exactly User, WidgetSession or Integration+nonempty identity.
Queries scope all four institutional/external keys before lookup. Personal User
queries still require their User; admins have no override over any other history.
Message's existing child exception remains unchanged. See [integration protocol,
credential lifecycle and isolation](../integrations.md).

## BK-018 institutional administration

`/painel/` is a separate session-authenticated institutional frontend. Its view
checks active account, active Institution and admin role; staff without an
Institution cannot enter. Django Admin is unchanged and remains global/internal.
New summary and User operations combine IsAuthenticated, HasActiveInstitution and
IsInstitutionAdmin with Institution-first querysets. The parent Institution row
serializes role/deactivation writes and actor authorization is re-read after lock.
Invited admins with unusable passwords cannot replace the last usable admin.
No ownership schema, permissions framework or persisted invitation model is added.
See [the guide](../institutional-administration.md) and [Accounts](accounts.md).
