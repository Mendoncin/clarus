> **Supersessão F08 — estado atual:** a F07 (`bb50979`) retirou do código todas as rotas
> BK-016 v1 (`/api/integration/`), mantendo somente v2 com UUIDv4 público.
> Afirmações abaixo sobre IDs sequenciais expostos por v1, D10 aberto no código
> ou cutover ainda proposto registram o estado observado na F06; não descrevem
> o código atual. A remoção está coberta por `test_f07_operations.py` e pelas
> regressões F06. Não há produção nem ingresso real onde comprovar o cutover.
> A aprovação operacional continua pendente. Ver [F08](bk-019-f08-acceptance.md)
> e [runbook vigente F07](bk-019-f07-operations-runbook.md).

# BK-019-F06 — Integrated Privacy / D10 implementation report

## 1. Executive Summary

**F06 PARTIAL — BK-016 COMPATIBILITY OR D10 EXPOSURE UNRESOLVED.**

Secure Chat, Widget and BK-016 v2 replace public Conversation/Message sequences
with random UUIDv4, preserving internal integer PKs/FKs and ownership. BK-017
removes the administrative `message` locator. Feedback remains exact, authorized
and outside DP; the panel and technical descriptions explain Conversation-level
adjacency, repeated-conversation limitations and authorized `last_login` exposure.

Final verification: **2,780 backend tests passed, one optional Redis test skipped;
224 Node tests passed; Chrome Panel 58/58, Chat/Feedback 60/60 and Widget smoke PASS.**
Ruff, formatting, Django checks, model-drift and OpenAPI validation passed.

**Platform-wide D10 closure is not claimed.** Unversioned BK-016 still exposes
sequences while consumer dependency is unknown. No production deployment,
publication, gate activation or residual-risk acceptance has occurred.

Reference limitation: the full Claude read-only artifact was not found in the
repository or supplied as an attachment. Its location was requested during work.
This implementation uses the approved decisions, findings, R01–R16 descriptions,
principal acceptance conditions and A–K matrix reproduced in the task. Exact
AC-01–AC-18 text and findings F06-06–F06-09 cannot be independently cross-checked
without that artifact; no missing wording or historical test execution is invented.

## 2. Repository Baseline

Branch: `feat/bk-019-product-analytcs`. HEAD: `1698940`
(`docs(analytics): record F05 structural certification contract and evidence`).
The mandatory initial status/diff/untracked commands returned no changes. There
was no preexisting work to overwrite. No branch switch, restore, clean, reset,
staging, commit, merge, rebase, push or PR was performed.

Existing Conversation migration leaf: `0014_immutable_mark_category`; Integration
leaf: `0001_initial`. Existing F01–F05 mechanisms/certification/accounting and
retention were inspected and preserved. Sensitive gates were code-locked False,
production privacy/cohort profiles unset; W=7. The historical F05 report's 2,750
passing tests is historical evidence, not this task's baseline execution.

Actual pre-fix focused run: **363 existing tests passed; four new security
reproductions failed**, confirming missing UUID contracts, integer turn IDs and
BK-017 `message`. Test environment: dedicated `clarus-bk012-postgres`, PostgreSQL
18.6 / pgvector 0.8.7, Windows Python 3.13.15 venv, Node 24.14.0. Docker Desktop
and only the dedicated test container were started locally. No production access.

## 3. D-01–D-09 Compliance Matrix

| Decision | Implemented behavior / evidence | Verification / status | Residual dependency |
|---|---|---|---|
| D-01 | Conversation/Message `public_id`, Python uuid4 + DB random default; unchanged PK/FK | PostgreSQL migration/invariant tests; implemented on secure contracts | F07 execution and D03 legacy exposure |
| D-02 | Message UUIDv4, no ordinal/PK derivation | A02/A03 actual concurrent foreign inserts; implemented | Legacy v1 still integer |
| D-03 | Local read-only evidence; secure v2 reuses services; legacy explicitly open | G06 documents/tests real exposure; **unresolved** | Authoritative consumer inventory/cutover/sunset |
| D-04 | Exact ratings/comments/timestamps/counts and channel authorization preserved | B/C regressions; implemented | F08 disclosure assessment |
| D-05 | BK-017 `message` removed, no equivalent alias | B07 strict report/schema keys; implemented | Timestamp correlation persists |
| D-06 | Panel, v4/v5 descriptions/docs explain one Conversation, not person | H05 text/schema/browser tests; implemented | F08 formal assessment |
| D-07 | `last_login` unchanged; panel accurately describes it | Exact precision/authorized read and member-denial tests; implemented | Operational visibility remains |
| D-08 | No person cap, identity matching or tracking added | k-Conversation limitation documented; implemented | F08 residual-risk acceptance pending |
| D-09 | Secondary entity IDs unchanged, including Feedback | Existing contracts/tests retained; implemented | Lower-risk inference remains |

## 4. D10 Root Cause

Conversation and Message use global BigAutoField sequences. Authorized users could
observe their own public integers and correlate gaps with intervening activity,
including other tenants. Widget persists USER before generation and ASSISTANT
afterward, creating a particularly useful observation interval. Authorization
correctly denies foreign content but does not conceal this sequence delta.
No confirmed IDOR was the premise of this change; a UUID is not authorization.

## 5. Message Intra-turn Reproduction

A02/A03 use the real HTTP/turn persistence path with a fake RAG provider. During
LLM generation, a separate PostgreSQL connection/thread inserts five Messages in
a foreign Conversation. Tests verify USER exists before that callback, then verify
`user.pk < foreign first.pk < foreign last.pk < assistant.pk` and an actual gap of
six. Before remediation both responses exposed those integer IDs and the tests
failed UUID assertions. After remediation Widget and **secure BK-016 v2** responses
source the exact persisted UUIDv4 fields, with strict allowlisted public keys.
The test proves source replacement and gap removal, not random sample ordering.
Legacy v1 is separately tested as still exposing sequences (G06).

## 6. UUID Model and Migration

`Conversation.public_id` and `Message.public_id` are noneditable UUIDFields with
`default=uuid.uuid4`, `db_default=RandomUUID()` and `unique=True`. Final columns are
non-null. PostgreSQL unique constraints are authoritative. DB checks validate v4
and triggers reject any reassignment, including bulk UPDATE. Rewriting the same
UUID is permitted. No collision overwrite/retry/PK fallback exists; collisions fail.

- 0015 atomically adds nullable unique fields, then installs per-write DB/Python
  defaults. Existing rows remain null, old INSERTs omitting fields receive UUIDv4.
- 0016 backfills only null fields in committed batches of 1,000 with per-row
  `gen_random_uuid()`, row locks and a conditional UPDATE. It is resumable.
- 0017 fences writers during final validation, rejects incomplete backfill, applies
  non-null/v4 constraints and immutable-identifier triggers atomically. Reversal is
  guarded when persisted Conversation/Message rows exist.

Tests cover empty/small/2,105-row tables, interrupted committed batches, resumption,
concurrent old-code INSERTs, uniqueness, nulls, version, immutability, collisions,
PK/FK preservation, linked Feedback, existing Chat/Widget/Integration sessions,
post-migration history/continuation/Feedback and rejected downgrade/incomplete final
contract. No Analytics snapshot or accounting record is recomputed or changed.
See the [runbook](bk-019-f06-runbook.md) for lock/default/rollout/recovery assumptions.

## 7. Chat API

Existing `id` now serializes `public_id` in list/create/detail/history/turns.
Nested Feedback resolves Message UUID inside the already authorized Conversation.
`PublicConversationLookupMixin` parses canonical lower-case UUIDv4, applies the
existing User+Institution queryset and checks object permissions. Internal turn
services still receive trusted integer PKs. Invalid/numeric/foreign/deleted UUIDs
return uniform `{"detail":"Not found."}` after existing authentication gates.
No integer resolver, redirect, alias, global UUID fetch or administrator override.
Pagination/order retain their existing internal ordering, independently of UUIDs.

Chat JS validates UUID strings for Conversation/Message IDs while retaining numeric
Assistant/Document IDs and pagination. DOM, Feedback state, URL restoration and
browser history no longer coerce these IDs with Number/parseInt. Message merges
preserve server chronology and deduplicate without UUID arithmetic/sorting.
`?conversation=123` shows safe unavailability without an API resolver. Entries
and all transitive modules use `?v=f06`; F07 owns cache/deployment coordination.

## 8. Widget

Opaque session authentication, expiry/revocation, Assistant publication gates and
internal Conversation relation remain unchanged. Both USER/ASSISTANT public IDs
are UUIDv4 in turn/history/DOM/Feedback. Message lookup remains session-conversation
scoped. Missing/invalid/expired tokens retain their existing 401 behavior;
foreign resources and unavailable Assistants retain appropriate uniform 404s.
Valid pre-migration sessions continue using preserved FK relations and UUID history.

## 9. BK-016 Consumer Investigation

| Evidence layer | Actual evidence | Limitation |
|---|---|---|
| Implementation present | Models, serializers, views, services, routes and client guide exist | Does not prove consumers |
| Configured integrations | Read-only loopback development DB: 0 Integration rows | Not a production inventory |
| Credentials issued/lifecycle | 0 IntegrationCredential rows; no local issued/active/revoked credentials | No production lifecycle evidence |
| Sessions/traffic | 0 IntegrationSession rows locally | Sessions alone would not prove real traffic; no production monitoring accessible |
| Consumer dependency | No authoritative deployed-client register, owner attestation or stored-ID inventory accessible | Cannot establish either absence or active dependency |

No private content, token/hash/secret material or external identity was extracted.
The local connection used read-only transaction mode after loopback verification.
No real credential was generated/rotated/revoked. Test fixture credentials are
synthetic and are not operational evidence. No production connection was attempted.

Classification: **EXTERNAL_CONSUMER_STATUS_UNKNOWN**. Operator checklist and exact
missing evidence are in [F07 prerequisites](bk-019-f06-runbook.md#d03-investigation-and-required-evidence).

## 10. BK-016 Compatibility Decision

The unknown-status branch is used. UUID fields/backfill, first-party remediation,
BK-017 correction and secure BK-016 v2 proceed independently. The existing
unversioned contract is preserved pending an evidence-based operational choice,
explicitly **not** as a completed D10 remediation or approved indefinite legacy policy.

Missing: authoritative deployment/consumer inventory, actual traffic evidence,
integer-ID persistence/dependency confirmation, responsible migration operator and
approved cutover/removal or sunset date. None is fabricated. F07 must resolve these
before affected production cutover; F08 cannot consider D10 fully closed while v1
remains public. No production rollout of either conditional strategy is claimed.

## 11. BK-016 Implementation

Secure routes: `/api/v2/integration/sessions/` and
`/api/v2/integration/conversations/`, UUID detail, nested messages GET/POST and
Message Feedback PUT. Serializers replace `id` with `public_id`. Services, session
exchange, external identity/Institution/Assistant/Integration scope, throttles and
persistence lifecycle are shared with v1. Only small serializer/lookup/schema
specializations are added. No duplicated integration service stack.

Session renewal, invalid/expired/revoked sessions and explicit credential revocation
with `revoke_sessions=True` are tested. The established rule that ordinary credential
revocation need not terminate existing sessions is preserved. Secure v2 rejects
integers/malformed/non-v4 UUIDs and known foreign resources. OpenAPI documents UUID
fields/path parameters/security and warns explicitly of legacy D10 exposure.

## 12. BK-017

`FeedbackReportSerializer.message` is removed. Exact rating/comment/channel,
Assistant attribution, created/updated timestamps, Feedback ID, filters, counts and
pagination remain. The internal Message FK remains. The old `test_analytics_v4.py`
expectation is replaced with a security regression asserting absence of the Message
locator/aliases. Strict schema and report-key tests remain; the panel needs no field.

## 13. Exact Feedback and Privacy Boundary

Feedback stays exact and Institution-scoped, outside differential privacy. Its
comments/timestamps/counts may reveal participation and support temporal correlation.
Removing the direct Message locator reduces a channel; it does not anonymize
Feedback. Updates preserve exact semantics and cannot mutate/resample H/F/T snapshots
or ledger. D04 preserves functionality, not final production privacy acceptance.

## 14. Conversation-Level DP Communication

Panel, v4/v5 OpenAPI descriptions and technical documents state add/remove adjacency
of one complete Conversation plus eligible derived records, limited to protected
H/F/T outputs. One person can contribute k Conversations; the group bound degrades
with k (pure DP likelihood ratio exp(kε) using the composed Conversation-level ε).
No platform-wide anonymity or person-level guarantee is made. Anonymous sessions,
login, IP/Widget throttles are not reliable person contribution bounding. No raw ε
is added to the panel. D08 implements no tracking/capping; F08 acceptance is pending.

## 15. last_login and Secondary IDs

`last_login` behavior/precision/database field is unchanged. The panel says the
institutional user list exposes authorized last login while private Conversation
content remains owner-only. Tests verify microsecond-preserving reads and member
list/foreign-institution/private-history denials. User/Institution/Assistant/Document/
Integration/Feedback sequential IDs remain intentionally unchanged. Their residual
inference risk is lower than the HIGH Conversation/Message channel, not zero.

## 16. Public Identifier Audit

| Surface | Public Conversation/Message identifier | Remaining internal sequence exposure |
|---|---|---|
| Chat list/create/detail/nested history/turn/Feedback | UUIDv4 `id`, UUID path params | None found in secure contract |
| Chat JS/query/DOM/browser history | UUID strings; old integer URL unavailable | None found |
| Widget history/turn/Feedback/DOM/state | UUIDv4 Messages; opaque session; Assistant UUID unchanged | None found |
| BK-016 v2 list/create/detail/history/turn/Feedback | UUIDv4 `id`, UUID paths | None found |
| BK-017 report | Message locator removed; no replacement alias | Feedback's own secondary sequence remains |
| **BK-016 legacy unversioned** | **Integer Conversation/Message IDs and paths** | **OPEN D10** |

Legacy inventory: list/create Conversation IDs, GET/POST
`/api/integration/conversations/{integer}/messages/` (history/USER/ASSISTANT IDs),
and Message feedback path `/messages/{integer}/feedback/`. Session exchange remains
opaque and administrative Integration IDs are D09 secondary IDs. Secure pagination
links contain UUID parents and numeric page counters, not object PK aliases.
No `internal_id`, `database_id`, `legacy_id`, `pk` or equivalent replacement was added.
Trusted internal ORM/turn/logging/Analytics joins still use integer PKs.

## 17. Authorization and Isolation

Chat keeps individual ownership, including denial of institutional administrator
access to member conversations. Widget keeps session isolation and Assistant
publication gates. BK-016 v2 keeps Integration, identity, tenant, Assistant scope,
renewed history and existing token semantics/quotas. BK-017 remains admin-only and
institution-scoped. New tests use known foreign UUIDs as well as nonexistent,
malformed, numeric and removed resources, verifying uniform unavailable bodies.
Existing ownership tests now use real public UUIDs so a generic integer rejection
cannot falsely prove authorization. No broader permissions were introduced.

## 18. Adversarial Matrix

“Automated” means implemented/reused, executed and passed in the completed
2,780-pass backend regression and applicable Node/Chrome checks recorded below.
The G06 regression passes by confirming the **open legacy exposure**; it does
not certify remediation. Operational/manual rows remain pending. Exact detailed matrix wording not
reproduced in the task remains subject to comparison with the missing Claude artifact.

| Matrix identifiers | Implementation / reuse | Outcome / remaining limit |
|---|---|---|
| A01, D02 | New structural own/foreign Conversation interleaving test | UUID payload source verified; integer gap stays internal |
| A02/A03 | New real HTTP + separate DB-thread foreign Message insertion | Widget/v2 UUID source and exact keyset verified; pre-fix both failed |
| A04 | New integer/malformed URL tests, Node no-resolver test, Chrome old-link test | Secure links unavailable; no conversion |
| A05/A06 | New known-foreign UUID/role/session tests + existing ownership suite | Uniform denials; no UUID-based authorization bypass |
| A07 | Strict secure payload/schema keys, UUID path/field validation and Chrome DOM | No secure PK alias; G06 is explicit exception |
| A08/B01 | Reused channel Feedback/history tests; new migrated-session flows; Node/Chrome | Create/read/reload/continue/update behavior preserved |
| A09 | New PostgreSQL migration/concurrency/failure/invariant tests | Backfill/defaults/PK/FK/session/collision invariants verified |
| A10 | New real downgrade guard test; runbook | Automated guard verified; production recovery **manual, pending F07** |
| B02–B06 | Existing Feedback ownership/admin/filter/pagination tests adapted to UUIDs | Authorization/count scope preserved |
| B07/B08 | Strict report/schema assertions, existing privacy/no-content tests | Message locator absent; no evaluator/private Message content added |
| C01–C05/D01 | Reused v4 immutable/live-feedback tests; new v5 snapshot+ledger equality test | Feedback changes exactly; protected releases stable/no redraw |
| C06 | New report-key regression and residual documentation | Direct locator removed; timestamp/comment correlation remains |
| D03 | Existing institution-summary exact keyset/privacy tests | No new raw Conversation volume field |
| E01–E06 | New numeric/malformed/foreign/user/deleted/missing equivalence + existing tests | Secure unavailability contract preserved |
| F01–F06 | Existing Widget auth/session/Assistant/expiry/throttle suite + foreign UUID tests | Existing 401/404 distinctions retained |
| G01–G05 | New v2 reused identity/tenant/renewal/token tests + existing integration suite | Existing integration scope and service behavior preserved |
| G06 | New test explicitly expects legacy integers; guide/runbook | **Open D10; operationally blocked pending D03/sunset** |
| H01–H04/H05 | Panel/schema/docs/Node/Chrome wording assertions | Conversation unit/k limitation/exact Feedback explicit; F08 not accepted |
| I01–I04 | Existing N1/public-state/cohort/summary regressions | No new private-event-dependent status field |
| J01–J03 | New role/staff/model-registration tests + existing Django Admin regressions | Institution admin not staff; no Conversation/Message/Feedback registration |
| K01 | New unmocked base-default check + existing production/gate tests | All sensitive gates False, production profiles unset |
| K02–K05 | Existing complete H/F/T/ledger/F05/isolation suite | See actual full regression results below; no accounting redesign |

## 19. Requirements and Acceptance Matrix

| Requirement | Evidence / status |
|---|---|
| R01 | Public inventory in §16; secure/legacy exceptions explicit |
| R02 | Passive inference threat model and real reproductions in §4–5 |
| R03 | UUID remediation secure surfaces; **partial platform closure due legacy v1** |
| R04 | Owner-only UUID queryset and known-foreign member tests |
| R05 | Institution/session/integration scoping and regressions |
| R06 | Exact Feedback outside DP in panel/schema/docs/tests |
| R07 | Locator removed; v4/v5 immutable snapshot/ledger vs live Feedback tests; residual documented |
| R08 | Actual intra-turn and between-Conversation sequence source removed on secure paths |
| R09 | Numeric/malformed/foreign/deleted uniform unavailable tests |
| R10 | Conversation adjacency/k limitation; no person guarantee or cap |
| R11 | Chat/Widget API, JS, DOM, URL/cache and Chrome flows |
| R12 | Reused-service BK-016 v2; legacy explicitly open |
| R13 | **Operationally unresolved D03**; evidence and operator checklist |
| R14 | Closed gates/profiles; no production deployment/publication |
| R15 | A–K implemented/reused matrix, actual pre/post verification |
| R16 | F07 runbook and F08 risk register; no acceptance/publication implied |

**AC-01–AC-18:** their complete numbered text was not supplied or found. Each exact
numbered mapping is therefore **not independently verified**, rather than silently
reconstructed or marked passed. The principal conditions provided in the task are
mapped to A01/A02/A03/A07/D02, B07, H05, authorization/regression/accounting tests,
D03 evidence limitations and closed gates above. The independent reviewer must
compare the full source artifact before certifying the exact AC numbering.

## 20. Files Changed

- Models/migrations: Conversation/Message public fields; 0015 expand, 0016 resumable
  backfill, 0017 guarded/validated contract. No global PK or secondary-ID migration.
- APIs: common UUID lookup/parser, Chat/Widget serializers/routes, shared Feedback
  boundary, BK-017 report, small BK-016 v2 serializer/view/router specialization;
  v4/v5 changes limited to privacy descriptions.
- Frontend: Chat/Widget API/controller/state/render/main, versioned HTML entries,
  corrected institutional panel copy. No Analytics redesign.
- Tests: F06 adversarial/migration/privacy suites, existing public-contract fixtures
  and expectations, Node UUID fixtures/tests, enhanced Chrome smoke tests and
  reproducible isolated verification/browser launchers.
- Historical migration harness: test-only owner bypass for deliberately dismantled
  old schemas; snapshots compare original pre-UUID columns, retaining all prior
  PK/FK/content checks. The real F06 forward/rollback tests do not use this bypass.
- Docs: integration/Widget/Chat/API/BK-017 guidance, identifier threat inventory,
  F04/F05/v4 boundary clarifications, runbook, report and verification artifacts.

The verification artifact lists exact final changed paths and source hashes.

## 21. Verification

See [machine-readable verification](bk-019-f06-verification.json) for commands,
counts, log hashes and environment limits. Final results are recorded there; no test is considered executed merely because its matrix ID is listed.
No real OpenAI clients are permitted by the Python/browser fixtures.

Reproduction: four expected red security tests and 363 passing existing tests.
Intermediate contract/migration/browser failures were corrected, not hidden or
counted as final acceptance. The first complete implementation regression reported
18 failures / 2,756 passes / one Redis skip, identifying remaining old expectations
and migration-fixture assumptions. A superseded full run was interrupted for fixes.
Final clean regression/check/browser results:

| Verification | Actual final result |
|---|---|
| Full backend, all markers (`-m '' --create-db --reuse-db -q --tb=short -rs`) | **2,780 passed, 1 skipped**, exit 0, 718.10 s (11:58) |
| Skip | `test_jobs_integration.py:89`: `CLARUS_INTEGRATION_BROKER_URL` not configured; no Redis integration acceptance claimed |
| Node, complete suite with 30 s timeout | **224 passed**, zero failed/skipped |
| Real Chrome Panel | **58 passed**, zero failed, clean fixture teardown |
| Real Chrome Chat/Feedback | **60 passed**, zero failed, clean fixture teardown |
| Real Chrome Widget | **PASS**, clean fixture teardown |
| PostgreSQL F06 migration tests | **6 passed**; also included in the full regression |
| Final focused contract checks | **60 passed**; also included in the full regression |
| Ruff / format | Exit 0 / exit 0; **344 Python files formatted** |
| Django check / model drift | Exit 0, no issues / exit 0, no changes detected |
| OpenAPI generation/validation (`--fail-on-warn`) | Exit 0, no warnings/errors |
| `git diff --check` | Exit 0 |

On resumption, no pytest process remained active. The existing full-suite log had
reached 100% and the original process returned exit 0. No second full suite was
started after resumption. A SHA-256 audit matched all **68 runtime/client/test
source files** recorded in the pre-interruption artifact; no implementation changed
after that tested snapshot. The final schema audit confirmed five secure UUID ID
schemas and UUID path parameters, the strict seven-field administrative Feedback
schema without a Message locator, and the explicit legacy integer exception.
The final artifact includes this audit and the complete backend log/hash.

Reproducible local commands (Windows venv from WSL; dedicated container only):

```bash
venv/Scripts/python.exe backend/tests/f06_verify.py --setup
venv/Scripts/python.exe backend/tests/f06_verify.py -m pytest backend/tests/test_f06_public_identifiers.py backend/tests/test_f06_privacy_boundaries.py backend/tests/test_f06_uuid_migrations.py -q --reuse-db
venv/Scripts/python.exe backend/tests/f06_verify.py --database clarus_f06_final -m pytest -m '' --create-db --reuse-db -q --tb=short -rs
node.exe --test --test-timeout=30000 backend/tests/js/*.test.mjs
venv/Scripts/python.exe -m ruff check .
venv/Scripts/python.exe -m ruff format --check .
git -c core.safecrlf=false diff --check
venv/Scripts/python.exe backend/tests/f06_verify.py backend/manage.py check
venv/Scripts/python.exe backend/tests/f06_verify.py backend/manage.py makemigrations --check --dry-run
venv/Scripts/python.exe backend/tests/f06_verify.py backend/manage.py spectacular --validate --fail-on-warn
venv/Scripts/python.exe backend/tests/f06_browsers.py
```

The launcher allows only named `clarus_f06…` disposable databases and verifies the
dedicated loopback PostgreSQL port. Chrome fixtures refuse existing test databases,
use separate ports, forbid provider clients and shut down cleanly. Manual production
inventory, production rollout/lock sizing, screen-reader testing, external SMTP,
operational monitoring and formal F08 acceptance were **not executed**.

## 22. F01–F05 Preservation

No H/F/T algorithm, P2 budget, W=7, L1=60, ledger/reservation accounting, retention
policy, F05 structural certificate, classifier/domain configuration, v4 thematic
retirement or N1/R1/R2 safeguard is changed. Only their public privacy descriptions
and historical tests affected by the additive UUID schema are updated. No snapshot
rewrite, resampling, refund, reset or schedule activation is introduced. Existing
regression tests remain part of the full verification.

## 23. Git State

All work remains uncommitted and unstaged on `feat/bk-019-product-analytcs`,
HEAD `1698940` (`1698940` unchanged from the clean implementation baseline). Exact final
status/diff/untracked inventory and empty staged-diff evidence are captured in the
verification artifact. No existing user work was discarded.

## 24. Production Gates

Base defaults remain: activity=False, themes=False, cohort=False, isolated-test
mode=False, knowledge capture=False; privacy/cohort profiles=None, key ID/revision
empty, W=7. Production settings and release code are unchanged. Test-only fixtures
may explicitly enable isolated profiles; they are not production configuration.
No publication authorization is implied by passing tests.

## 25. F07 Operational Dependencies

Authoritative D03 consumer evidence, approved operator/cutover or real sunset date,
removal/disablement of legacy public integer exposure, production migration/backfill
capacity/lock/recovery plan, writer inventory, coordinated JS cache cutover, session
smokes, monitoring, DB/operator governance and any publication/retention scheduling.
See [runbook](bk-019-f06-runbook.md). These operations were documented, not performed.

## 26. F08 Residual Risks

Person-level interpretation degrades with repeated Conversations; no reliable
per-person cap exists. Exact authorized Feedback/comments/timestamps/counts permit
participation correlation. Authorized `last_login` and secondary sequences remain.
Legacy BK-016 still exposes HIGH global Conversation/Message sequences. UUIDs do not
remove timing/content/participation signals or confer authorization. Independent
privacy acceptance and production release/gate activation remain pending; none of
these risks is formally accepted by this implementation.

## 27. Final Status

**F06 PARTIAL — BK-016 COMPATIBILITY OR D10 EXPOSURE UNRESOLVED**

The secure-surface implementation and completed validation are prepared for
independent review; no final automated test failure remains. The optional Redis
integration test remains skipped as documented. D03 remains
unknown and legacy BK-016 is still an open D10 channel. Exact AC/source-artifact
comparison remains pending. Production deployment and disclosure are not authorized.
