# REST API (BK-013 / BK-014)

Clarus exposes synchronous REST under `/api/`, with trailing slashes. JSON is the
normal representation. Existing application namespaces and resource URLs remain.
PUT is unsupported. Assistant/Document writes remain restricted to institutional
admins; members and admins may create and use their own Conversations.

## Authentication and workflow

1. `POST /api/auth/token/` with `{"email":"member@example.com","password":"fictional-password"}`
   returns `{"token":"<token>"}`. Login is public and IP throttled.
2. Send `Authorization: Token <token>` on subsequent requests. This is Token
   authentication, not Bearer/JWT. TokenAuthentication remains first, preserving
   anonymous 401 responses with `WWW-Authenticate: Token`. The same-origin browser
   Chat additionally uses SessionAuthentication with Django's session cookie and
   CSRF validation on unsafe methods; it never handles API tokens.
3. `GET /api/me/` returns the current User. `POST /api/auth/logout/` invalidates the
   token and returns 204 for token clients. Session-authenticated logout clears
   only the current browser session, requires CSRF, and preserves persistent tokens.
   Browser login/logout routes are `/login/` and POST `/logout/`; see [Web Chat](web-chat.md).
4. `GET /api/assistants/` lists institutional Assistants in the pagination envelope.
5. `POST /api/conversations/` with `{"assistant":12}` returns 201:
   `{"id":31,"assistant":{"id":12,"name":"Regimento"},"created_at":"...","updated_at":"..."}`.
6. `POST /api/conversations/31/messages/` with `{"content":"Qual é o prazo?"}`
   returns 201, for example:

```json
{
  "status": "answered",
  "user_message": {"id": 21, "role": "user", "content": "Qual é o prazo?", "created_at": "...", "sources": []},
  "assistant_message": {
    "id": 22, "role": "assistant", "content": "O prazo é de quinze dias.", "created_at": "...",
    "sources": [{"document_id": 5, "document_name": "Regimento"}]
  }
}
```

Questions must be strings containing non-whitespace text, at most 4000 characters.
The original text, including leading/trailing whitespace, is persisted literally.
The HTTP limit does not change the internal BK-012 service contract.

`GET /api/conversations/` lists personal history ordered by `-updated_at, -id`.
`GET /api/conversations/31/` embeds the complete message history for compatibility.
This detail response can grow significantly; use the paginated alternative
`GET /api/conversations/31/messages/`, ordered by ascending message ID.
Conversation collection supports GET/POST, detail supports GET, and messages support
GET/POST, with HEAD/OPTIONS where applicable. No conversation or message edit/delete
operations or standalone message resource exist.

## Pagination and filtering

Assistant, Document, Conversation and Conversation-message lists use:

```json
{"count": 42, "next": "http://localhost/api/conversations/?page=2", "previous": null, "results": []}
```

`page` starts at 1, the default page size is 20, and `page_size` can request up to
100 (larger values are capped). Invalid pages use DRF's 404 response. Details,
file downloads, processing actions and message-send responses are not paginated.
This changes the previous raw-array list contract; clients must read `results`.
Assistant and Document ordering remains ascending ID.

`GET /api/conversations/?assistant=12` filters within the existing personal scope.
Malformed integer input returns 400. A foreign Assistant ID yields an empty list.
Unsupported `user`/`institution` query parameters cannot change ownership.

## Isolation and metadata

Token identity supplies User and Institution. Tenant headers, body ownership fields
and query ownership parameters are never authorization sources. Both roles have
personal Conversation access only; an admin cannot read another member's history.
Missing, foreign-tenant and same-tenant other-user Conversations all return 404.
Missing/invalid tokens and inactive Users return 401. Users without Institution or
with inactive Institution receive 403.

Sources expose only historical document ID/name snapshots. Chunk IDs, embeddings,
scores, token usage, model/provider metadata and system prompts are hidden from
Conversation responses. BK-018 also restricts administrative Assistant API fields
to institutional admins; see the compatibility note below.

## Errors and functional results

DRF's standard exception handler remains in use. Authentication/permission errors,
404s, field validation errors and 429s retain their normal DRF representation.
Existing Document error codes remain intact. New domain failures use
`{"detail":"Safe explanation","code":"stable_machine_code"}`:

| Failure | HTTP | Code | USER persistence |
| --- | --- | --- | --- |
| Missing/foreign Assistant on creation | 400 | `assistant` field error | None |
| Inactive Assistant at entry | 409 | `assistant_inactive` | None |
| Embedding/retrieval unavailable | 503 | `retrieval_unavailable` | Preserved |
| Transient generation failure | 503 | `generation_unavailable` | Preserved |
| Other expected generation failure | 502 | `generation_failed` | Preserved |

Provider-private messages are never included. Unexpected technical exceptions
propagate through Django/DRF rather than becoming fake Assistant responses.

Insufficient context is a successful 201 with `status: "insufficient_context"`,
empty sources and the canonical answer:
`Não encontrei informação suficiente na documentação disponível.`
An answered result has selected sources. The HTTP layer derives the status from
this BK-011 invariant and the canonical constant; it does not classify arbitrary
natural-language answers.

## Persistence, retries and timeouts

Sending delegates to `turns.ask`: USER and activity commit first, RAG runs outside
transactions, then ASSISTANT and its sources commit atomically. Technical failure
leaves USER without ASSISTANT. There is no enclosing request transaction.

**There is no idempotency key or automatic HTTP retry.** Client retries may create
duplicate USER messages. A failed request, including HTTP 503, does not mean the
USER message was rolled back. Clients should retrieve history and communicate the
uncertain outcome before retrying. Concurrent turns may interleave.

The generation boundary has a finite timeout, and query embedding also adds latency.
Reverse proxy and application-server timeouts must account for this synchronous
path; no single timeout value is universally sufficient.

## Rate limits and deployment

Authenticated requests use DRF UserRateThrottle at 120/min per User. Login uses
ScopedRateThrottle (`auth`) at 5/min per client IP. Message POST adds an independent
10/min per-User `conversation_messages` counter; GET messages has only the normal
user limit. Rejections return 429 with standard Retry-After when available and
occur before handlers: no turn-service, RAG or Message write runs for rejected POST.

`CLARUS_NUM_PROXIES` is a non-negative integer, default 0 for direct local access.
At 0, DRF ignores untrusted X-Forwarded-For for client identity. Operators must set
the exact trusted proxy count matching the deployment topology, and proxies must
sanitize/overwrite untrusted forwarded headers. Wrong configuration can allow
spoofing or group unrelated clients into one bucket. No custom IP parsing is used.

Production requires nonblank `CACHE_URL`, using Django's native RedisCache and the
existing Redis Python dependency. Use a separate Redis logical database/namespace
from the Celery broker, e.g. cache DB 1 versus broker DB 0. Celery configuration is
unchanged. Development and tests use LocMem; tests clear their isolated cache.

These are initial application safeguards. DRF cache operations are not strict atomic
distributed rate limiting and have concurrency races. They do not provide DDoS,
distributed brute-force or coordinated multi-IP abuse protection.

## OpenAPI

With `API_DOCS_ENABLED`, `/api/schema/` serves OpenAPI and `/api/docs/` serves Swagger
UI. Development/test settings enable both; production disables both by default.
Swagger assets are served through the package's default CDN integration. Token
security describes `Authorization: Token <token>`. File upload is multipart and
file download is binary, while Document processing returns 202. Generate and validate
with `python manage.py spectacular --file schema.yaml --validate --fail-on-warn`.

## Public Widget API (BK-015)

A separate boundary under `/api/widget/<public_id>/` uses no institutional
TokenAuthentication, browser session cookies or CSRF login. Public POST `sessions/`
returns 201 `{token, expires_at}` once. GET/POST `messages/` requires
`Authorization: Widget <token>` (OpenAPI `widgetAuth`). request.user stays anonymous;
a dedicated permission requires a valid WidgetSession in request.auth. There is no
credential fallback, public CRUD, caller-supplied Conversation ID or public download.

History uses the standard pagination envelope in ascending Message ID order.
Public Message fields are id, role, content, created_at and sources; each source
contains document_name only. POST accepts only nonblank literal content <=4000
characters and returns 201 with status + user_message + assistant_message, including
normal insufficient_context. No internal Assistant/Conversation/Document IDs,
chunks, prompts or hashes appear. The session-creation response alone has the token.

Invalid sessions return 401 (`session_invalid`/`session_expired`, Widget challenge).
Unavailable publication/activity or a token on another Assistant route returns safe
404 `widget_unavailable`. POST validation is 400, throttles 429, retrieval 503 and
generation 502/503; provider details remain sanitized. Expiry is absolute 24h.
Unpublishing stops subsequent reads/writes without deleting history. The shared
turn pipeline preserves USER-before-RAG and atomic response/source persistence.
The browser never automatically retries an uncertain POST.

Independent Widget throttles apply before persistence/provider work: sessions/IP
20/hour; messages/session 6/minute; messages/IP 30/minute; messages/Assistant
300/hour. History GET/HEAD additionally has an independent 120/minute per-session
`widget_messages_read` limit, with 429/Retry-After. Message POST evaluates all three
budgets before recording any hit; a throttle rejection consumes none of them.
They reuse the existing cache and trusted proxy-count IP handling and
are approximate under concurrency. Browser framing uses dynamic CSP with an exact
origin allowlist, not CORS or API authorization. Internal Token/Session behavior,
CSRF, RBAC and personal Conversation scoping above remain intact.
See [integration, security and operations](../widget.md) for deployment and smoke tests.


## Authenticated institutional API (BK-016)

[Institutional integrations](../integrations.md) add a separate server-to-server
channel. Administrator-only `/api/integrations/` GET/POST and `/{id}/` GET/PATCH use
the existing Token/Session authentication, active Institution and admin permission.
Their querysets and Assistant choices are Institution-scoped. There is no DELETE.
Credential GET/POST and POST revoke actions live under the scoped Integration;
metadata listings cannot reveal secret hashes, sessions or external identities.

`POST /api/integration/sessions/` alone accepts
`Authorization: Integration <key_id>.<secret>` (OpenAPI `integrationAuth`). It accepts
exactly an external identity plus optional unit/department metadata and issues an
opaque one-hour session with no-store. Subsequent Conversation list/create and
message GET/POST under `/api/integration/conversations/` accept only
`Authorization: IntegrationSession <token>` (`integrationSessionAuth`). No fallback
to User cookies/tokens or Widget credentials is available. The internal default
authenticator order and CSRF contract are unchanged.

External history is scoped by Integration, identity, Assistant and Institution
before lookup. Conversation create accepts only `{}`; Message POST accepts only
literal nonblank content <=4000. Standard pagination applies to lists; sources
expose document_name only. There is no external detail CRUD, arbitrary Message
lookup, identity search, or admin capability. Session validity and availability
are checked in the database on every request. Identity and metadata never establish
User roles or influence RAG.

Credential errors are safe 401 `integration_credential_invalid`; ended/invalid
sessions use 401 `integration_session_invalid`; availability uses indistinguishable
404 `integration_unavailable`. Validation, inaccessible history, throttling and
provider failures use 400/404/429/502/503 with the established persistence contract.
Exchange limits are credential 60/hour and IP 120/hour. Conversation creation,
after body validation, has separate session 10/hour and Integration+identity 30/day
budgets. A new session does not reset the daily identity budget.

Message POST first checks attempt budgets (session 60/min, trusted IP 180/min),
then resolves the authorized Conversation and validates content. Only then does
it check admitted-message budgets (session 10/min, Integration+identity 20/min,
Assistant 300/hour). Inaccessible IDs return 404 without admitted-message hits;
repeated invalid IDs eventually reach attempt-guard 429 before further lookups.
An admitted-budget rejection may still consume an attempt. Each budget group
uses BK-015 two-phase accounting: rejection writes none of that group's buckets.
No throttled operation invokes persistence/RAG. Message GET/HEAD remains session
120/min. Limits use existing cache/proxy configuration and remain approximate
under concurrency; they are not financial spending ceilings.

DRF authentication precedes standard throttle checks. Invalid permanent or session
credentials can return 401 without application quota consumption. Protect
`POST /api/integration/sessions/` and protected `/api/integration/...` routes with
reverse-proxy/API-gateway/WAF request limits, using trusted client IPs, considering
shared institutional NAT and monitoring sanitized failure rates. HTTPS is mandatory.
See the guide's edge-protection section; no failed-authentication limiter or edge
configuration is implemented in the application.

No CORS or authenticated iframe is implemented. Institutional browsers use their
own backend as proxy; permanent credentials remain server-side. See the guide for
exact schemas, examples, revocation, rotation, migration and operational caveats.

## BK-017: response Feedback and institutional reporting

Use full-replacement PUT for a persisted Assistant Message:

| Channel | Route | Authentication |
| --- | --- | --- |
| Chat | `/api/conversations/{conversation_id}/messages/{message_id}/feedback/` | Internal Token or Session; session requests require CSRF |
| Widget | `/api/widget/{public_id}/messages/{message_id}/feedback/` | `Authorization: Widget <token>` only |
| Integration | `/api/integration/conversations/{conversation_id}/messages/{message_id}/feedback/` | `Authorization: IntegrationSession <token>` only |

```json
{"rating":"positive","comment":"Resposta clara e útil."}
```

Rating is `positive` or `negative`. Comment is optional plain text, stripped and
limited to 1000 normalized characters; newline/tab are permitted. Omission clears
the previous comment. Objects, arrays, non-strings, prohibited controls and unknown
fields (including owner/tenant/message claims) return 400. Ownership is never taken
from the body. Credential validation and scoped Conversation/Assistant Message
lookup precede body validation. Missing, inaccessible, cross-owner/tenant and USER
targets have the same 404. Existing channel availability errors are preserved;
Chat permits historical responses of an inactive Assistant. Invalid credentials
return 401, internal inactive-Institution permissions return 403, and throttled
requests return 429 with Retry-After. Unexpected errors use existing 500 handling.

Creation returns 201; update and identical repeated PUT return 200, preserving one
row. Both return `{rating, comment, created_at, updated_at}` without an ID or owner
fields. GET message history adds read-only `feedback: null` or
`feedback: {rating, comment, updated_at}`. Internal message POST preserves BK-013 compatibility: unsupported fields, including
`feedback`, are ignored and cannot write Feedback. Widget and Integration message
POST retain their existing exact-field validation. There is no Feedback DELETE or automatic retry.

| Feedback quota | Default |
| --- | --- |
| `widget_feedback_attempts_session` per WidgetSession | 60/min |
| `widget_feedback_attempts_ip` per trusted IP | 120/min |
| `integration_feedback_attempts_session` per IntegrationSession | 60/min |
| `conversation_feedback` per internal User | 30/min, plus existing global User throttle |
| `widget_feedback_session` per WidgetSession | 30/min |
| `widget_feedback_ip` per trusted client IP | 60/min |
| `integration_feedback_session` per IntegrationSession | 30/min |

Authenticated Widget/Integration Feedback attempts are checked before target lookup,
including requests that later return 400/404. Widget attempt buckets use two-phase
accounting; a rejection does not debit another attempt bucket. Admitted Feedback
budgets remain separate and are checked after scoped target and body validation.
Widget session/IP admission uses BK-015 two-phase accounting: rejection writes
neither bucket. No Feedback operation consumes message-generation, attempt or
shared Assistant RAG budgets. Existing proxy trust and approximate cache-accounting
concurrency caveats apply; no new cache service is required.

`GET /api/feedback/` and `GET /api/feedback/{id}/` require an internal authenticated
institutional administrator with an active Institution. Members receive 403;
Widget/Integration credentials cannot access reporting. Querysets begin with the
administrator's Institution filter; foreign detail IDs return 404. StandardPagination
and `-updated_at, -id` ordering apply. Optional filters are `?assistant=<integer>`
and `?rating=positive|negative`; malformed values return 400. Assistant filtering
never broadens Institution scope.

Output contains `id`, `rating`, `comment`, `created_at`, `updated_at`,
`assistant: {id, name}`, derived `channel: chat|widget|integration` and evaluated
`message` ID. **Full Message content, USER questions and Conversation history are
excluded**, as are evaluator identity, email, session, tokens and provider metadata.
Comments intentionally reach authorized institutional admins and may contain
sensitive/personal data. Treat them accordingly. They are never logged raw or sent
to an LLM/analytics pipeline. Retention policy is a future product/operations decision.

## BK-018 institutional operations

- `GET /api/institution/summary/`: admin-only, scoped, no-store/no server cache.
  Only `assistants` and `integrations` (total/active/inactive), `documents`
  (total/status counts and actionable processing indicators), `feedback_30_days`
  (authorized positive/negative/total), `attention`, `stuck_after_minutes`.
  The former `conversations` object and its policy/window/channel/count/disclosure
  fields are removed. No Conversation/Message queries, activity counts/timestamps,
  owner counts, thresholds or reconstructable proxies. Unpublished Widget alone
  is not an attention condition; its configuration remains visible to admins.
- `GET/POST /api/institution/users/`, `GET/PATCH /api/institution/users/{id}/`:
  strict account fields, derived Institution, no DELETE. Creation returns safe
  `user` and `invitation.status=handed_off|delivery_unconfirmed`; no token/URL.
- `POST /api/institution/users/{id}/invite/`, body `{}`: eligible first-access
  invitation resend to registered email, rate limited and no-store. Existing
  passwords cannot be reset with this operation.
- Document list supports combined `status` and positive-64-bit `assistant`
  filters; invalid filters return 400. Pagination/order/read permissions persist.
- Assistant reads now separate admin configuration from member selection data.
  Members no longer receive system_prompt or Widget administrative settings.
  OpenAPI AssistantRead documents both role-specific response shapes; writes
  and independent public Widget configuration and IntegrationSession remain unchanged.
  **Intentional potentially breaking read-contract change:** previously exposed
  member fields `system_prompt`, `widget_enabled`, `widget_allowed_origins`,
  `widget_primary_color`, `widget_greeting` are now absent. Use an already
  appropriately authorized institutional admin account for configuration or an
  approved integration surface. Do not promote members as a workaround; there is
  no alternate member endpoint exposing administrative configuration.

User deactivation durably revokes old Django sessions, pending invitations and
DRF Tokens. Reactivation requires fresh login or a fresh eligible invitation;
it does not restore old credentials. See the security migration/rollout notes in
[institutional administration](../institutional-administration.md).

Token then SessionAuthentication order persists. Browser mutations require CSRF.
New management routes require IsAuthenticated + HasActiveInstitution +
IsInstitutionAdmin. Role/deactivation conflicts use stable 409 codes
`self_modification_forbidden` and `last_institution_admin`; ineligible invitations
use `invitation_ineligible`. Foreign objects are 404 and authority/unknown input
fields are 400. Email uniqueness rejection is generic even across tenants.
Full fields, privacy policy and operational setup:
[institutional administration](../institutional-administration.md).


## BK-019 Analytics v2 — authorized quantitative scope

`GET /api/institution/analytics/` retains Token/SessionAuthentication,
IsAuthenticated + HasActiveInstitution + IsInstitutionAdmin, read-only methods,
private/no-store and no result cache. The dedicated per-User institution_analytics
throttle defaults to 30/min (`CLARUS_ANALYTICS_RATE`), alongside the global throttle.
Errors remain 400 filters, 401 authentication/inactive User, 403 permissions/inactive
Institution, 404 missing or foreign Assistant, 429 limit with Retry-After.

Parameters are unchanged: period=7d|30d|90d (default 30d), or paired inclusive UTC
start/end YYYY-MM-DD dates up to 366 calendar days, plus optional institution-owned
positive 64-bit Assistant ID (including inactive Assistants). Presets include today
and N-1 prior UTC dates; the exclusive end is tomorrow midnight. Unknown/duplicate
parameters, malformed/future/reversed dates and mixed period/custom dates return
400. Future start/end errors attach to their respective fields. Foreign and
nonexistent valid Assistant IDs share the same 404. Authority is never client-selected.

Exact response shape:

```text
{
  definitions_version: 2,
  window: {start: UTC ISO datetime, end_exclusive: UTC ISO datetime, timezone: "UTC"},
  scope: {assistant_id: integer | null},
  conversations: {started: integer >= 0},
  messages: {total: integer >= 0, user: integer >= 0, assistant: integer >= 0},
  feedback: {
    positive: integer >= 0, negative: integer >= 0, total: integer >= 0,
    positive_rate: number [0, 1] | null, negative_rate: number [0, 1] | null
  },
  knowledge: {
    fallback_count: integer >= 0, fallback_rate: number [0, 1] | null,
    insufficient_context_count: integer >= 0
  }
}
```

All metrics share [start,end_exclusive), using metric-specific timestamps:
Conversation start is the earliest persisted USER Message over full history, not
Conversation.created_at. Empty/ASSISTANT-only Conversations do not count; subsequent
turns in old Conversations do not count as new starts. Messages use their own
created_at, total=user+assistant; failures can leave USER without ASSISTANT.

Feedback retains its exact v1 semantics: current ratings of Feedback initially
created in the window, with rating/total Feedback denominators and no immutable
rating-event history. Unrated Messages are not negatives. Feedback is voluntary.

The shared Conversations classifier requires ASSISTANT role, sources=[] and exact
INSUFFICIENT_CONTEXT_ANSWER content. Analytics compares this known constant inside
SQL, without SELECTing individual content. Fallback uses Message.created_at and
fallback_rate=fallback_count/messages.assistant. No ASSISTANT denominator means
null. insufficient_context_count aliases the same count, with no duplicate query;
it indicates quantitative insufficient context, not missing question themes.
All rates are numeric fractions rounded half-even to four decimal places.
Feedback rates are null when no Feedback exists.

Three separate institution-scoped aggregates avoid Message/Feedback join fan-out;
optional Assistant validation adds one lookup. Message scope follows Conversation's
Institution; Feedback uses its direct Institution and validates related ownership.
No comments/content/identities/source snapshots are selected into Analytics output.
No new models, migrations, indexes, caches, providers or background infrastructure.

Product-policy reconciliation: the original aggregate-versus-content distinction
is restored by explicit authorization of exact institution/Assistant/period counts.
Later BK-018 remediation wording had prohibited all volumes and produced Feedback-only
v1. The subtraction incident remains real: exact counts can reveal activity through
known-account subtraction, narrow windows or overlapping filters. This residual risk
is explicitly accepted, not eliminated; counts are not anonymous and admin-only access
or minimum group thresholds do not guarantee anonymity.

There is no per-user/session/external-identity/channel breakdown, daily series,
record drilldown, transcript or private question/answer access. Ownership APIs and
`/api/institution/summary/` remain unchanged; that operational summary still does not
query Conversation/Message activity. T01–T04/T06–T08 are delivered quantitatively.
T05 is PARTIAL: quantitative insufficient context implemented; concrete themes deferred
pending separately approved classification/retention/privacy design. No topic mining.
See [the reconciled product policy](../institutional-administration.md).
