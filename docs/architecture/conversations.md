# Conversations (BK-012 / BK-013)

## Domain and ownership

`apps.conversations` persists personal institutional history. Conversation owns
Message children and associates one User with one fixed Assistant. Conversation
has required direct Institution, User and Assistant foreign keys. Their Institution
identities must align. Trusted scoped creation and `Conversation.clean()` enforce
this cross-table invariant; it is not a local database CHECK. Internal ORM callers
must preserve it. No exposed surface can change any ownership field. No Django
Admin registration is provided.

Message is an explicit narrow exception to direct Institution ownership: it is a
strict child with no independent lifetime or addressable endpoint. Every read
starts at a Conversation scoped by both Institution and User. This exception is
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
