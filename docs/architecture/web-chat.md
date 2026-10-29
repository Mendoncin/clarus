# Browser Chat (BK-014)

## Application and authentication

`apps.web` serves Django templates and static CSS/ES modules from the same origin
as `/api/`. No bundler, frontend framework, npm dependency, CORS or API persistence
logic is introduced. `api.js` owns HTTP and error normalization, `state.js` owns
state transitions, `render.js` creates safe DOM, and `main.js` coordinates events,
URLs and requests. The web views never call RAG or write Conversations/Messages.

GET/POST `/login/` uses Django LoginView and AuthenticationForm with an email field
and safe Portuguese errors. Password checks and session fixation protection stay
in Django. Only safe relative return destinations are honored; login/logout loop
destinations and external origins fall back to `/chat/`. A valid session redirects
from login to Chat even without an Institution, avoiding a login loop.

POST `/logout/` requires CSRF and clears the session, then redirects to `/login/`.
GET cannot log out. `/chat/` requires authentication and calls `/api/me/` at startup.
A 403 renders `Sua conta não possui uma instituição ativa.` without redirecting.
A 401 redirects to login with a constructed relative return destination.

DRF authenticates Token first, Session second. External Token clients retain their
contract and anonymous API requests remain 401 with `WWW-Authenticate: Token`.
Browser requests use `credentials: same-origin`; unsafe methods carry X-CSRFToken
from the escaped, masked token in page metadata. JavaScript never receives or
stores a Clarus API token. Session-authenticated `/api/auth/logout/` clears only
that session, preserving persistent tokens; token-authenticated logout still
revokes its token. Session API writes retain DRF's CSRF checks.

Login POST adapts ScopedRateThrottle at the Django view boundary, before form
validation/authentication. Both token and session login share `auth=5/min` by IP,
the configured cache, and DRF NUM_PROXIES. Rejections return a Portuguese 429 page
with Retry-After. Missing CSRF is rejected before credential verification.
`CLARUS_NUM_PROXIES=0` ignores untrusted forwarded headers; deployment proxy counts
must match trusted topology and proxies must overwrite untrusted headers.

## API and UI lifecycle

The browser uses `/api/me/`, paginated `/api/assistants/`, paginated
`/api/conversations/?assistant=...`, Conversation collection POST, and paginated
GET/POST `/api/conversations/{id}/messages/`. It constructs routes and numeric page
parameters locally and never follows arbitrary pagination URLs.

All Assistant pages are retrieved with page_size=100. Administrative system_prompt
is discarded before product state is populated. Inactive Assistants remain
selectable for history; creation and sending are disabled. Empty accounts and
Assistant lists have explicit states.

Selecting Nova conversa creates only a local draft. First valid send shares one
send guard across Conversation creation and message POST. After creation, its ID
is retained even if sending fails, and the URL becomes `/chat/?conversation=<id>`.
Retries initiated deliberately by the User reuse that Conversation. Navigation
remains available during sending; the simple app-wide send guard prevents another
send until the outstanding request settles.

Direct URL/refresh/back/forward restores the Conversation's Assistant association
and paginated history. To obtain metadata without loading unbounded nested detail,
restoration searches the authorized paginated Conversation list (100 per page).
This can require several requests for older Conversations. Missing or inaccessible
IDs all show `Conversa indisponível.` and clear selection safely. The selector and
Nova conversa provide a path forward. No global object lookup bypasses ownership.

Conversation navigation supports Carregar mais and labels existing Assistant name,
activity date and no invented title. Initial history fetches page 1 at size 100,
then loads the final page when necessary. Carregar anteriores prepends previous
pages. Persisted Messages are deduplicated and ordered by ascending backend ID.

USER text appears immediately as a temporary optimistic message. Successful POST
replaces it with returned persisted USER/ASSISTANT records, deduplicating by ID.
A generation counter plus Conversation ID guards asynchronous results, including
switching away and returning to the same ID. Old results cannot add messages,
sources, errors or Conversation IDs to a new view. Returning reloads authoritative
history because ignoring/aborting browser requests does not stop server work.

Sources are attached to their Assistant message, displayed only when present, and
use a safe document-name fallback. Names are historical snapshots. No Document
download feature is added. `insufficient_context` is rendered normally, with an
optional neutral note based only on POST status. Historical text is never used to
infer RAG status.

## Errors and non-idempotency

400 preserves editable input with validation feedback. 403 shows Sem acesso;
404 clears inaccessible selection; 409 marks the Assistant unavailable and retains
the draft. 429 displays the wait from Retry-After when provided; it never retries.

500/502/503, network failures, 120-second client timeouts and malformed successful
responses are uncertain send outcomes. Pending visual state is removed, then GET
history reconciles any saved USER/ASSISTANT records. The draft is retained and the
UI warns: `Sua pergunta pode ter sido registrada sem resposta. Verifique o histórico
antes de reenviar.` If history also fails, the warning remains and Recarregar
histórico is available. Sending state clears in finally. No automatic POST replay,
text-based deduplication, retry queue or idempotency key exists.

An AbortController timeout does not cancel backend transactions. A late response
may still persist both messages. A manual resubmission can create duplicates.
Reverse-proxy/application-server timeouts must account for synchronous embedding
and generation latency; no universal deployment timeout is prescribed.

## Security, layout and static assets

All untrusted values use createElement/textContent and DOM append/replace APIs.
Model output and questions are plain text with preserved whitespace. No HTML or
Markdown parsing, dynamic executable scripts, arbitrary response URLs, browser
credential storage or external resource loads are used.

Django's native ContentSecurityPolicyMiddleware has an empty global policy to
preserve Admin, Swagger and Browsable API behavior. Per-view csp_override protects
login/logout/chat: default/object/base/framing denied, scripts/styles/connections
restricted to same origin, forms restricted to same origin. No executable inline
script, eval or inline styling is required. Existing X-Frame-Options remains.

Production uses Secure session/CSRF cookies, HttpOnly session cookies, Lax SameSite,
and a 12-hour session lifetime. HTTPS is required. TLS termination must provide a
trusted secure-request configuration; SECURE_PROXY_SSL_HEADER is deliberately not
enabled without an explicitly trusted sanitizing proxy deployment. These changes
do not weaken CSRF middleware or institutional permissions.

CSS uses Grid/Flexbox, 100dvh, scrollable history, wrapping plain text, focus
indicators and approximately 48rem messages. At narrow widths the sidebar stacks
above the chat and its native history disclosure starts collapsed. Controls have
44px targets where practical. Semantic forms/labels, status/alert announcements,
Enter/Shift+Enter and sensible composer focus support keyboard access. Auto-scroll
occurs only near the bottom; prepending history preserves the reading position.

Development uses Django staticfiles. Production STATIC_ROOT defaults to the
project's staticfiles output directory and may be set by environment. Run
collectstatic into deployment-owned storage; the web server must serve those assets.
No static-serving dependency or proxy infrastructure is installed.

## Tests and manual smoke guide

Run `pytest` against PostgreSQL + pgvector and
`node --test backend/tests/js/*.test.mjs` (Node 24; no dependencies). From WSL with
the repository's Windows virtual environment, use `venv/Scripts/python.exe -m pytest`
and `node.exe --test backend/tests/js/*.test.mjs`. OpenAI clients remain guarded.

For safe static validation, point STATIC_ROOT at a temporary directory and invoke
collectstatic; never collect into tracked source directories. Validate schema with
`python backend/manage.py spectacular --validate --fail-on-warn`.

Developer smoke checklist (use controlled/mocked provider responses for failures):

1. Open `/login/`, submit valid institutional credentials, and reach Chat.
2. Select an active Assistant; verify inactive Assistants permit history only.
3. Click Nova conversa; verify no Conversation exists until first question.
4. Send a question and verify the answer and source names.
5. Use a controlled insufficient-context result; verify normal Assistant styling.
6. Send another question; verify one send despite repeated clicks/Enter.
7. Refresh the Conversation URL; verify recent history and Carregar anteriores.
8. Switch Conversations and use Back/Forward, including during a delayed send.
9. Open another User's or nonexistent Conversation ID; verify the same unavailable state.
10. Simulate 503/timeout; verify no POST retry, retained draft, history reload and warning.
11. Exhaust a controlled throttle bucket; verify Portuguese wait feedback.
12. Use a 375px viewport and keyboard; verify no horizontal overflow and usable controls.
13. Log out; verify Chat redirects to login and persistent API tokens still work.

The checklist is a guide, not a claim that live-provider/manual testing occurred.

## Inherited limitations

No message idempotency or explicit reply-to/turn pairing exists; concurrent turns
may interleave. History is not sent to RAG as conversational memory. Historical GET
does not persist/expose RAG status. Sources can reference deleted Documents or
reindexed chunks, and names remain snapshots. There is no Markdown rendering,
frontend streaming, public widget or anonymous access. Production static assets
require serving configuration. These remain separate from BK-014.
