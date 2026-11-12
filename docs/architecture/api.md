# REST API (BK-013 / BK-014)

Clarus exposes synchronous REST under `/api/`, with trailing slashes. JSON is the
normal representation. Existing application namespaces and resource URLs remain.
PUT is supported for scoped Message Feedback; other resource updates retain their documented methods. Assistant/Document writes remain restricted to institutional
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
   `{"id":"20f1f3ce-5649-4a54-a3d5-33c4282f2cb4","assistant":{"id":12,"name":"Regimento"},"created_at":"...","updated_at":"..."}`.
6. `POST /api/conversations/20f1f3ce-5649-4a54-a3d5-33c4282f2cb4/messages/` with `{"content":"Qual é o prazo?"}`
   returns 201, for example:

```json
{
  "status": "answered",
  "user_message": {"id": "4f890169-b2ec-43df-80f7-3a3f674c2c8b", "role": "user", "content": "Qual é o prazo?", "created_at": "...", "sources": []},
  "assistant_message": {
    "id": "7fb0a58a-f1b5-473c-b025-a029ad8e2d92", "role": "assistant", "content": "O prazo é de quinze dias.", "created_at": "...",
    "sources": [{"document_id": 5, "document_name": "Regimento"}]
  }
}
```

All UUIDs above are fictional examples. Public Conversation/Message IDs are UUIDv4 strings, independent of internal integer PKs.

Questions must be strings containing non-whitespace text, at most 4000 characters.
The original text, including leading/trailing whitespace, is persisted literally.
The HTTP limit does not change the internal BK-012 service contract.

`GET /api/conversations/` lists personal history ordered by `-updated_at, -id`.
`GET /api/conversations/20f1f3ce-5649-4a54-a3d5-33c4282f2cb4/` embeds the complete message history for compatibility.
This detail response can grow significantly; use the paginated alternative
`GET /api/conversations/20f1f3ce-5649-4a54-a3d5-33c4282f2cb4/messages/`, ordered by persisted chronological order (internal PK order); UUIDs do not encode order.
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

History uses the standard pagination envelope in internal persistence order; public UUIDs must not be sorted.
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

`POST /api/v2/integration/sessions/` alone accepts
`Authorization: Integration <key_id>.<secret>` (OpenAPI `integrationAuth`). It accepts
exactly an external identity plus optional unit/department metadata and issues an
opaque one-hour session with no-store. Subsequent Conversation list/create and
message GET/POST under `/api/v2/integration/conversations/` accept only
`Authorization: IntegrationSession <token>` (`integrationSessionAuth`). No fallback
to User cookies/tokens or Widget credentials is available. The internal default
authenticator order and CSRF contract are unchanged.

External history is scoped by Integration, identity, Assistant and Institution
before lookup. Conversation create accepts only `{}`; Message POST accepts only
literal nonblank content <=4000. Standard pagination applies to lists; sources
expose document_name only. v2 provides scoped read-only Conversation detail; there are no ownership edits, arbitrary Message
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
`POST /api/v2/integration/sessions/` and protected `/api/v2/integration/...` routes with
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
| Integration | `/api/v2/integration/conversations/{conversation_id}/messages/{message_id}/feedback/` | `Authorization: IntegrationSession <token>` only |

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
`assistant: {id, name}` and derived `channel: chat|widget|integration`.
No Message locator is returned; the former `message` field was removed by F06.
**Full Message content, USER questions and Conversation history are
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


## BK-019 Analytics v4

**F08 / D-N1(a): historical read-only. New v4 publications and reservations are permanently retired.**

`GET /api/institution/analytics/?month=YYYY-MM` accepts one complete UTC month.
No month selects the latest calendar-eligible month (or the last closed month
while the first publication is not consolidated). Only `month` is accepted.
`period/start/end/assistant` and unknown/repeated parameters now return 400.
The historical v3→v4 filter contract remains readable. F08 moves the panel consumer to canonical v5.
BK-017 `/api/feedback/` and BK-018 `/api/institution/summary/` are unchanged.

Token/session authentication, active institutional admin RBAC, user and scoped
`institution_analytics` throttling (default 30/min), and `private, no-store`
headers remain. Widget/Integration tokens do not grant this access. Institution
comes from the authorized account. 401/403/429 retain existing meanings; 404
means month before configured calendar support; 503 means operational publication
failure, without private details. Gated disclosure is a normal 200 state.

Response with flags off (synthetic Feedback example):

```json
{
  "definitions_version": 4,
  "policy_version": "v4-geometric-1-<parameter-digest>",
  "month": "2026-10",
  "available_months": ["2026-10"],
  "publication": {"state": "withheld_by_policy"},
  "utilization": {
    "conversations_started": {"state": "withheld_by_policy"},
    "messages": {"state": "withheld_by_policy"}
  },
  "quality": {
    "feedback_semantics": "current_state_by_created_at",
    "feedback": {"positive": 0, "negative": 0, "total": 0, "positive_rate": null, "negative_rate": null},
    "fallback": {"state": "withheld_by_policy"}
  },
  "knowledge": {"state": "withheld_by_policy", "taxonomy_version": 2, "coverage": "partial", "themes": []}
}
```

`null` only preserves the approved undefined Feedback proportion for no ratings;
it is never used for a suppressed activity value. With flags enabled **in isolated
tests only**, the internal `analytics_monthly` command can create an immutable
publication. GET and HEAD only read committed results. A compatible publication
has state `published` plus `published_at`. Example protected values:

```json
{
  "conversations_started": {"state": "band", "code": "30_99", "approximate": true},
  "messages": {"state": "band", "code": "100_249", "approximate": true},
  "fallback": {"state": "interval", "lower_percent": 10, "upper_percent": 15, "upper_inclusive": false, "approximate": true}
}
```

These are example fields from their respective groups, not another endpoint.
Band codes: `30_99`, `100_249`, `250_499`, `500_999`, `1000_4999`, `5000_plus`.
Intervals mean `[lower%,upper%)`, except `[95%,100%]` includes 100. Both counts
and rates are post-processing of contribution-bounded, independently noised
statistics. The experimental thresholds 30/100 apply only to protected values;
insufficiency/recurrence must not be interpreted as an exact predicate of raw
activity. The fallback also checks protected uncertainty and may be unavailable
even at substantial volumes. Its 5 pp band is not a confidence interval.
A theme can only be `{category: "deadlines", state: "recurring"}` from the
controlled taxonomy, alphabetically ordered. No exact topic count/unknown/other/
residual/total is returned. Empty protected themes use `insufficient_data`.
Unknown or partial independent operational coverage uses `not_classified`;
individual classification failures never select this public state. No publication before
seven full UTC consolidation days: `not_consolidated`. Current/future months are
invalid, not an unfinished rolling window.

Historical F01 decisions (new v4 publication is now retired): (D1) an institutionally eligible
month without snapshot or release returns 200 with `publication.state=not_published`,
unavailable protected metrics and authorized live Feedback; (D2) publication is an
internal Clarus command, with no institutional write endpoint/button; (D3) the
Institution creation month is allowed and may be partial, while new publication
of a month ending at/before creation is rejected. Existing historical snapshots
remain subject to their established compatibility/masking contract.

`available_months` depends exclusively on the configured deployment calendar
(`CLARUS_ANALYTICS_FIRST_MONTH`, baseline 2026-10) and eligibility, not activity
or whether a snapshot already exists. It does not assert institutional eligibility
or publication existence. No cumulative/overlapping/arbitrary
windows or Assistant activity filters are supported. Feedback is outside the
snapshot and may change after rating edits; its own total is its only denominator.

Historical publications are unique by institution/month/definitions version. The
retired internal publisher used backend gates, Institution locks and accounting
transactions. F08 removes both its snapshot writer and lower budget reservation
writer, regardless of profile or approvals. The old CLI retains cleanup only in
effect; no invocation can produce a new v4 publication. GET/HEAD
never call a writer, reconcile a ledger, mutate retention or advance operational
history. Payload allowlist validation rejects raw/unknown fields before persistence
and response. Policy mismatch with an existing definition is withheld, never
silently recomputed. A separate persistent reservation is unique by
institution/month across ALL definitions/policies/key IDs; deletion of a snapshot
cannot permit another draw. Releases across months consume an exact cumulative
privacy budget, and a profile change cannot reset it. See the conditional proof
and exclusions in the [R1/R2 report](../bk-019-r1-r2-remediation.md).
Modern snapshots lacking verifiable accounting return a safe 503 without repair.
Genuine legacy snapshots require their existing legacy tombstone and retain uniform
thematic masking. A consumed release without snapshot remains withheld; absence
never authorizes another sample. Errors after commit leave the release consumed.
The separate activity/theme flags default off; code approval locks remain closed.
See [disclosure decision](../analytics-disclosure-decision.md) for test isolation,
retention, release requirements and residual inference, and
[opaque ID proposal](public-identifiers-proposal.md) for the preexisting blocker.

### N2 thematic publication boundary

The historical thematic authorization required independent validation and explicit
product/privacy approval in server code, plus dated approvals for every configured
Institution/Assistant domain. All production locks remain False; the domain
registry is empty. Ordinary isolated test mode is insufficient to enable themes.
Current withheld payloads identify classifier/domain policy version 2 via the
existing taxonomy_version field. V1 marks cannot aggregate; v1 theme snapshots
are masked before serialization/validation, including alternate renderers, while
Feedback and protected usage retain their definitions. Query parameters cannot
select approval, classifier version, domain or institution. The classifier change introduced no new endpoint, export or historical question
reconstruction. Later retention/privacy-accounting migrations add only scope metadata. A data-only migration records the independent v2 deployment epoch.
See the [N2 report](../bk-019-n2-remediation-report.md).


### N1 operational coverage compatibility

The thematic response shape and five state names remain unchanged. `not_classified`
represents independent operational/domain/temporal unavailability, never the
existence of a private classification-failure marker. `coverage` remains `partial`:
indicators use valid captured classifications, without a processing-completeness
claim. No error counts, interval records or private reasons enter the API.

A static `:kg-op1` publication-policy suffix is separate from the numeric profile.
Compatible prior numeric releases retain activity/fallback, while all old thematic
details are uniformly `withheld_by_policy`. Snapshot contents and consumed budgets
remain unchanged; no repeat draw is permitted for a spent month. See the
[N1 operational protocol](../bk-019-n1-coverage-remediation.md). No new endpoint,
Assistant filter or institutional permission was introduced.

## Canonical cohort Analytics v5 (D-N1(a); release disabled)

**D-N1(a), approved in F08:** v5 is canonical and consumed by the institutional panel, with no v4 fallback. The v4 snapshot and budget writers are permanently retired; historical read permissions, releases and composition restrictions remain unchanged. Contract approval does not authorize operational release.

`GET|HEAD /api/institution/analytics/cohorts/?month=YYYY-MM` uses the existing
active Institution/admin permissions, throttles and `private, no-store` policy.
Only a single `month` parameter is accepted. It performs no business writes.
The existing `/api/institution/analytics/` remains historical v4 read-only. The default panel consumes canonical v5 and does not fall back to v4.

The new explicit schema has `definitions_version=5` and separates these periods:

| Field | Period | Canonical estimand |
|---|---|---|
| `utilization.conversations_started` | `cohort_month` | Protected Conversation-volume coverage interval (`lower`, `upper`) |
| `utilization.question_intensity` | `cohort_month` | Protected proportions in `one_question_bp`, `two_to_four_bp`, `five_plus_bp` |
| `conversation_fallback` | `quarter` | Answered Conversations with at least one deterministic fallback; interval in basis points |
| `knowledge_gaps` | `quarter` | Protected themes; currently always withheld |
| `feedback` | `feedback_month` | Existing current-state Feedback by creation time, outside the cohort mechanism |

Basis points represent percentages: 10000 = 100%. The protected intensity
proportions are point estimates; they do not have the coverage guarantee of the
Conversation-volume interval. No `utilization.messages` alias exists in v5.
The fallback field is separate from the response-level v4 estimand.

States distinguish `not_published`, `not_consolidated`, `withheld_by_policy`,
`insufficient_protected_evidence` and reserved `classification_unavailable`.
Withheld fields have no numeric values. Themes are an empty array in this contract
until the independent classifier and cohort coverage requirements are resolved.

For F, `coverage_percent=95` requires
`coverage_scope=conditional_on_publication` (serializer validation and an OpenAPI
3.0 `allOf/oneOf` dependency). Publication requires all three immutable monthly
H **and** F inputs with one compatible profile and a protected quarterly H total
at least `G_F`. No F noise, interval width, raw fallback count or raw answered
count selects publication. `width_bp=upper_bp-lower_bp` reports the actual outward
rounded width, including widths above 1500 bp. The 15 pp goal is probabilistic,
under the documented volume and answered-share assumptions; it is not a maximum.
Infeasible protected cell rectangles or nonpositive lower denominators produce
the valid noninformative `[0,10000]` interval, without a selective withholding
branch. Coverage describes a defined true rate (at least one answered Conversation);
a full interval does not establish that any answer exists. When the actual
population has no answers its rate is undefined. No raw-data existence test is made.

For H, T01 is always an interval after a valid H release, including small/negative
protected totals. It includes `coverage_scope=unconditional` and the descriptive
`limited_utility` boolean (95% noise half-radius exceeds 10% of the protected
sum, or the sum is nonpositive). This warning selects no publication. Intensity
proportions require protected H sum >= `G_H`; they are estimates, not exact
percentages or confidence intervals. Both coverage fields are required together
whenever `coverage_percent` is present. Values withheld by policy stay absent.

A month with no release and still eligible is `not_published`. A consumed release
without snapshot, incompatible definitions, a month before Institution creation,
or a month before the configured profile's effective date is `withheld_by_policy`.
An incompatible quarterly profile is also withheld. Unfinished eligible periods
are `not_consolidated`; insufficient independent protected H is
`insufficient_protected_evidence`. None of these states inspects private activity.

The Conversation is the unit, with the first persisted USER defining its UTC
cohort. W=7 **elapsed** days, `[first USER, first USER+7 days)`, plus one day for
consolidation; Conversation.created_at is never substituted. A new profile can
start only on January/April/July/October 1 UTC. Previously persisted evidence is
validated under its historical rules; incompatible months are never combined.
Old snapshots and ledger entries remain unchanged. V5 verifies older snapshot
shapes and computes the corrected public result from immutable protected cells;
there is no redraw, reset, repair-on-read or new privacy cost.

P2 is the technical reference, with no production profile installed. All production
flags and code approvals remain closed. T's technical writer checks authorized
domains, certified cross-month capture coverage and monotonic event-month retention;
the API continues returning `withheld_by_policy`, `themes=[]` until F05 and a
separate code review authorize publication. D-N1(a) makes the endpoint/panel v5 canonical; its renderer displays broad F
intervals and T01 utility warnings, and distinguishes exact Feedback. v4 is historical
read-only with no new publications, even when isolated v5 gates are enabled.

See [the closure report](../bk-019-f04-closure-report.md),
[current statistical notes and formulas](../bk-019-f04-statistical-notes.md),
[reproducible utility evidence](../bk-019-f04-closure-utility.json), and
[the unexecuted production audit](../audits/bk-019-f04-legacy-read-only.sql).
The earlier [F04 report](../bk-019-f04-implementation-report.md) is historical.


### F05 — Tipos de lacunas recorrentes (divulgação desativada)

Cinco códigos temáticos são tipos de intenção, não nomes de serviços/assuntos
privados. A apresentação usa **Tipos de lacunas recorrentes**, agregada por
Institution sobre Assistentes autorizados, sem drilldown por Assistant.
Sem perguntas, atribuições individuais ou rótulos livres. O schema v5 mantém
themes vazio e withheld_by_policy; F05 não concede validação humana/liberação.

Retenção prospectiva associa o prazo ao consumidor da marca. Ausência permanente
por prazo/cobertura independente usa estados existentes, sem marcas/falhas
privadas ou escritas em GET/HEAD. kg-op2 mascara temas v1 anteriores, preservando
H/F numéricos kg-op1 e sua validação de ledger. Ver
[contratos e protocolo F05](../bk-019-f05-evaluation.md).


### F05 RR-2 — aposentadoria temática v4 aprovada

Para todo mês UTC afetado ou sem prova independente de captura completa sob
protocolo compatível, `knowledge.state="withheld_by_policy"` e `themes=[]`.
Não há total zero ou parcial. Na ausência de registro verificado de rollout,
**todos os meses v4 suportados (desde 2026-10) estão nessa faixa incerta**;
`retention_owned_from`, `retention_integrity_from` e intervalos de captura isolados
não provam quando todos os workers mudaram de protocolo. Nenhuma data é inventada.

A política mascara somente a componente temática, inclusive snapshots existentes,
sem reescrita, novo ruído, reembolso ou mudança em utilização, mensagens, fallback,
Feedback, autorização institucional ou GET/HEAD. Um eventual histórico seguro
precisaria de evidência operacional independente e revisão explícita da política,
além de todos os gates/compatibilidades já exigidos. Meses de transição são retidos
por inteiro. Compatibilidade histórica F05-R2 entre CAPTURE_REVISION continua
separada e restritiva. Essa aposentadoria não autoriza divulgação temática v5.


## F06 integrated privacy clarification (D04/D06/D08)

Differential privacy applies only to the specified protected H/F/T outputs of the
mechanism, using add/remove adjacency of one complete Conversation and its eligible
derived records. A Conversation is not necessarily one person. Under the applicable
composed mechanism, a person contributing k Conversations has a group-privacy bound
that degrades with k (for pure DP, the likelihood-ratio bound becomes exp(kε), using
the composed Conversation-level ε). This is not a person-level guarantee or a
platform-wide anonymity claim. Sessions, login, IP limits and Widget throttles are
not reliable person-level contribution bounding. F06 adds no fingerprinting,
identity matching, cross-session tracking or per-person cap. F08 assessment is pending.

Feedback (ratings, comments, timestamps, exact counts/pagination and updates) remains
exact and institution-scoped, outside DP. It may change independently of immutable
protected snapshots, without resampling H/F/T or altering ledger/budget. Removing
the BK-017 `message` locator reduces direct correlation; timestamps/comments still
permit participation inference. D04 does not constitute final production acceptance.
`last_login` is retained at existing precision and visible to authorized institution
administrators; private Conversation histories remain owner-only. Secondary
sequential IDs (User/Institution/Assistant/Document/Integration/Feedback) remain in
F06 scope D09; their lower-risk residual inference exposure is not zero.

Chat/Widget and BK-016 v2 use UUIDs; legacy BK-016 remains an open D10 dependency.
See [F06 report](../bk-019-f06-implementation-report.md). No publication gate is enabled.


## F06 public object identifiers

Chat `/api/conversations/{id}/`, nested Messages and Feedback use UUIDv4 for both
Conversation `id` and Message `message_id`; list/create/detail/turn/history output
`id` strings sourced from `public_id`. Widget Message history/turns/Feedback use
the same field, retaining existing Assistant UUID and opaque session tokens.
BK-016 v2 is `/api/v2/integration/sessions/` and
`/api/v2/integration/conversations/…`; admin Integration routes retain existing IDs.
Unversioned BK-016 is legacy integer exposure, explicitly unresolved under D03.
No secure endpoint provides an integer alias/resolver. Invalid, foreign, deleted
or numeric object IDs return uniform unavailable 404 under existing channel gates.
Authorization precedes scoped UUID lookup; no global object fetch is used.

F07 removes the unversioned `/api/integration/…` consumption routes. Only UUID v2 is routed; credentials, sessions and internal services are preserved. External ingress/cutover is not yet operationally verified. See [F07 operations](../bk-019-f07-operations-runbook.md).
