# Institutional systems integration (BK-016)

F06 secure consumption contract: **v2**, canonical UUIDv4 strings for Conversation
and Message `id` and path parameters. All UUIDs in examples are fictional.
Institution/Assistant/Integration administrative IDs retain their existing types.

**F07: the unversioned consumption contract `/api/integration/…` is retired.**
Its session, conversation, message and Feedback routes are absent, including from
OpenAPI. Only v2 accepts consumption requests. No public integer resolver, redirect,
reactivation flag or data deletion was introduced. Existing credentials/sessions and
histories keep their semantics and authorized UUID access.

No real external consumer dependency was confirmed in available repository/local
artifacts. There is no production environment. This source cutover is authorized by
the F07 briefing; it does not attest traffic blocking in inaccessible environments.
A confirmed active external dependency must stop the affected future rollout.
See the [F07 operational runbook](bk-019-f07-operations-runbook.md).

Clarus accepts employees authenticated by a trusted institutional backend without
creating Clarus accounts for them. This is a server-to-server protocol:

```text
Institutional browser → institutional backend → Clarus integration API
```

The public anonymous [Widget](widget.md) and internal [Chat](architecture/web-chat.md)
remain separate channels. Authenticated iframe embedding is not implemented.
There is no CORS configuration or supported direct cross-origin browser access.
A future authenticated iframe could receive a short-lived integration session,
never the permanent integration credential. BK-015's credential-free postMessage
contract is unchanged.

## Concepts and trust

An Integration binds exactly one Institution to exactly one of its Assistants.
Several Integrations may target the same Assistant, which may independently have
a public Widget. Public Widget publication is not required for integration use.

The institutional backend authenticates employees using its own identity system.
**Clarus does not verify employees' passwords or independently verify their identity.**
Clarus trusts this backend to assert a stable external identity. An external identity
never becomes a Django User and receives no institutional User/admin RBAC.

A long-lived machine credential authenticates that backend only to the session
exchange endpoint. A temporary opaque session authorizes conversation operations.
Conversation ownership is `(integration_id, external_user_id)`, not a temporary
session: a later session for the same exact identity can read its earlier history.
The same identity string in another Integration represents a different person
for authorization purposes. Knowledge of a Conversation ID grants no access.

## Administrator setup

Use an existing active institutional administrator through TokenAuthentication or
same-origin SessionAuthentication with CSRF. All routes below require
`IsAuthenticated`, `HasActiveInstitution` and `IsInstitutionAdmin`, including reads.
Querysets are Institution-scoped before lookup; foreign Integration IDs return 404.
Members cannot manage Integrations or credentials. DELETE and PUT are unsupported.

1. Create an Integration and select an Assistant owned by your Institution.
2. Activate the Integration, immediately or with PATCH.
3. Create a credential.
4. Store it in the institutional backend's server-side secret store.

Example requests use fictional placeholders, not usable credentials:

```http
POST /api/integrations/
Authorization: Token <administrator-token>
Content-Type: application/json

{"name":"Employee portal","assistant":12}
```

201 returns `id`, server-generated `public_id`, `assistant`, `name`, `is_active`,
`allowed_origins`, `created_at`, `updated_at`. Activation defaults to false.
Institution comes exclusively from the authenticated administrator. Supplying
Institution, UUID or other unsupported fields is rejected with 400.

```http
PATCH /api/integrations/7/
Authorization: Token <administrator-token>
Content-Type: application/json

{"is_active":true}
```

PATCH permits only `name`, `is_active`, `allowed_origins`. Institution, Assistant
and public UUID cannot be reassigned, including to the same value through PATCH.
Create another Integration to target another Assistant.

`allowed_origins` uses the existing exact-origin validation and normalization:
at most ten HTTPS origins, no paths except a terminal slash, wildcards or userinfo.
Development's existing explicit HTTP loopback opt-in also applies. This field is
**reserved configuration for a possible future authenticated iframe**. It neither
restricts nor authorizes BK-016 API calls and does not enable CORS. Origin and
Referer are not institutional authentication.

| Route | Methods | Result |
| --- | --- | --- |
| `/api/integrations/` | GET, POST | Paginated configuration list / create |
| `/api/integrations/{id}/` | GET, PATCH | Configuration / update |
| `/api/integrations/{id}/credentials/` | GET, POST | Paginated safe metadata / issue |
| `/api/integrations/{id}/credentials/{key_id}/revoke/` | POST | Irreversible revocation |

```http
POST /api/integrations/7/credentials/
Authorization: Token <administrator-token>
Content-Type: application/json

{}
```

```http
HTTP/1.1 201 Created
Cache-Control: no-store
Content-Type: application/json

{"key_id":"abc123def456","credential":"abc123def456.<fictional-secret>","created_at":"2026-10-30T12:00:00Z"}
```

Plaintext is disclosed **once**. GET lists only `key_id`, `created_at`, `revoked_at`.
Secrets cannot be retrieved later. Neither credential hashes nor session identities,
metadata or tokens are exposed by administrative configuration responses.

## Credential exchange

Only this endpoint accepts the permanent credential. It accepts no DRF User token,
Django cookie, Widget token or IntegrationSession token as a fallback.

```http
POST /api/v2/integration/sessions/
Authorization: Integration abc123def456.<fictional-secret>
Content-Type: application/json

{"external_user_id":"employee-123","metadata":{"unit":"Regional","department":"Atendimento"}}
```

```http
HTTP/1.1 201 Created
Cache-Control: no-store
Content-Type: application/json

{"token":"<fictional-opaque-session-token>","expires_at":"2026-10-30T13:00:00Z"}
```

Send exactly `external_user_id` and optionally `metadata`. Unknown fields are 400,
including `assistant_id`, `institution_id`, `integration_id`, `role`, `user` and
`conversation_id`. Scope and issuing credential are derived from authentication.
Token plaintext is returned only at issuance and never persisted. SHA-256 hashes
are stored for machine secrets and session tokens. Secrets are generated using
`secrets.token_urlsafe(32)`, key IDs using `secrets.token_urlsafe(9)` (12 characters).
Credential verification uses `hmac.compare_digest` on the computed SHA-256 digest.

Sessions have absolute one-hour expiry by default:
`CLARUS_INTEGRATION_SESSION_TTL = timedelta(seconds=3600)` in Django settings.
Deployments may override it in their settings module. Activity never extends expiry.
Repeated exchanges create distinct tokens deliberately; they do not revoke previous
sessions. A valid token is a reusable bearer credential until expiry or revocation.
**There is no replay prevention.**

## Identity and metadata

Use stable pseudonymous identifiers. Do not use or require CPF, email or another
direct identifier when a pseudonymous identifier suffices. Exact validation is
`^[A-Za-z0-9._:@-]{1,128}$`: strings only, 1–128 characters, no whitespace or control
characters. Values are preserved exactly, including case. `Employee-123` and
`employee-123` are distinct. No trimming, lowercasing, mapping to User or discovery
of other identities occurs.

Optional metadata is an object with only `unit` and `department`. Each optional
value is a string of 1–64 characters, nonblank, with no control characters.
Nested structures, arrays, numbers, unknown keys, `role`, `admin` and `permissions`
are rejected with 400 rather than ignored. Metadata is stored on its session only.
It never enters authorization, RAG filters, prompts, source metadata or logs.
Changing metadata on a later exchange changes neither ownership nor retrieval.

## Conversation consumption

All routes below exclusively accept:

```http
Authorization: IntegrationSession <fictional-opaque-session-token>
```

They recheck the token hash, expiry, revocation, Integration/Assistant/Institution
activity and internal scope consistency against the database on every request.
`request.user` remains anonymous; the trusted session is `request.auth`.

```http
GET /api/v2/integration/conversations/
Authorization: IntegrationSession <fictional-opaque-session-token>
```

200 uses standard pagination:

```json
{"count":1,"next":null,"previous":null,"results":[{"id":"20f1f3ce-5649-4a54-a3d5-33c4282f2cb4","created_at":"2026-10-30T12:01:00Z","updated_at":"2026-10-30T12:01:00Z"}]}
```

Conversations sort internally by `-updated_at, -id`; public UUIDs have no ordering meaning. All history queries filter Integration,
external identity, Assistant and Institution **before** object lookup. Internal
User and anonymous Widget histories are excluded. Unsupported scope query
parameters cannot expand access.

```http
POST /api/v2/integration/conversations/
Authorization: IntegrationSession <fictional-opaque-session-token>
Content-Type: application/json

{}
```

The body must be exactly `{}`. 201 returns `id`, `created_at`, `updated_at`.
All ownership comes from the session. After body validation, creation is limited
to 10/hour per IntegrationSession and 30/day per `(Integration, external_user_id)`.
A new session does not reset the identity's daily budget. Distinct identities and
Integrations have independent identity counters. A quota rejection returns 429
with Retry-After when available and creates no Conversation or Message, invoking
no RAG/OpenAI. Creation does not consume Assistant message quotas.
v2 also supports GET `/api/v2/integration/conversations/{id}/` for its authorized summary. No ownership edits exist.

```http
GET /api/v2/integration/conversations/20f1f3ce-5649-4a54-a3d5-33c4282f2cb4/messages/
Authorization: IntegrationSession <fictional-opaque-session-token>
```

200 returns paginated Messages in persisted chronological order (internal PK order), not UUID order. Both list endpoints accept
`page` (starting at 1) and `page_size` (default 20, maximum 100) and return
`count`, `next`, `previous`, `results`. Invalid pages return 404.

```http
POST /api/v2/integration/conversations/20f1f3ce-5649-4a54-a3d5-33c4282f2cb4/messages/
Authorization: IntegrationSession <fictional-opaque-session-token>
Content-Type: application/json

{"content":"Quais documentos preciso apresentar?"}
```

```json
{
  "status":"answered",
  "user_message":{"id":"4f890169-b2ec-43df-80f7-3a3f674c2c8b","role":"user","content":"Quais documentos preciso apresentar?","created_at":"2026-10-30T12:02:00Z","sources":[]},
  "assistant_message":{"id":"7fb0a58a-f1b5-473c-b025-a029ad8e2d92","role":"assistant","content":"Apresente os documentos indicados no manual.","created_at":"2026-10-30T12:02:01Z","sources":[{"document_name":"Manual de atendimento"}]}
}
```

201 is the normal response, also for `status: "insufficient_context"` with empty
sources and the canonical grounded insufficient-context answer. Content must be
a nonblank string of at most 4000 characters. Literal valid input is preserved.
Only `content` is accepted. Sources expose only historical `document_name`; no
Document IDs, chunk IDs, text, scores, vectors, prompts or internal User identities.

The shared `_run_turn` stores USER and activity in a short transaction, invokes
existing Assistant-scoped grounded RAG outside a transaction, then stores ASSISTANT,
source snapshots and activity in a short transaction. Session metadata and history
are not sent to RAG. There is no per-document ACL; access is to the fixed Assistant's
grounded knowledge. Retrieval/generation contracts and insufficient-evidence
behavior remain unchanged.

Technical failures retain the committed USER attempt without a fake Assistant
message. Inspect history before retrying an uncertain POST: retries can duplicate
USER attempts. There are no idempotency keys, streaming, WebSockets or LLM memory.
Concurrent turns may interleave. Conversation IDs are identifiers, never credentials.
No arbitrary Message access, external identity search or user directory is provided.

## Rotation, revocation and deactivation

At most **two active credentials per Integration** are permitted. A short transaction
locks the parent Integration before counting and creating, preventing concurrent
creations from exceeding the limit. A third active credential returns 409
`integration_credential_limit`. Rotation:

1. Create the second credential.
2. Deploy it to the institutional backend's secret store.
3. Verify its session exchange and API use.
4. Revoke the previous credential.

```http
POST /api/integrations/7/credentials/abc123def456/revoke/
Authorization: Token <administrator-token>
Content-Type: application/json

{"revoke_sessions":false}
```

`revoke_sessions` is an optional actual JSON Boolean, default false. 200 returns
safe credential metadata. Normal revocation blocks new exchanges and preserves
already-issued sessions until their own expiry/revocation. Revocation is irreversible;
a revoked credential cannot be reactivated. Repeating revocation preserves the
original timestamp.

For an incident, send `{"revoke_sessions":true}`. The credential and all sessions
issued by it are revoked transactionally. Sessions issued by other credentials
remain valid. Exchange and revocation serialize on the parent so emergency
revocation cannot miss an exchange already holding that lock. Emergency revocation
can also be applied to a previously normally revoked credential.

Setting Integration `is_active` false prevents new exchanges and existing-session
use at the next request. Assistant or Institution deactivation has the same effect.
These availability gates preserve historical Conversations. Reactivating availability
can restore unexpired sessions that were not individually revoked; it never
reactivates a revoked credential/session. Individual session `revoked_at` is enforced;
there is no public arbitrary session-management endpoint.

Authorization is checked at request/service entry. Disabling concurrently does
not guarantee cancellation of an ongoing RAG/provider operation.

## Errors and rate limits

| HTTP | Meaning / stable code |
| --- | --- |
| 400 | Standard field/non-field validation errors |
| 401 | `integration_credential_invalid` or `integration_session_invalid` |
| 404 | `integration_unavailable`, inaccessible Conversation, or invalid page |
| 409 | `integration_credential_limit` on credential creation |
| 429 | Rate limited; `Retry-After` when applicable |
| 502 | `generation_failed` |
| 503 | `retrieval_unavailable` or `generation_unavailable` |

Domain/auth errors use `{"detail":"Safe explanation","code":"stable_code"}`.
Unknown key IDs and wrong secrets produce equivalent 401s. Unavailable responses
do not distinguish whether Integration, Assistant or Institution was disabled.
Wrong-channel credentials fail closed with 401; there is no authentication fallback.
Provider-private messages never appear in API responses. Technical errors never
become `insufficient_context`.

Configure these scopes in `REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]`:

| Operation | Trusted scope | Setting | Default |
| --- | --- | --- | --- |
| Exchange | Credential PK | `integration_exchange_credential` | 60/hour |
| Exchange | Client IP | `integration_exchange_ip` | 120/hour |
| Conversation POST | Session PK | `integration_conversations_session` | 10/hour |
| Conversation POST | Integration + hash of external identity | `integration_conversations_identity` | 30/day |
| Message POST attempt | Session PK | `integration_message_attempts_session` | 60/min |
| Message POST attempt | Trusted client IP | `integration_message_attempts_ip` | 180/min |
| Message POST | Session PK | `integration_messages_session` | 10/min |
| Message POST | Integration + hash of external identity | `integration_messages_identity` | 20/min |
| Message POST | Assistant PK | `integration_messages_assistant` | 300/hour |
| Message GET/HEAD | Session PK | `integration_messages_read` | 120/min |

Exchange, Conversation creation, Message attempts and admitted Messages each
use two-phase accounting within their own group of budgets: evaluate all buckets,
then record one hit per bucket only if the whole group admits the request. A
rejection never debits, refreshes or cleans another bucket in that group. Creation
accounting occurs after body validation. No throttled operation creates a
Conversation/Message or invokes RAG/OpenAI.

Message POST has three ordered stages:

1. After authentication and permissions, apply the session/IP attempt guard before
   looking up the Conversation. Repeated invalid IDs eventually return 429 without
   further Conversation lookups. Attempt rejection writes no counters.
2. Resolve the Conversation through its full trusted Institution, Assistant,
   Integration and external identity scope. Nonexistent, other-user, foreign,
   internal User and Widget Conversations return indistinguishable 404s. These
   requests consume only admitted attempt hits, never admitted-message budgets.
3. Validate the message input, then evaluate the existing session, identity and
   Assistant message budgets. If any reject, return 429 without recording any
   admitted-message hits. If all admit, record one hit in each and invoke the turn
   service. Invalid input returns 400 without admitted-message hits.

Attempt counters are independent from admitted-message counters. A request may
consume an attempt even if it subsequently returns 400/404 or is rejected by an
admitted-message quota with 429. This is intentional; rejected message operations
do not consume other admitted-message budgets. Conversation creation has its own
budgets and never uses these message/attempt counters.

This reuses BK-015's two-phase accounting. GET has a separate per-session budget;
Integration consumption does not use generic anonymous UserRateThrottle.
The cache read/modify/write operations remain approximate under concurrency; these
limits are operational safeguards, not guaranteed spending ceilings or DDoS protection.

Use the existing production shared cache configuration. Default tests use LocMem
and require no Redis. `CLARUS_NUM_PROXIES` governs DRF client-IP extraction (default
0 ignores arbitrary X-Forwarded-For). Configure the exact trusted proxy count and
sanitize forwarding headers at the edge. Never trust arbitrary forwarded headers.


## Edge protection for authentication routes

DRF authenticates requests before running standard application throttle checks.
Invalid, malformed, unknown, incorrect, expired or revoked credentials can therefore
return 401 without consuming application quotas. This applies both to permanent
Integration credentials on `POST /api/v2/integration/sessions/` and IntegrationSession
credentials on protected `/api/v2/integration/...` routes. Message attempt guards also
require successful authentication; they do not limit invalid bearer credentials.
Clarus does not add application-layer failed-authentication throttling here.

Application throttling does not replace request-rate protection at a reverse
proxy, API gateway or WAF. Operators must protect publicly reachable authentication
routes and protected Integration API routes at the edge, covering invalid attempts
for both credential schemes before application authentication/database work.
Policies should consider shared institutional NAT gateways so a single public IP
limit does not unnecessarily block many legitimate employees. Use trusted client-IP
configuration and sanitize/overwrite forwarded headers; do not let callers select
an arbitrary identity through X-Forwarded-For. Match `CLARUS_NUM_PROXIES` to the
actual trusted proxy topology.

Monitor authentication-failure rates and unusual 401/429 patterns using sanitized
route/status aggregates. Never log Authorization headers, credentials, session
tokens, external identities or metadata. Configure gateway, WAF, access logs and
APM capture/redaction accordingly. HTTPS remains mandatory. Edge configuration is
a deployment responsibility; no proxy/WAF configuration is installed by Clarus.

## Operations, migrations and verification

Use HTTPS. Keep all credentials in Authorization headers, never URLs, query strings,
frontend bundles, analytics, exception text or logs. Do not log Authorization,
plaintext secrets/tokens, external identities or metadata. Configure gateway/APM
redaction and body/header capture accordingly. No permanent credential belongs
in the institutional browser; its backend proxies consumption requests.

`integrations.0001_initial` creates Integration, IntegrationCredential and
IntegrationSession. The following `conversations.0003` adds the protected Integration
FK, external identity, the three-owner CHECK and the composite recent-history index.
It depends on Integration creation, with no reverse app dependency/cycle. Existing
User and Widget history/messages/source snapshots are preserved without assigning
invented external identities. Cross-table equality uses trusted services and model
`clean()`, following the project's convention; internal bulk ORM writers must
preserve those invariants and Integration immutability. Owner exclusivity is also
enforced by PostgreSQL even when model validation is bypassed.

Reversing to pre-BK-016 ownership is unsafe while external Conversations exist.
A reverse guard raises `IrreversibleError` before schema changes. No automatic
history deletion, fake User mapping or destructive reverse-data migration is supplied.
Any downgrade needs an explicit reviewed retention/migration plan and backup.

Use the established disposable PostgreSQL/pgvector instance; do not point migration
tests at the native application database. Tests forbid real OpenAI clients and mock
RAG. From the repository root with test DB environment configured:

```bash
pytest backend/tests/test_integration*.py
pytest
node --test backend/tests/js/*.test.mjs
ruff check .
ruff format --check .
git diff --check
pip check
python backend/manage.py check --settings=config.settings.test
python backend/manage.py makemigrations --check --dry-run --settings=config.settings.test
python backend/manage.py spectacular --validate --fail-on-warn --settings=config.settings.test
```

The schema keeps `tokenAuth`, `cookieAuth`, `widgetAuth`, and adds `integrationAuth`
(exchange only) and `integrationSessionAuth` (consumption only). Focused tests cover
populated forward migration, guarded rollback, all owner CHECK combinations,
concurrent credential capacity, revocation/exchange lock ordering, identity/channel
isolation, sanitized failures, logging and two-phase throttle accounting. Redis
broker integration remains an optional separate suite, not a BK-016 prerequisite.

## Response Feedback (BK-017)

An institutional backend may evaluate a persisted Assistant response using its
existing temporary IntegrationSession. Permanent Integration credentials are valid
only for session exchange and cannot submit Feedback. No separate Integration chat
frontend is supplied.

```http
PUT /api/v2/integration/conversations/20f1f3ce-5649-4a54-a3d5-33c4282f2cb4/messages/7fb0a58a-f1b5-473c-b025-a029ad8e2d92/feedback/
Authorization: IntegrationSession <token>
Content-Type: application/json

{"rating":"positive","comment":"Resposta clara e útil."}
```

`rating` is exactly `positive` or `negative`. `comment` is optional plain text;
surrounding whitespace is stripped, with at most 1000 characters after stripping.
Newline/tab are allowed, other Unicode controls are rejected. Non-strings, nested
structures and unknown/ownership fields return 400. Omission replaces the previous
comment with `""`. First creation returns 201; changes and repeated identical PUTs
return 200 with `{rating, comment, created_at, updated_at}`. One row exists per
Assistant Message; there is no DELETE. No Message/Conversation/generation state is
changed, and no RAG/provider call is made.

Session authentication and availability validation run first, then the Conversation
is scoped by Institution, Assistant, Integration and external_user_id before its
Assistant Message is resolved. Missing or inaccessible Conversations/Messages and
USER targets return indistinguishable 404s, before body validation. Invalid,
expired or revoked credentials return 401 (`integration_session_invalid`), existing
availability gates return 404 (`integration_unavailable`), and 429 carries Retry-After.
Unexpected internal errors retain existing handling. Feedback belongs to the
identity-owned Conversation, so a renewed valid session for the same
(Integration, external_user_id) can see and update historical evaluations. Another
identity, another Integration with the same identity string, and another Institution
have no access. No session ID or owner claim is accepted in the body.

`GET /api/v2/integration/conversations/{id}/messages/` now includes read-only
`feedback: null` or `feedback: {rating, comment, updated_at}` per Message. Fresh turn
responses return `feedback: null`. Source fields and pagination remain unchanged.
Feedback has a pre-lookup `integration_feedback_attempts_session` guard of
**60/min per IntegrationSession**, including authenticated requests with invalid
targets or input. Its separate admitted `integration_feedback_session` budget
remains **30/min per IntegrationSession**, applied after scoped target/body
validation. A rejected attempt performs no lookup/write and returns 429 with
Retry-After. Invalid targets consume no admitted Feedback quota. It consumes no
message-attempt, generation, identity-generation or shared Assistant budgets.
No automatic retries, learning, RAG changes or analysis jobs are introduced.

Authorized institutional administrators can read Feedback comments in the tenant's
reporting API. Comments may contain personal/sensitive user information. Reporting
excludes full Assistant content, USER questions, Conversation history, external
identities and session/credential metadata; it does not grant administrators general
private Conversation access. Raw comments are never logged or sent to an LLM,
embeddings, prompts or analytics. Retention remains a future product/operations
decision. Reversing `conversations.0004_feedback` drops stored Feedback data while
preserving Conversation/Message history.


## F06 identifier and privacy boundary

`Conversation.id` and `Message.id` remain internal integer database PKs. Public
v2 `id` sources `public_id`, random UUIDv4, unique/non-null/immutable. Integer,
malformed, noncanonical and non-v4 object identifiers return uniform 404 after
normal authentication/availability gates. A UUID confers no authorization.
The same Institution, Integration, Assistant and external identity scope applies;
renewed sessions retain authorized history and existing token/revocation semantics.
No public integer-to-UUID resolver is supplied. Session tokens remain opaque.

Feedback stays exact, authorized by its channel/Institution and outside H/F/T DP.
BK-017 administrative reporting removes the Message locator; exact comments and
timestamps still permit participation inference. H/F/T adjacency protects one
complete Conversation, not a person; k Conversations can degrade the person-level
group bound with k. No person-level contribution bounding is claimed. F08 must
assess these residual risks before release. Publication gates stay disabled.
# BK-021 security supplement

See [security policy](security.md) for the shared institutional AI quota and the
120/minute per-session read budget now shared by Conversation list/retrieve/HEAD
and Message history. Credential schemes, one-hour sessions, revocation and ownership
remain unchanged. These guards do not replace authentication.
