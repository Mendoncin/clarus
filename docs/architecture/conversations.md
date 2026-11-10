# Conversations (BK-012 / BK-013)

## Domain and ownership

`apps.conversations` persists personal institutional history. Conversation owns
Message children and associates one owner with one fixed Assistant. Conversation
retains required direct Institution and Assistant foreign keys. BK-015 permits
nullable `user` and adds nullable protected OneToOne `widget_session`. Database
CHECK `conversations_single_owner` originally enforced User XOR WidgetSession.
BK-016 extends it to the three exclusive owner modes described below, including
Integration plus external identity. Existing ownership is preserved.
Their Institution identities must align. Trusted scoped creation and `Conversation.clean()` enforce
this cross-table invariant; it is not a local database CHECK. Internal ORM callers
must preserve it. No exposed surface can change any ownership field. No Django
Admin registration is provided.

Message is an explicit narrow exception to direct Institution ownership: it is a
strict child with no independent lifetime or addressable endpoint. Every read
starts at a Conversation authorized by its User/Institution, WidgetSession or
Integration/external identity. This exception is
not a general precedent for other child models.

## Retention and deletion

Conversation's Institution, User and Assistant relations use PROTECT. User or
Assistant deletion cannot silently erase history; user deactivation is the existing
operational path. An Assistant with history returns 409 on deletion through its
existing API handler. Message uses CASCADE from Conversation because it has no
independent lifetime. There is no Conversation or Message deletion API.

Document and Chunk are not foreign-key dependencies of historical Messages.
Retention and privacy erasure remain future product/legal policy decisions.

## Turn lifecycle and failures

`turns.start_conversation(*, user, assistant_id)` requires a saved institutional
User, scopes the Assistant lookup by that User's Institution, rejects an inactive
Assistant and constructs the Conversation with trusted ownership. Foreign and
missing Assistant IDs have the same DoesNotExist behavior.

`turns.ask(*, user, conversation_id, question)`:

1. Validates a saved institutional User and a string question that is not blank
   after stripping for validation only. Loads the Conversation through both User
   and Institution scope, with its Assistant, and checks Assistant activity.
2. In a short atomic block, persists the literal USER question and updates
   Conversation.updated_at, committing both before RAG.
3. Calls BK-011 `answer_question(assistant=..., question=...)` outside a transaction.
4. In one short atomic block, persists the literal ASSISTANT answer and copied
   source snapshot, then explicitly updates Conversation.updated_at.

`Conversation.updated_at` is the activity timestamp of the most recently persisted
Message. It is initialized normally on Conversation creation. USER persistence
advances it; successful ASSISTANT persistence advances it again. Conversation list
ordering uses this timestamp, so durable USER activity makes a Conversation recently
active even when RAG subsequently fails.

Call this service from trusted authenticated context outside an enclosing
transaction. There is no ATOMIC_REQUESTS. No provider operation holds a transaction
or row lock. Invalid questions, missing/foreign/other-user Conversations and known
inactive Assistants fail before any Message write. A failed USER insert or activity
update rolls back the entire USER transaction and invokes no RAG. After a successful
USER transaction, technical retrieval/generation failures propagate unchanged and
leave that committed USER event and its activity timestamp without a response. No
fake response or technical-error message is created. An Assistant insert or
timestamp-update failure rolls back the entire short response transaction, leaving
USER history and its USER-phase activity timestamp intact. Failed ASSISTANT
persistence does not advance activity.

Every normal RAGResult produces an Assistant Message, including the canonical
deterministic insufficient-context answer with empty sources. No arbitrary local
question length limit exists. Very large questions may persist before a downstream
provider/RAG failure: recording the attempted user event is intentional.

Inactive Assistants cannot start Conversations or accept new turns, but retained
history remains readable. The activity check is at turn entry; there is no lock
preventing an Assistant from becoming inactive during in-flight provider work.

## Source snapshots

Assistant Message.sources is historical JSON copied only from the scoped RAGResult:

```json
[{"document_id": 12, "document_name": "Regimento", "chunk_ids": [87, 88]}]
```

These are answer-time provenance, not live relationships. Document names and IDs
remain as they were when answering. Chunk IDs are internal audit metadata, hidden
from REST. Reindex deletes/recreates Chunks without touching history, so those IDs
may become stale. Document hard deletion neither blocks nor removes the snapshot;
document_id may no longer resolve. Sources are never revalidated against current
Documents or synchronized later. No client accepts source input. There is no
source edit surface.

USER sources must equal [] at database level. The other Message CHECKs permit
exactly user/assistant roles and prohibit empty content. Assistant sources may be
empty. No prompts, raw provider payloads, model, usage, scores, vectors or chunk
text are persisted. The turn service adds no content-bearing logs.

## HTTP API and isolation

`GET /api/conversations/` lists personal history and `POST /api/conversations/`
creates through `turns.start_conversation` with an Assistant ID. Detail GET retains
embedded messages. `GET /api/conversations/{id}/messages/` provides paginated
history; POST on the same action sends literal content through `turns.ask`.
The HTTP question boundary is 4000 characters; the internal service is unchanged.
PUT/PATCH/DELETE remain unsupported. No standalone Message endpoint exists.
Existing token authentication and HasActiveInstitution apply: unauthenticated
requests return 401; internal users and inactive Institutions return 403.

Both member and admin users see only their own Conversations, within their
Institution. Admin role grants no cross-user override. Other-user or foreign-tenant
detail/HEAD lookups return 404 from the scoped queryset. OPTIONS is generic metadata.

List fields are id, Assistant summary (id/name), created_at and updated_at. Detail
adds messages with id, role, literal content, created_at and sources containing only
document_id/document_name. Conversation ordering is -updated_at, -id; Message
ordering is ascending id, regardless of timestamps. Assistant joins and ordered
Message prefetch avoid N+1 queries. Lists and the messages action use standard DRF pagination (20 default, 100 maximum,
`page_size` parameter). Detail retains unpaginated nested history and may grow
significantly. An optional `?assistant=` filters only scoped Conversation lists.
See [API](api.md) for request/response contracts, failures and throttling.

## Concurrency, idempotency and memory

Concurrent calls may interleave USER A, USER B, ASSISTANT B, ASSISTANT A. PK order
records insertion chronology; there is no pairing/turn identifier or long-running
serialization lock. Whichever Message activity update commits last determines
updated_at; no long-lived Conversation lock is introduced. The chat EPIC may design
pairing/serialization if needed.

There is no retry/idempotency key: repeated ask calls may record another USER
event. HTTP client retries may duplicate USER events, including after a 503: USER persistence
survives downstream failure. No idempotency guarantee is provided. Future work may
add client request idempotency. Persisted history is not fed back into RAG; only the current question and
Conversation Assistant are passed to BK-011. History-aware RAG is deferred.

## Anonymous Widget boundary (BK-015)

WidgetSession belongs directly to Institution and Assistant (both PROTECT), with
unique SHA-256 token_hash, created_at, absolute expires_at and optional revoked_at.
Its single Conversation has no User; Conversation Institution, session Institution,
Assistant Institution and session Assistant must all agree. `Conversation.clean()`
retains User ownership validation and validates this mode too. Cross-table
consistency remains the responsibility of trusted services/model validation;
the owner XOR is also enforced by PostgreSQL. No fake User or duplicate Message
storage is introduced, and no anonymous Admin override exists.

`start_visitor_session(assistant=...)` rechecks publication, generates a secure
credential, and creates session + Conversation atomically. Plaintext is returned
once and never stored. `ask_as_visitor(session=..., question=...)` reloads the session,
checks validity/publication/ownership and the 4000-character question boundary,
then calls private `_run_turn`. Authenticated `ask` keeps its signature and original
validation and calls the same core: USER + activity transaction, RAG outside
transactions, ASSISTANT + sources + activity transaction. Failure semantics and
concurrency remain unchanged. Internal ask still accepts the existing larger
domain-level questions; its HTTP boundary remains 4000 characters.

Widget HTTP views live only in `apps.widget`. Authentication uses
`Authorization: Widget <token>` with AnonymousUser plus trusted request.auth;
the explicit Widget permission does not use IsAuthenticated. The internal API
continues filtering by personal User + Institution, making anonymous records
invisible even to institutional admins. Public history is scoped only through the
session's Conversation and serializes source document_name only. Publication and
Institution activity are checked for history as well as writes; disabling does
not delete history. See [Widget](../widget.md) for expiration, framing and retries.

## Migration downgrade limitation

The BK-015 forward migration preserves existing authenticated Conversations and
Messages: their User ownership remains populated and WidgetSession is null.
Downgrading to the pre-Widget Conversation schema is not generally possible while
anonymous Conversations exist. That schema requires `user NOT NULL` and cannot
represent WidgetSession-owned Conversations, whose user is null; PostgreSQL will
reject that incompatible rollback.

Before attempting a downgrade, operators must prepare and review an explicit
data-migration or retention/deletion strategy for anonymous history. Take a database
backup before any destructive remediation. There is no automatic history deletion,
fake-User assignment, ownership-CHECK bypass or destructive reverse migration.


## Institutional external ownership (BK-016)

Conversation adds nullable protected `integration` and `external_user_id`
(CharField 128, blank/default empty). PostgreSQL `conversations_single_owner`
permits exactly:

- User present; WidgetSession/Integration null; external identity empty.
- WidgetSession present; User/Integration null; external identity empty.
- Integration present; User/WidgetSession null; external identity nonempty.

All other owner combinations fail at the database boundary. `clean()` retains
User/Widget consistency validation and adds Integration Institution/Assistant
equality, following the established cross-table invariant convention.
The index `(integration, external_user_id, -updated_at, -id)` supports identity
history. Ownership cannot be reassigned through any exposed API.

External history belongs to `(Integration, external_user_id)`, never to an expiring
IntegrationSession. `turns.external_conversations` includes Integration, exact
case-sensitive identity, Assistant and Institution before lookup, excluding User
and Widget owners. `start_as_external` and `ask_as_external` reload and validate
the database session. `ask_as_external` resolves the scoped Conversation and calls
the existing `_run_turn` without metadata or conversation memory. USER-before-RAG,
source snapshots, exceptions and activity timestamps remain unchanged.

The separate API uses `IntegrationSessionAuthentication`, an AnonymousUser and
trusted session context, without User RBAC. Responses expose Conversation ID and
timestamps, and source document names only. Deactivation/expiry blocks external
history access without deleting it; internal Chat history semantics are unchanged.
See the [institutional integration guide](../integrations.md).

`integrations.0001_initial` precedes `conversations.0003`. Populated migration
tests preserve both old owner modes, USER/ASSISTANT messages, timestamps and source
snapshots. A reverse guard raises before schema changes while any external
Conversation exists. There is no automatic destructive downgrade strategy.

## BK-017: persisted response Feedback

Feedback belongs to one persisted ASSISTANT Message, never a USER question or a
Conversation generically. Its OneToOne Message FK provides PostgreSQL uniqueness
and cascades deletion from that Message. There is no evaluator entity: authority
comes from the Conversation's existing User, WidgetSession, or
(Integration, external_user_id) owner. The three-way ownership CHECK is unchanged.
A required direct Institution FK uses PROTECT for independently tenant-scoped
administrative retrieval. `clean()`, the model save target guard and the trusted
write service enforce Assistant role and matching Conversation Institution;
ordinary PostgreSQL CHECKs cannot enforce these cross-table relationships.
Bulk/direct SQL writers must preserve those cross-table invariants.

`record_feedback(conversation=..., message_id=..., rating=..., comment=...)`
requires an already authorized Conversation. It resolves the Assistant Message
through `conversation.messages`, derives Institution and validates the payload.
A short transaction and `update_or_create()` support one row under concurrent
creation and last-write-wins updates. Rating is `positive` or `negative`; comment
is non-null text, defaults to empty and is stripped. At most 1000 characters remain
after stripping; non-string input and Unicode Cc controls (except newline/tab)
are rejected, as are surrogate code points. PostgreSQL additionally checks rating
and comment length. Timestamps follow auto_now_add/auto_now conventions and an
`(institution, -updated_at, -id)` index supports reporting.

PUT fully replaces the evaluation, including clearing a previous comment when
omitted. First creation returns 201; subsequent identical or changed evaluations
return 200. No DELETE is provided. Feedback never updates Message content/sources,
Conversation.updated_at, Assistant configuration or provider state. No comments
are logged or sent to OpenAI, prompts, embeddings, RAG or analytics. Ratings have
no automatic influence on generation, ranking, indexing or future model behavior.

All authorized histories include read-only `feedback: null` or
`feedback: {rating, comment, updated_at}`. Message querysets join the reverse
OneToOne relation, including the existing Conversation-detail prefetch, preserving
its four-query contract. Fresh turn serializers use a narrow `fresh_turn` context
to return null without querying a relation that cannot yet exist.

Institutional administrators may read Feedback comments through tenant-scoped
reporting. Comments are potentially personal or sensitive user-submitted data.
Reporting gives no private response body, preceding question, Conversation history,
email, external identity, session identifier or credential metadata. Administrator
status still grants no access to another User's personal Conversation. Retention
policy remains a future product/operations decision.

`conversations.0004_feedback` creates only the Feedback table, constraints and
index. It preserves all existing internal, Widget and Integration Conversations,
Messages, timestamps and source snapshots. Reversing this migration drops the table
and **permanently removes stored Feedback records**. It leaves existing history
intact; no archival/recovery mechanism is introduced.

## BK-018 administration privacy

Institutional admins have no override over any of the three Conversation owner
modes. `/api/institution/summary/` does not query or publish Conversation/Message
activity, period counts, channel/Assistant breakdowns, active-user counts or
individual activity timestamps. The former `conversations` response object,
including the completed-month count and five-user threshold, was removed because
known activity could be subtracted to recover another person's activity.
Operational Assistant/Document/Integration counters and independently authorized
BK-017 Feedback aggregates remain. Personal Conversation APIs are unchanged.
See [the privacy policy](../institutional-administration.md).

Private-content reporting requires separately approved channel scope, user notice,
LGPD/legal basis, retention, auditability and authorized roles. BK-018 adds none of
those mechanisms. Existing BK-017 admin Feedback comments remain intentionally
visible; the panel never links them to private Messages or Conversations.


## BK-019 v4: monthly Analytics and derived knowledge gaps

Activity is calculated only with backend release authorization. First persisted
USER across the entire conversation history determines the started month; empty
and ASSISTANT-only conversations do not count. Messages use contribution-bounded persisted USER and
ASSISTANT by created_at. Provider errors leave the committed USER without inventing
an ASSISTANT. Tenant scope is applied to Conversation and Assistant ownership.

The shared Python/SQL formal fallback rule is ASSISTANT + sources exactly [] +
content exactly INSUFFICIENT_CONTEXT_ANSWER. No heuristic paraphrase or LLM
uncertainty is counted. Analytics bounds Messages and selects its ASSISTANT
subset before counting fallback; the denominator is that bounded ASSISTANT
subset in the UTC month, never USER messages. All three channel consumers retain
this classifier.

On RAG INSUFFICIENT_CONTEXT, `_run_turn` passes its own in-memory question and
persisted response to `knowledge_gaps.capture` within the response transaction.
A savepoint contains classification/storage errors while parent locks remain
held. Recovery records an internal diagnostic when possible; that diagnostic
never controls public thematic availability. No provider call runs under these locks. Concurrent turns cannot
pair questions by proximity or message ordering: they carry their own question.

KnowledgeGapMark stores only Institution, Conversation, UTC month of the response,
category and taxonomy version (unique by conversation/month/category/version).
It does not duplicate question/answer, user/session/external identity, sources
or Feedback. It is potentially personal derived data because of the internal FK.
No Admin or individual endpoint is introduced. Unknown handles ambiguity and
excluded/unmatched text. Taxonomy v1 is controlled exclusively by reviewed code;
no extra OpenAI calls, embeddings or queues. No historical topic reconstruction.

Migration seeds the classifier epoch. N1 additionally requires independently
recorded, certified operational intervals; unknown/partial operational months are
not_classified. Individual capture failures are internal and do not change public
availability. N2/D8 adds independent capture authorization (off by
default) and derivative expiry at the earlier of publication + 30 days or UTC
month closure + 45 days, including unpublished months. Coverage invalidation and
purge commit together; expired marks cannot be recaptured or newly consolidated.
Conversation/Message/Feedback and existing snapshots are preserved. Atomic response/mark persistence minimizes
crash gaps, but failed best-effort coverage markers still require operational
review before release. The public coverage warning always remains partial.

Publication exposes approximate bands/rate intervals/controlled recurrence only;
Feedback retains current-state creation-month semantics outside snapshots.
Flags and code release locks remain closed in production. See
[policy](../analytics-disclosure-decision.md), [taxonomy and evaluation](knowledge-gap-categories-proposal.md),
[API v4](api.md#bk-019-analytics-v4) and
[preexisting sequential ID finding](public-identifiers-proposal.md).

### N2: domain-scoped classification policy v2

The original keyword classifier is no longer trusted. Capture passes the trusted
Conversation institution and Assistant IDs into a closed positive matcher. Without
a reviewed domain policy the category is unknown; personal/ambiguous clauses and
generic terms alone do not match. There is no asynchronous question transport or
external classifier. Existing taxonomy_version stores the complete policy version
2; its epoch is recorded by a data-only deployment migration, independently of
private activity. V1 data is excluded without
Message ordering/proximity reconstruction. Category assignment remains separate
from independently validated, explicitly approved, date-scoped aggregate release.
All production theme locks are closed. See the [domain policy](knowledge-gap-categories-proposal.md).

D8 capture-control details and the proposed external cleanup schedule are documented
in the [retention report](../bk-019-d8-retention-remediation.md). Capture blocked by
server configuration records only coarse coverage-failure metadata, never a
KnowledgeGapMark or copied question. No change to the N1 classification algorithm.


R1/R2 numeric disclosure update: publication now bounds a Conversation/month to
C_MESSAGES selected by `(created_at, pk)`, then to C_ASSISTANT answers within that
selection. Fallback uses only those selected answers. Inputs across these metrics
and the one-category histogram share one PostgreSQL statement snapshot. Private
counts are never used as disclosure gates after the noise mechanism. See the
[conditional proof, accounting and exclusions](../bk-019-r1-r2-remediation.md).
This changes Analytics contribution semantics; it does not alter turn persistence,
the formal fallback classifier, authorized Feedback, or the N2 theme gate.


N1 adds `KnowledgeGapCaptureInterval` and the internal `knowledge_gap_capture`
CLI. No private turn creates/closes/certifies an interval. Production defaults stay
off; a revision matching the recorded global deployment is necessary for capture.
Closed intervals are immutable, no enabled history is backfilled, and certification
concerns configuration stability, not individual processing completeness. See the
[operational protocol and tests](../bk-019-n1-coverage-remediation.md).


## F06 additive public identifiers

Conversation and Message retain integer PK/FK relationships for internal services,
ordering, joins, locking and Analytics. Their additional `public_id` fields are
random UUIDv4, unique/non-null/immutable after migration. Secure Chat/Widget/BK-016
v2 serializers expose those UUIDs under `id`; secure public lookups use authorized
querysets and `public_id`. No integer alias/resolver exists on secure contracts.
Unversioned BK-016 remains a legacy integer D10 exposure pending D03/F07. Feedback
keeps its internal Message FK and secondary PK, while BK-017 removes the public
Message locator. See [F06 report](../bk-019-f06-implementation-report.md).
