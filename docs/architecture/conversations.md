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


## BK-019: aggregate/content policy reconciliation and quantitative Analytics

The original product boundary distinguished institutional aggregates from private
Conversation content. Later agent-authored BK-018 remediation wording extended the
restriction to all activity counts, leading to Feedback-only Analytics v1. The
current explicit product decision authorizes exact institution-level counts, with
period and authorized Assistant filters, without granting access to underlying
records. The prior subtraction incident is retained as a real residual risk:
known-account subtraction can infer other activity. Exact aggregates are not
anonymous; admin-only access, filters or arbitrary thresholds do not remove that risk.
The product decision accepts it for these limited aggregate metrics.

`/api/institution/analytics/` v2 counts Conversations started by their first
persisted USER Message, computed over full history before the window. Empty
Conversations in all three channels do not count, nor do later turns create new
starts. Persisted Messages use their own created_at and USER/ASSISTANT roles.
Technical failure can leave an initiated Conversation and USER Message without an
ASSISTANT response; counts do not reconstruct turn pairs.

`classification.py` shares is_insufficient_context and insufficient_context_predicate
across authenticated Chat, Widget, Integration and Analytics: ASSISTANT role,
sources exactly [], and content exactly INSUFFICIENT_CONTEXT_ANSWER. Existing RAG
persistence semantics and HTTP contracts are unchanged; historical rows require no
backfill. Technical failures without a response are not fallbacks. Generated
uncertainty with sources is not a fallback. The Analytics SQL predicate examines
content for static equality but never selects or serializes individual text.

Fallback count and insufficient_context_count describe the same persisted event;
one conditional aggregate calculates it. Fallback rate uses ASSISTANT Messages in
the same UTC window/Assistant scope, null when no answers exist. Feedback remains
current-state ratings selected by Feedback.created_at and uses only Feedback as its
denominator. Separate aggregates prevent Feedback/Message join multiplication.

T01/T02/T03/T04/T06/T07/T08 are implemented for the quantitative product contract.
T05 is PARTIAL: Level 1 insufficient-context counts delivered; Level 2 concrete
knowledge-gap themes deferred. There is no reliable persisted question–answer FK
under concurrent turns or normalized topic data. Analytics does not read/classify
USER text, cluster themes, embed questions or use an LLM. Future themes require
separate product/privacy approval for classification and retention. Individual
question/answer text and identities remain outside the authorized scope.

No per-user/session/external-identity/channel breakdowns, daily series, histories,
exports or drilldown are introduced. Three-way ownership, personal-history
querysets, Feedback uniqueness and source snapshots remain intact. In particular,
`/api/institution/summary/` remains an operational summary with no Conversation or
Message queries; its privacy tests remain unchanged.
See [the reconciled administration guide](../institutional-administration.md).
