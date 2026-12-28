# Clarus security policy and deployment runbook — BK-021

This policy records approved D-01–D-13. It does not authorize production deployment.
The [BK-021 report](bk-021-security-hardening-report.md) separates executed tests
from infrastructure still requiring verification.

## Access boundaries (D-03, D-04, D-11)

Institution is the confidentiality boundary between tenants. All institutional
queries derive scope from a verified User or credential, never a client-selected
Institution. User roles are `admin` and `member`; there is no separate Membership
model. Institutional users cannot be platform staff/superusers. Platform operators
use the global Django Admin and require separate operational access controls.

Assistant bounds retrieval: SQL filters Chunk Institution, Document Institution,
Assistant, READY status and embedding model before ranking/LIMIT. Authorized
members can read/download **all documents of their own Institution**, including
other Assistants. Assistant is not another documentary confidentiality boundary
between those members. Writes remain administrative. Moving a document between
Assistants in the same Institution changes retrieval immediately through its
Document FK; embeddings need not be rebuilt. Moving to a published Assistant can
make that document available through its public Widget.

Conversations remain private to their owner (User, WidgetSession, or Integration
+ external identity). Institutional admins do not inherit access to other users'
Conversations or Messages. Feedback administration does not grant history access.

`system_prompt` is internal configuration hidden from members in administrative
API representations. It is sent to the model and can be targeted by extraction
attempts. It has no absolute secrecy guarantee. Never put credentials or other
secrets in it. Documentary prompt injection remains a model behavior risk; backend
authorization, escaping, retrieval and source construction are deterministic.
There are no model-controlled tools/commands or model-selected retrieval scopes.

## Widget (D-01, D-02, D-05)

The Widget is a public iframe with an exact per-Assistant HTTPS domain allowlist
(no wildcard), enforced by CSP `frame-ancestors`. Empty allowlists deny framing.
Origin/Referer and CSP do not authenticate direct HTTP requests. The iframe calls
same-origin APIs; no CORS replacement or artificial visitor authentication exists.
API session/publication/ownership checks remain independent of framing.

Anonymous sessions use opaque 43-character tokens, SHA-256 at rest, valid for 24
hours. `Authorization: Widget <token>` authorizes only that session's public
Assistant/Conversation. Tokens do not authenticate institutional/admin APIs. The
iframe stores its token in localStorage; theft permits replay within its lifetime.

Creation is limited to 20/hour per trusted IP and additionally
`CLARUS_WIDGET_SESSION_ASSISTANT_RATE` (technical default 300/hour per Assistant).
The latter spans IPs and can be adjusted independently. Existing message quotas
(session, IP, Assistant), read/feedback quotas and the new institutional quota all
remain active. Attackers can still exhaust shared public availability budgets;
these controls reduce abuse, not guarantee availability against distributed DoS.

Sources deliberately expose `document_name` to visitors. Names of documents
attached to published Assistants must not contain sensitive identifiers. Neither
publication nor reassignment sanitizes those names. See [Widget contract](widget.md).

## Integration credentials and sessions (D-06)

The institutional backend is trusted to assert `external_user_id` within its own
Integration. Institution and Assistant derive from the verified credential, never
exchange payloads. Metadata confers no authorization and is not sent to the model.
Existing wire schemes remain `Authorization: Integration <key_id.secret>` and
`Authorization: IntegrationSession <token>`. These are bearer credentials; the
literal HTTP scheme `Bearer` is not introduced by this work.

Opaque sessions remain valid for one hour. Revoking a permanent credential blocks
new exchanges; use the existing `revoke_sessions=true` option to end its sessions.
Sessions are replayable until expiry/revocation; there is no per-request anti-replay.
List/retrieve/HEAD of Conversations now share the existing 120/minute **per session**
read bucket with Message history. Auth and ownership run independently; a throttle
does not grant access. Renewed sessions retain authorized identity history and get
their own read budget. Invalid exchange authentication precedes DRF throttling;
the residual database-load risk SH-12 is unchanged. See [integration contract](integrations.md).

## User tokens and platform Admin (D-07, D-12)

DRF TokenAuthentication is preserved. Tokens have no general expiry and are stored
in cleartext in `authtoken_token`; protect database access and encrypted backups,
restrict restore access, and revoke affected credentials after exposure. Login
continues to reuse a User's token; logout revokes that token across clients.

Successful Django Admin password changes, including disabling password login,
delete the previous DRF token in the same transaction as the password write.
Ordinary profile edits preserve tokens. Existing deactivation/invitation/session
revocation semantics remain. Password changes continue to invalidate old Django
session authentication hashes under the existing Django contract.

Every POST reaching the actual AdminSite login is throttled independently by IP
and SHA-256 of the account identifier normalized by Django UsernameField
(NFKC, whitespace and the existing email case policy, with a length guard): `admin_login_ip` and
`admin_login_account`, each 5/minute in REST_FRAMEWORK settings. GET remains usable;
invalid/valid attempted POSTs consume budget; excessive requests return generic
HTTP 429 with Retry-After and no-store. Django CSRF is preserved, including on
blocked routes. Sensitive POST marking also runs before cache admission, preserving
Django error-report masking if the cache fails before authentication. The account bucket spans origins, so distributed attempts can
temporarily deny that account; restrict Admin by VPN/network/access gateway too.
These rate settings can be overridden in deployment settings; do not disable them.

## Document processing (D-09)

Independent inclusive ceilings: 2,000,000 extracted Unicode code points, 500 PDF
pages, 1,500 chunks per document. Both raw extracted and normalized text are checked;
normalization itself is unchanged. Thus collapsible overlong raw input is also
rejected, and passing one bound does not authorize exceeding another. A text at the
character ceiling can still exceed the chunk ceiling because chunk overlap counts. The original pure chunker remains independent of the processing guards. Processing and indexing validate the completed chunk list before READY/dispatch or embeddings, after the text character bound; this does not stop list construction at chunk 1,501.

Excess returns stored status FAILED / `processing_error=content_too_large`, no
embeddings and no automatic retry for the permanent error. Reprocessing rechecks
the bounds. Legacy READY documents passed directly to reindex also have their cached text
and chunk counts checked; PDF page/ZIP extraction guards belong to processing.
No historical data migration or retrospective inspection was performed. Reprocess
pre-BK-021 uploaded documents through the bounded processing path before
reindexing/draining legacy index jobs in a rollout; do not assume their source
files have already passed the new extraction guards. For a rejected current index,
an oversized current attempt is invalidated transactionally. Stale attempts cannot
invalidate newer work. Existing generation/attempt fences, blob cleanup, storage
retry policy and atomic replacement of a valid index remain.

Technical pre-parser guards (allocation ceilings, not additional business quotas):

| Format | Guard |
|---|---|
| DOCX ZIP | At most 2,048 entries, 16 MiB per uncompressed part, 32 MiB total; declared sizes plus bounded actual expansion/CRC checked before python-docx; duplicate/encrypted/unsupported entries rejected; no extraction to disk |
| PDF | Page count checked before text extraction; pypdf context-local 8 MiB stream/decoder/image guards and 32 MiB per-stream decoding-work budget; decoded page streams at most 8 MiB and cumulative page content streams at most 32 MiB; text checked incrementally per page |
| TXT | Incremental UTF-8-sig decoding, bounded accumulation; characters rather than compressed/upload bytes |

The existing 20 MiB upload, MIME/signature/filename checks and attachment downloads
remain. Library guards are proportional, **not universal CPU/memory containment**:
PDF object graphs, nested forms, parser allocations and library defects still need
worker resource limits and timeouts in deployment. No sandbox or antivirus was
added. Configure worker memory/time limits and monitor failures; do not retry
predictable `content_too_large` errors automatically.

## Institutional AI consumption (D-08)

`CLARUS_INSTITUTION_AI_RATE` must be explicitly supplied in production in syntax
`<positive integer>/<unit>`, where unit is second, minute, hour or day (DRF short
forms s/sec, m/min, h, d also accepted). Non-string runtime values, zero, negatives,
fractional counts, invalid units, whitespace and unrepresentable counts fail
configuration validation. A fixed-duration sliding history window matches existing
DRF throttling; the operator chooses the unit and an approved count. No definitive
production number is provided by BK-021.

One bucket uses the authorized persisted Conversation's Institution PK across
Chat, Widget and integration, all Assistants/users/sessions. Admission happens
before writing a USER message, query embeddings or generation. Each admitted
attempt counts, including insufficient context and downstream provider failures;
there is no refund/billing/credit reservation. This bucket covers conversational
turns and their query embeddings, not document-indexing embeddings (bounded
separately per document by D-09). An anonymous visitor to a published Widget can
consume the shared institutional window and temporarily cause 429 in Chat or
integration too; no private-channel reservation/priority policy is introduced.
Sequential requests beyond the
ceiling receive DRF 429/Retry-After and start no provider operation.

Production startup fails if the positive rate is absent/invalid. In explicit
development/test settings absence means **no institutional quota**, not an enabled
protection. A positive rate enables it there for local verification.

Production requires shared Redis `CACHE_URL`, isolated from the broker namespace,
with consistent key prefixes and configuration on every worker. LocMem is for
single-process development/tests only. DRF history read/modify/write is **not atomic**;
concurrent admissions can exceed the nominal count and cache eviction/restart can
reset history. Tests deliberately reproduce this race. Redis availability is
required: cache exceptions fail the request without a provider call, with no
fallback to per-process counters. This is operational consumption control, not a
hard financial spending guarantee, token budget, or billing system.

## Provider and logs (D-10, D-13)

Embeddings receive extracted chunks during indexing and the current query during
retrieval. Generation receives the question, selected authorized chunks and their
document names, plus platform grounding instructions, Assistant system_prompt and
final grounding reminder, configured model/reasoning/output limit. It receives no
conversation history, credentials, User email, external identity or integration
metadata automatically. User/document content can itself contain personal data.
There is no automatic PII filter.

Responses API generation keeps `store: False`. This flag is not a contractual
retention or zero-retention guarantee. Current provider terms, account controls,
jurisdiction and institutional agreements require external verification; this
implementation makes no contractual claim.

Application logging minimizes question/document/answer/token payloads; no new
sensitive-payload logging was added. Existing counters, scores, IDs and sanitized
error codes remain operational metadata. Proxy/access/error logs, exception
traces, emails and backups can expose identifiers or secrets independently.
Restrict access, redact credentials, protect exports/backups and define a retained
duration, deletion procedure, incident access and operational owner before live
deployment. Log retention remains a future operational policy; no new platform exists.

## Deployment runbook

1. Export `DJANGO_SETTINGS_MODULE=config.settings.production` for web processes,
   workers and operational management commands. WSGI/ASGI/Celery now default to this
   module; omitted required configuration fails explicitly rather than using dev.
   `manage.py` retains its development default for local use. A local Celery/ASGI/
   WSGI process must explicitly export `config.settings.development`. A `.env` alone
   is not a reliable settings-module selector because selection precedes its loading.
   Preserve canonical LF bytes for pinned corpus/Unicode evidence artifacts during
   checkout (for example, disable core.autocrlf in the deployment/CI checkout).
   Verify the pinned hashes; never rewrite hashes or normalize data at runtime to
   bypass an integrity failure.
2. Supply a strong unique DJANGO_SECRET_KEY (no django-insecure/change-me fallback),
   PostgreSQL/pgvector DB variables, private MEDIA_ROOT, CELERY_BROKER_URL, shared
   CACHE_URL, OPENAI_API_KEY and an approved CLARUS_INSTITUTION_AI_RATE. Production
   DEBUG stays false and DJANGO_DEBUG other than false/0 fails. Configure exact
   DJANGO_ALLOWED_HOSTS, SMTP/public origin and private static/media permissions.
   Never store real secrets in Git, images, prompts or report artifacts.
3. Terminate TLS at an audited ingress; redirect HTTP, set request/body/header
   limits and timeouts, keep the app port private and prevent direct bypass. Apply
   upload limits at the proxy (the Django upload check follows body receipt).
   Restrict `/admin/` by network as an additional protection.
4. Use `CLARUS_NUM_PROXIES=0` and `CLARUS_TRUST_PROXY_SSL_HEADER=false` for
   direct ingress. With a trusted proxy chain, set the exact positive hop count
   and `CLARUS_TRUST_PROXY_SSL_HEADER=true`. An incorrect count can merge
   legitimate users or accept spoofed addresses. The hop count describes the
   topology. Enforce trusted peers and prevent direct application access at the
   network boundary.
5. Production supports explicit DJANGO_SECURE_SSL_REDIRECT (boolean),
   DJANGO_SECURE_HSTS_SECONDS (non-negative seconds),
   DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS and DJANGO_SECURE_HSTS_PRELOAD (booleans).
   Defaults remain false/0 pending infrastructure verification. Enable HSTS only
   after HTTPS works for the intended host/subdomains; preload needs a separate
   operational decision. These variables do not create certificates or proxy rules.
6. A protected ingress must strip client forwarding headers and supply its own
   protocol and client-address headers. Django can then trust
   `HTTP_X_FORWARDED_PROTO=https`. Forwarded host and port stay disabled. Set
   `DJANGO_ALLOWED_HOSTS` to exact hosts and `CLARUS_PUBLIC_BASE_URL` to the
   public HTTPS origin. An empty `DJANGO_CSRF_TRUSTED_ORIGINS` is sufficient
   if the browser origin matches the scheme, Host and port Django sees.
   TLS terminated by the process supplies the HTTPS scheme directly.
   For TLS terminated upstream, a protected proxy must overwrite
   `X-Forwarded-Proto` and Django's proxy trust must be enabled. Gunicorn
   on plain HTTP with forwarding disabled exposes an HTTP scheme.
   Check the scheme at ingress before relying on same-origin CSRF.
   When configured explicitly, the list accepts only the public HTTPS origin.
   Session and CSRF cookies use Secure/SameSite=Lax. Session cookies also use
   HttpOnly. Verify HTTPS CSRF forms and redirects through the real ingress.
   [BK-024 P3 configuration and verification](bk-024-p3-http-contracts.md)
7. Apply migrations, collectstatic, verify broker/cache connectivity and worker
   execution using **synthetic** health probes. `/health/` is a static liveness
   response, not a DB/cache/broker/AI readiness check. Provision process readiness,
   resource limits and failure alerts outside the app. Do not call a paid provider
   just to validate these settings.
8. Protect backups and logs, set retention/access owners, plan rotation of secrets,
   DRF-token revocation and integration credential/session revocation. Rotation of
   one credential does not automatically rotate every other credential type.
9. With all required environment values explicitly selected, run from repo root:

   ```bash
   DJANGO_SETTINGS_MODULE=config.settings.production python backend/manage.py check --deploy
   DJANGO_SETTINGS_MODULE=config.settings.production python backend/manage.py check
   DJANGO_SETTINGS_MODULE=config.settings.production python backend/manage.py makemigrations --check --dry-run
   ```

   Review every warning. With default infrastructure controls still disabled,
   security.W004 (HSTS) and security.W008 (SSL redirect) remain expected and
   unresolved; missing allowed hosts/weak secrets can add warnings. A controlled
   settings probe is not evidence that a real ingress, certificate, Redis, network
   restriction or production value has been configured. Audit those separately.


## Static capture contract versions (D-14)

The BK-020 source inventory and its three registered immutable producers remain
frozen. They are verified against their corresponding Git objects, not against
the evolved application checkout. The current capture closure is checked with
`clarus.capture-source/bk-021/1`, an explicit inventory of 43 LF-normalized local
source files in `backend/tests/fixtures/bk021_capture_v1.json`. Its manifest digest
is independently pinned in `backend/tests/bk021_capture_contract.py`.

The test reuses the existing EF06 dependency discovery and rejects changed or
missing protected bytes, an omitted dependency, a modified manifest, or an unknown
version. It neither regenerates hashes during validation nor falls back to the
historical identity. A future source change requires explicit review and a
versioned contract decision; passing unrelated security tests cannot reseal it.

This is a test-only static capture boundary, not an inventory of every application
module or a runtime identity. It does not attest human review, institutional
approval, production eligibility, external dependencies, or provider retention.
The BK-020 runtime producer registry and its provenance/comparability gates are
unchanged; the current dirty checkout is not registered as a new producer.


## BK-022 — Limite da telemetria operacional

O contrato `clarus.events/1` usa allowlist, IDs causais do servidor e stacks técnicas sem mensagens, SQL, parâmetros, args de task ou conteúdo de usuário. Institution vem de autorização backend/Document recarregado e não é enviada por header Celery. Não há API de consulta ou disponibilização ao admin institucional; os eventos não podem substituir a divulgação protegida do BK-019.

[Runbook](bk-022-observability-runbook.md) e [relatório BK-022](bk-022-implementation-report.md) documentam falhas fail-open, dados desconhecidos e limites. Coleta, ACL, retenção, rotação, alertas e overhead aceitável permanecem dependências operacionais, sem política nova de 30 dias. O inventário histórico BK-021 e PRODUCERS BK-020 permanecem separados do novo inventário estático `clarus.capture-source/bk-022/1`; um working tree aprovado por teste não é uma atestação de commit/CI.
