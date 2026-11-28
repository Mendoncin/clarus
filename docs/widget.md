# Public Widget (BK-015)

Clarus provides a small loader and an isolated iframe chatbot. Visitors need no
Clarus account. The public Widget has its own API and anonymous credentials; the
institutional Chat and its Token/Session authentication remain unchanged.

## Publish an Assistant

An institutional admin can PATCH the existing Assistant API (members cannot write):

```json
{
  "is_active": true,
  "widget_enabled": true,
  "widget_allowed_origins": ["https://www.institution.example"],
  "widget_primary_color": "#245B48",
  "widget_greeting": "Olá! Como posso ajudar?"
}
```

The Institution must also be active. All Assistants start unpublished. Retrieve
the server-generated `public_id` from the authenticated Assistant API or internal
Django Admin. It is an immutable UUID used in public URLs, **an identifier, not an
authentication secret**. The internal integer PK is not used in the snippet or
Widget configuration. Internal Django Admin remains an operational surface for
Clarus staff; institutional administrators use the existing institution-scoped API.

**Publishing an Assistant may expose the names of its source Documents in visitor
responses.** Administrators must ensure those names are suitable for public
disclosure. Publication does not enable public file downloads or a Document-content
API. Answers may quote or summarize the Assistant's knowledge, so publish only
Assistants whose knowledge is suitable for visitors. Sources show historical names
only, without Document IDs, chunk IDs or download links.

## Integrate

Replace the hostname and UUID below with your Clarus deployment and public UUID:

```html
<script
  src="https://clarus.example.org/static/widget/loader.js"
  data-assistant="ASSISTANT_PUBLIC_UUID"
  async
></script>
```

The stable path is `/static/widget/loader.js`; `defer` and normal script loading
also work. The loader derives the Clarus origin from its own script URL and creates
`/widget/<public_id>/`. Repeated snippets for the same UUID create one iframe.
No session credential belongs in this snippet. No framework, npm install, bundler,
CDN or CORS configuration is needed. The iframe calls `/api/widget/` on its own
Clarus origin, with `credentials: "omit"`.

The host's CSP must permit Clarus in `script-src` and `frame-src` (or the applicable
fallback directives). The loader uses minimal inline iframe positioning through
the CSSOM; host policies and scripts must permit that positioning. It never changes
host body styles or scrolling. Host CSS cannot normally reach iframe buttons and
messages. A hostile host script can remove, cover or replace the iframe. Isolation
of credentials depends on **different origins**: deploying the host and Clarus on
the same origin removes that browser boundary. Do not serve untrusted host scripts
from the Clarus origin.

## Allowed embedding origins

Register exact `scheme://host[:port]` origins, at most 10. Schemes and hostnames are
lowercased, IDNs use punycode, default ports and root slashes are normalized away,
and duplicates are removed. Paths, credentials, queries, fragments, wildcards and
URL patterns are rejected. **An empty list blocks all iframe embedding.**

Production accepts HTTPS only. Development can explicitly set
`CLARUS_WIDGET_ALLOW_HTTP_LOOPBACK=1` with development settings (`DEBUG=True`) to
allow HTTP localhost/loopback origins, e.g. `http://localhost:8081`. It never permits
HTTP on arbitrary hosts. HTTP origins are rejected when DEBUG is false, even if the
flag is set. The API and Django Admin/model validation share the same validator.
Changing the allowlist updates the iframe's dynamic native Django CSP
`frame-ancestors`. The HTML is not cached and only this view is exempt from
`X-Frame-Options: DENY`; `/chat/` and Admin retain their protections.

`frame-ancestors` controls browser framing, **not API authentication**. A non-browser
HTTP client can call the public API without obeying framing policy. Origin and
Referer are never proof of authorization. The allowlist is not a bot or spending
control and does not prevent top-level navigation to the public frame.

## Branding and interface

The Assistant name is the displayed identity. `widget_greeting` is plain text, at
most 500 characters; blank uses a Portuguese default. `widget_primary_color` accepts
an empty value or `#RRGGBB`; blank uses Clarus green. The frontend chooses black or
white foreground by relative luminance for readable contrast. This is not a claim
that all possible content/layout combinations are accessibility certified.
There is no HTML, Markdown, custom CSS/JS or logo upload. Answers, questions,
greetings and source names are rendered with text DOM APIs.

The panel opens/closes with keyboard-accessible controls, shows pending sends and
safe errors, supports 320px/375px viewports, scrollable messages, and earlier-history
loading. Only one send is pending in each Widget instance.

## Anonymous sessions and public API

Loading the iframe, opening it, or reading its greeting creates no database session.
The first valid question creates a session before sending the message. The response
returns the plaintext token once. Only its SHA-256 hash is stored by Clarus.

| Method and path | Authentication | Success |
| --- | --- | --- |
| `POST /api/widget/<public_id>/sessions/` | None | 201 `{token, expires_at}` |
| `GET /api/widget/<public_id>/messages/` | `Authorization: Widget <token>` | 200 paginated Messages |
| `POST /api/widget/<public_id>/messages/` | `Authorization: Widget <token>` | 201 `{status, user_message, assistant_message}` |

Message POST accepts only `{"content":"Sua pergunta"}`: a nonblank string of at
most 4000 characters, preserved literally. No ownership input is accepted. History
uses the existing pagination envelope (`count`, `next`, `previous`, `results`),
ascending Message ID, default 20/max 100 per page. Message fields are `id`, `role`,
`content`, `created_at`, `sources`; each source contains only `document_name`.
No public Conversation ID is returned or accepted.

Missing, malformed, expired or revoked credentials return 401 with `session_invalid`
or `session_expired` and `WWW-Authenticate: Widget`. A valid token on a different
Assistant's route returns 404. Missing, unpublished or inactive Assistants, and
inactive Institutions, share 404 `widget_unavailable`. These checks run on every
request and again before a turn; unpublishing stops subsequent requests without
deleting history. Invalid input is 400; limits return 429 with Retry-After. Expected
retrieval failures return sanitized 503; generation returns 502 or 503. An
`insufficient_context` answer is a normal 201, without a general-knowledge fallback.
Unexpected internal failures remain server errors, never fake Assistant messages.

A session owns exactly one Conversation for one Assistant and Institution. It is
not a User, accepts no institutional token/cookie fallback, and cannot access the
internal Conversation API. Internal members/admins cannot read anonymous history
through their personal Conversation endpoints. Tokens expire **24 hours after
creation**, with no sliding renewal. Operators can revoke a session by setting its
`revoked_at` through a trusted server-side operation; no public revocation endpoint
is supplied. Expired sessions remain in the database: automatic retention/cleanup
is deferred.

The iframe retains `{token, expires_at}` under `clarus-widget:<public_id>` in its
own localStorage when available; all access is guarded and falls back to memory.
The credential never goes in the host page, URL, query string, postMessage or API
history. Browser privacy/storage partitioning may prevent persistence or isolate
it by embedding site. A lost credential cannot recover old anonymous history.
A stolen token authorizes that Conversation until expiry/revocation/publication
withdrawal. Secure Clarus against XSS, avoid logging Authorization headers in
application/proxy telemetry, and protect database backups. The host normally cannot
read cross-origin iframe storage; the visitor/browser itself can inspect it.

## Delivery and concurrency

A valid send immediately shows a temporary USER bubble labeled **envio pendente**.
It is local presentation state, not proof that a Message was persisted. Successful
responses replace it with persisted Messages, deduplicated by backend ID. Known
rejections remove the temporary bubble and preserve the draft. Uncertain session
creation removes it and retains the conservative new-conversation warning.

There is **no automatic retry of any POST**. An uncertain session-creation failure
may leave an empty Conversation whose token was never received. The question is
preserved and a deliberate **Nova conversa** action enables a new attempt.

For uncertain message delivery (network/timeout/server error/unreadable success),
the question stays in the composer, the UI reloads authoritative history when its
token remains valid, deduplicates persisted IDs, and warns before any deliberate
resend. A USER Message may already be stored without an ASSISTANT response. 429
shows Retry-After without retry; 401 clears the credential and requires **Nova
conversa**, without replaying the question. A 404 makes the Widget unavailable.

The shared BK-012 turn pipeline commits USER + activity, runs RAG outside database
transactions, then commits ASSISTANT + sources + activity. Concurrent sends from
other tabs/instances may interleave. There is no idempotency or Conversation lock.
A publication change during an already-running provider call does not cancel that
call; checks protect entry to subsequent requests/turns.

## Limits and deployment

| Scope | Initial configurable rate |
| --- | --- |
| Session creation / client IP | `widget_sessions`: 20/hour |
| Message submissions / WidgetSession | `widget_messages_session`: 6/minute |
| Message submissions / client IP | `widget_messages_ip`: 30/minute |
| Message submissions / Assistant | `widget_messages_assistant`: 300/hour |
| History reads / WidgetSession | `widget_messages_read`: 120/minute |

Configure `REST_FRAMEWORK.DEFAULT_THROTTLE_RATES` in deployment settings. Checks run
before session creation, Message writes, embeddings or generation. Message POST
admission first evaluates all three buckets without writing; only if all permit
are session, IP and Assistant hits recorded. A throttle-rejected POST does not
consume any of those budgets or refresh their cache TTLs. Retry-After reflects the
longest blocking window. Read GET/HEAD uses a separate per-session bucket and does
not consume the POST quotas. These operations remain approximate under concurrent
processes; the evaluation/record phases are not a distributed atomic transaction.
IP identity uses
DRF's existing `CLARUS_NUM_PROXIES` setting (default zero ignores untrusted forwarded
headers). Set the exact trusted proxy count and sanitize incoming forwarding
headers at the edge. Development/tests use isolated LocMem caches. Production must
use the existing shared Redis cache (`CACHE_URL`) across workers; no new service is
introduced. DRF throttles are approximate under concurrency. The Assistant rate is
an initial cost-control ceiling, **not a hard spending guarantee** or billing quota.

Serve `/static/` from collected files with the deployment web server. Use HTTPS on
both origins, configure trusted reverse-proxy headers and upstream TLS correctly,
and allow enough synchronous request time for retrieval plus the finite provider
timeout. Never publish private media/Document storage as static files. Run database
migrations before enabling the feature. The UUID migration stages nullable addition,
per-row UUID backfill, then non-null/unique/default; existing authenticated history
keeps its User ownership. No historical migrations are changed. Anonymous history
adds protected references that may prevent hard deletion, as intended.

A downgrade to the pre-Widget Conversation schema cannot generally proceed while
anonymous Conversations exist: the old `user NOT NULL` schema cannot represent
WidgetSession ownership. Prepare and review an explicit data-migration or
retention/deletion strategy before attempting it, and take a database backup before
any destructive remediation. See [Conversation migration limitations](architecture/conversations.md#migration-downgrade-limitation).
No history is automatically deleted or assigned to fake Users for a downgrade.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Widget absent | Valid public UUID, actual loader URL, host CSP script/frame permissions, console/network errors |
| Loader 404 | `/static/` routing, collectstatic output, deployment static prefix |
| Frame blocked | Exact embedding origin in allowlist; all ancestors must be allowed; empty list denies framing |
| Widget unavailable | Assistant active AND explicitly published AND Institution active; all produce the same public 404 |
| Session ended | 24h absolute TTL/revocation; choose Nova conversa deliberately; storage may have been lost |
| Rate limit | Read Retry-After, wait and retry deliberately; shared cache/proxy count must be correct |
| HTTPS/mixed content | HTTPS hosts cannot embed an HTTP loader/frame; production origins require HTTPS |
| Send times out | Reverse proxy/app timeout versus synchronous retrieval/generation; inspect history before resending |
| Refresh loses history | Third-party storage restrictions, private browsing, another partition or lost token |

## Reproducible smoke test

Use a disposable PostgreSQL + pgvector test database and mocked RAG. Do not call the
real OpenAI API for verification. Unit/API tests forbid constructing real clients.
The optional automated browser harness below also replaces the RAG boundary and
clears the provider key. It creates/destroys a dedicated test database and runs
only localhost HTTP servers; it needs no npm dependencies:

```bash
# Set DB_* to an isolated PostgreSQL/pgvector instance with test-database privileges.
# Do not select your native/developer database for smoke verification.
python backend/tests/widget_browser_server.py
# In another terminal (Node 24 + Chromium/Chrome/Edge installed):
CLARUS_BROWSER="/path/to/chromium" node backend/tests/js/widget-browser-smoke.mjs
```

The harness uses Clarus `http://localhost:8000`, allowed host
`http://localhost:8081`, and disallowed host `http://127.0.0.1:8082`. Stop its server
with Ctrl+C for test-database cleanup. If local ports are occupied, free only the
processes you own; do not stop unrelated services.

For a manual test, use that same harness and visit the two host URLs. Alternatively
serve two copies of a static HTML page containing the real snippet (substitute the
local Clarus origin and published UUID), using `python -m http.server 8081` and
`python -m http.server 8082` in their directories. Configure only
`http://localhost:8081` as allowed, and opt into loopback HTTP in development.
Keep the RAG boundary mocked for sends.

1. On the allowed page, confirm exactly one iframe and its floating open/close
   controls. The disallowed origin should show a browser frame-ancestors violation.
2. Observe Network: loading/opening the Widget must make no session POST. The
   greeting should be readable before any session exists.
3. Send a question: one session POST followed by one message POST. Confirm answer
   and source names, with no IDs/download links. Tokens belong only to the iframe.
4. Reload the host: history returns where browser storage permits. Use a second
   private profile to verify distinct sessions/history; input/query Conversation
   overrides must not grant access.
5. Expire the test session through a trusted ORM operation (or DevTools edit of the
   locally retained expires_at for UI behavior), then send: require Nova conversa,
   retain the draft, and never replay it. The API expiration is covered separately
   by backend tests.
6. Submit seven questions in under a minute: seventh should be 429 with Retry-After,
   without an extra Message. Test network/server interruption and verify no
   automatic POST repeat; reload history before any manual resend.
7. Use HTML-like source/greeting strings: they must display literally without new
   elements or scripts. The harness provides a malicious-looking source fixture.
8. Inspect the aggressive host CSS fixture: internal controls retain Widget styles.
   Set DevTools widths to 375px then 320px; composer/close stay visible, long text
   wraps, messages scroll, keyboard focus is visible and there is no horizontal
   overflow.
9. Disable widget_enabled, Assistant activity, or Institution activity in test
   data and verify new history/message/session requests fail with the same safe
   404. An already-loaded public greeting can remain visible until the next request.

Automated API, migration and Node tests cover additional isolation, expiry,
throttling, input validation and failure cases. Browser smoke evidence is recorded
in the implementation report; the manual checklist is not itself a claim of an
executed test.


## Authenticated institutional systems (BK-016)

The separate [institutional integration API](integrations.md) supports employees
authenticated by their institution's backend. It does not change this public
Widget protocol. Authenticated iframe embedding and CORS are not implemented;
institutional frontends use their own backend as proxy. Permanent Integration
credentials must never enter the Widget or postMessage transport.

## Response Feedback (BK-017)

Visitors can select 👍 Útil or 👎 Não útil and optionally Comentar on persisted
Assistant answers. USER/pending/error messages have no controls. A textarea accepts
up to 1000 characters; drafts and cursor selection survive unrelated renders.
Saving is per Message, uses confirmed server state and does not block the question
composer or create a new turn. Reloaded history restores existing evaluations.

`PUT /api/widget/{public_id}/messages/{message_id}/feedback/` requires
`Authorization: Widget <token>`, `credentials: "omit"`, and the existing valid,
unexpired, unrevoked session for this published active Widget/Assistant/Institution.
Only that WidgetSession's Conversation is eligible. Send
`{"rating":"positive","comment":"Foi útil."}`; comment is optional, stripped,
plain text, at most 1000 normalized characters. Omitting it clears a previous
comment. First write returns 201, updates return 200, with
`{rating, comment, created_at, updated_at}`. History adds
`feedback: null` or `{rating, comment, updated_at}` without internal metadata.

Authenticated Feedback attempts have pre-Message-lookup guards:
`widget_feedback_attempts_session` 60/min and `widget_feedback_attempts_ip`
120/min per trusted IP. Both use two-phase accounting. Invalid targets consume
only admitted attempt hits, never the separate submission quota.
Feedback submission limits remain `widget_feedback_session` 30/min and
`widget_feedback_ip` 60/min per trusted IP, with two-phase quota accounting.
429 includes Retry-After; no rejected write occurs. Feedback never consumes the
shared Assistant/message-generation budget. A Feedback 404 or other ordinary
failure stays next to that answer and does not make the entire Widget unavailable,
clear history/sources or disable chat. A real invalid/expired-session 401 clears
the credential through existing recovery; no session is automatically recreated
and no request is automatically replayed.

Comments are rendered only through safe text/value DOM APIs. Feedback adds no
inline handlers/scripts/styles and preserves the Widget CSP and iframe contract.
Comments are intentionally visible to authorized institutional administrators and
may contain personal/sensitive data; reporting excludes full private Messages and
questions. No raw comments are logged or sent to OpenAI, RAG or analytics. Retention
policy is a future product/operations decision. All other public Widget publication,
authentication and source-snapshot restrictions remain unchanged.


### Reproducible Feedback keyboard regression

With the same isolated smoke server running, execute:

```bash
node backend/tests/js/feedback-browser-smoke.mjs
```

This uses the existing native Chrome DevTools Protocol approach and no npm
packages. The fixture supplies a test-only internal login and two persisted Chat
Conversations; Widget interactions run inside the real iframe. Enter activates
positive/negative, comment and save buttons. Checks inspect document.activeElement,
busy-button guards, draft/caret retention, local errors, manual focus changes,
stale-response navigation, reload persistence and persistent announcement-node
identity. RAG is mocked and real OpenAI clients are forbidden. No screen reader
compatibility claim is made.

To prove sensitivity to the reviewed focus defect without changing the worktree,
run the same test with `CLARUS_BROWSER_RENDERER_REF=c809e81`. The harness serves
those two historical renderer modules through CDP interception; focus assertions
must fail. All API requests still reach Django/PostgreSQL. On WSL with Windows
Python, explicitly forward DB overrides through WSLENV; verify the isolated server
before starting the fixture. For Windows node.exe invoked from WSL, also forward
CLARUS_BROWSER_RENDERER_REF through WSLENV when running the negative control.
Never use native PostgreSQL for this smoke run.

Feedback buttons use aria-disabled while busy and reject activation without
losing keyboard focus. Stable logical control identities restore focus within the
same Message/view only; removed editor controls fall back to Comentar. A persistent
Feedback status region announces start/success/failure outside the replaced Message
subtree. Unrelated renders do not repeat announcements; leaving a view clears them.


## F06 public UUID contract

Conversation and Message public `id` values are canonical lower-case UUIDv4
strings. Internal integer PKs/FKs remain unchanged. Message history/turns and
Feedback routes use public Message UUIDs. Public IDs are identifiers, not secrets
or authorization. Existing User ownership and Widget session isolation still apply.
No integer resolver or redirect exists. Chat `?conversation=123` displays
“Conversa indisponível.” without resolving the old identifier. UUID browser links,
history restoration, reload, turn continuation and Feedback use the same contract.

The Widget retains its opaque session token and internal Conversation relation,
so valid existing sessions can reload UUID history after backfill. History retains
server chronological order; clients must never sort or subtract UUIDs. Source
Document/Assistant IDs are outside this migration's scope.

Entry scripts and all transitive module imports carry `?v=f06`; HTML views remain
noncacheable. F07 must deploy backend/static assets as a coordinated cutover,
purge old CDN/browser module versions and verify an existing session after reload.
Do not automatically downgrade to integer IDs on client/backend mismatch.
See [F06 deployment prerequisites](bk-019-f06-runbook.md).
# BK-021 security supplement

The [security policy](security.md) records the unchanged public-session/CSP contract,
document-name exposure, additional per-Assistant session-creation guard and shared
institutional AI quota. Existing per-channel message and feedback limits remain.
