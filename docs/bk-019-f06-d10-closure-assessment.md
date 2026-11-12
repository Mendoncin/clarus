> **Supersessão F08 — estado atual:** a F07 (`bb50979`) retirou do código todas as rotas
> BK-016 v1 (`/api/integration/`), mantendo somente v2 com UUIDv4 público.
> Afirmações abaixo sobre IDs sequenciais expostos por v1, D10 aberto no código
> ou cutover ainda proposto registram o estado observado na F06; não descrevem
> o código atual. A remoção está coberta por `test_f07_operations.py` e pelas
> regressões F06. Não há produção nem ingresso real onde comprovar o cutover.
> A aprovação operacional continua pendente. Ver [F08](bk-019-f08-acceptance.md)
> e [runbook vigente F07](bk-019-f07-operations-runbook.md).

# BK-019-F06 — Final D10 closure assessment and minimal retirement plan

**F06 CODE READY — D10 LEGACY RETIREMENT PENDING F07**

Current strategy: **C — consumer status unknown**. Preferred end state: **A — direct
retirement**, after sufficient consumer evidence or a separately approved breaking
cutover. No deployment-effective v1 shutdown was made. Legacy global sequences are
still exposed; D10 is open. This classification does not certify unavailable AC text
or authorize production publication.

## 1. Repository and Git baseline

Branch `feat/bk-019-product-analytcs`; HEAD
`169894076c40e4cb88299fec23f5b3955ac2401d` (`1698940`). The worktree already contained
the complete uncommitted F06 implementation: 68 tracked files with content diffs,
15 untracked F06 files, and a status-only modification for `activation.js` without a
content diff. Nothing was staged. All **84 existing worktree files** captured by the
assessment baseline remain byte-for-byte unchanged. No reset, clean, branch switch,
staging, commit, push, merge, rebase, amend or PR occurred.

The baseline file inventory, hashes, Git status and final additive paths are in
[assessment evidence](bk-019-f06-d10-closure-evidence.json). The prior
[implementation report](bk-019-f06-implementation-report.md),
[verification](bk-019-f06-verification.json) and
[runbook](bk-019-f06-runbook.md) were inspected and preserved unchanged.

The original standalone Claude pre-analysis, original A–K matrix and original
AC-01–AC-18 text are **unavailable** in the repository, `docs/`, or empty `.claude/`.
Search included hidden repository files outside Git/venv/caches. The implementation
report/JSON contain derivative coverage, not the missing authoritative originals.
This assessment uses the matrix and AC focus associations supplied in the task,
labels them accordingly, and does not reconstruct missing criteria from memory.

## 2. BK-016 v1 endpoint inventory

Here `c` is the internal integer Conversation PK and `m` is the internal integer
Message PK. The Conversation router parameter is a generic `[^/.]+` string resolved
against the integer PK; the Feedback Message parameter explicitly matches digits.
The unversioned `/api/integration/` namespace is v1. No other mounted alias of the
legacy consumption view was found in current project routing.

| Exact v1 route | Method | Authentication / implementation | Public fields and integer exposure | v2 equivalent | Dependency and shutdown behavior |
|---|---|---|---|---|---|
| `/api/integration/sessions/` | POST | `IntegrationCredentialAuthentication`, `HasIntegrationCredential`, `IntegrationSessionView.post`, `issue_session` | Input `external_user_id`, optional metadata `unit/department`; output `token`, `expires_at`. **No Conversation/Message ID** | POST `/api/v2/integration/sessions/`, same view | No first-party Chat/Widget caller; possible external credential-exchange dependency. Full retirement makes old URL 404; existing credentials/sessions remain valid on v2 |
| `/api/integration/conversations/` | POST | `IntegrationSessionAuthentication`, `HasIntegrationSession`, `IntegrationConversationViewSet.create`, `start_as_external` | Exactly `{}` input; output integer `id`, `created_at`, `updated_at`. **Sequence exposed** | POST `/api/v2/integration/conversations/`, UUID `id` | External clients may parse/store integer IDs. Old URL becomes 404; no automatic replay of a possibly committed POST |
| `/api/integration/conversations/` | GET | Same session auth; `list`, `external_conversations` | `{count,next,previous,results}`; each result integer `id`, timestamps. **Sequence exposed** | GET `/api/v2/integration/conversations/`, UUID results | External history/navigation/pagination dependency possible. Old pagination links become unavailable |
| `/api/integration/conversations/{c}/messages/` | GET | Same session auth; scoped `get_object`, `messages` | Page envelope; Message integer `id`, `role`, `content`, `created_at`, `sources:[{document_name}]`, `feedback:null/{rating,comment,updated_at}`. **Message sequence and integer parent path** | GET `/api/v2/integration/conversations/{uuid}/messages/` | Historical clients and stored Conversation references must migrate; old URL 404 |
| `/api/integration/conversations/{c}/messages/` | POST | Same session auth; `messages`, `ask_as_external`, shared turn service | Input only `content`; output `status`, USER/ASSISTANT Message objects with integer IDs. **Intra-turn sequence exposed** | POST same v2 UUID-parent route; both Message IDs UUIDv4 | Old sender URL 404; retry/uncertain-write handling needs client verification |
| `/api/integration/conversations/{c}/messages/{m}/feedback/` | PUT | Same session auth; `feedback`, scoped `feedback_response` / `record_feedback` | Integer parent/Message path; output only `rating`, `comment`, `created_at`, `updated_at`. **Integer locator accepted**, no Message ID returned | PUT `/api/v2/integration/conversations/{uuid}/messages/{uuid}/feedback/` | Cached integer Message references cannot update Feedback after retirement; obtain UUIDs from authorized v2 history |

GET routes also support HEAD; live routes support OPTIONS. HEAD carries no response
body but follows the existing authenticated read/throttle path. Session creation
allows POST/OPTIONS only. Feedback allows PUT/OPTIONS. Retiring the routes also
retires these method variants; the rehearsal checks GET/POST/PUT/OPTIONS/HEAD.

**There is no v1 Conversation detail/retrieve route.**
`GET /api/integration/conversations/{c}/` is already unavailable, so it is not an
additional lost capability. v2 adds scoped GET/HEAD detail with UUID summary fields.
No standalone Message resource, update/delete Conversation operation or public
integer-to-UUID converter exists.

Administrative `/api/integrations/`, `/{id}/`, `/{id}/credentials/` and
`/{id}/credentials/{key_id}/revoke/` are separate institution-admin Token/Session
contracts. They return Integration/credential configuration and permitted secondary
IDs, not Conversation/Message PKs. They remain in the proposed URLconf. The
first-party institutional panel uses these plural administrative paths; Chat and
Widget have no legacy-consumption URL dependency. Repository legacy-consumption
callers found are synthetic tests and historical documentation, not a deployed
external client implementation.

Shared across v1/v2:

| Item | Actual behavior | Retirement consequence |
|---|---|---|
| Permanent credentials | Same IntegrationCredential records and `Integration <key_id>.<secret>` verifier | No rotation/reissue required just to change URL |
| Session tokens | Same opaque IntegrationSession records/verifier; no version field or version binding | Valid v1-issued token works on v2 until existing expiry/revocation |
| Ownership | Same Institution, Integration, Assistant and exact case-sensitive `external_user_id`; User/Widget owners excluded | Preserve existing Integration and identity; creating a different Integration/identity loses this scope |
| Data/services | Same Conversation/Message/Feedback rows, internal PK/FK and `external_conversations`, `start_as_external`, `ask_as_external`, Feedback services | Route retirement requires no new migration, data deletion or Analytics recomputation |
| Throttles | Same credential/IP/session/identity/Assistant keys; neither keys nor sessions contain contract version | URL change does not reset budgets or create separate quotas |
| Revocation | Ordinary credential revocation can leave sessions valid; `revoke_sessions=True` ends them | Preserve the established rule; no emergency rotation is needed for retirement |

## 3. v1 shutdown impact assessment

Removing the legacy router registration closes the confirmed Conversation/Message
sequence channel, including integer Feedback lookups. Removing the old session
alias additionally retires the entire v1 namespace. The session alias alone does
not leak these sequences; retaining only it would not reopen D10, but complete
retirement gives one supported consumption namespace. The proposed full-retirement
patch removes that alias as well and explicitly records its additional break.

| Client/deployment dependency | What breaks / required migration |
|---|---|
| Old URLs and old pagination links | 404 after approved retirement; configure `/api/v2/integration/` for every operation and reconstruct pagination from v2 responses |
| Integer `id` parsing, validation, sorting or arithmetic | UUID strings require opaque string handling; do not derive chronology from UUID magnitude |
| Stored integer Conversation IDs | They are not valid v2 IDs. Re-list the same identity's authorized v2 Conversations and persist returned UUIDs |
| Stored integer Message IDs / Feedback paths | Reload authorized v2 history and persist UUID Message IDs; update PUT paths |
| Existing credentials/tokens | Remain usable on v2 under unchanged availability/expiry/revocation; old exchange URL itself stops working |
| Historical Conversations | Backfilled `public_id` values and original FKs remain; scoped v2 listing/history/detail expose old records without an integer converter |
| `external_user_id` | Preserve the exact existing value and Integration/Assistant scope; metadata does not supply authorization |
| Retry/error handling | Unmatched-route 404 is an intentional breaking result. Clients expecting JSON/401/405 must handle it. A timed-out/in-flight old POST may already have persisted USER: inspect v2 history before deliberate retry; never automatically replay |
| Monitoring and caches | Update normalized route/method/status dashboards, probes and client config; drain old workers/in-flight responses and invalidate cached legacy responses before declaring new sequence emission stopped |
| Documentation/examples | Current primary integration guide already uses v2; legacy references in historical reports/tests are explicit. At cutover update live schema descriptions, G06 expectations and removal notices |

The minimal response proposed is **ordinary uniform 404 with DEBUG=False**, without
redirect, object lookup, credential lookup or resource-existence distinction. It is
the standard Django HTML unavailable response, not a promised DRF JSON body.
The rehearsal verifies identical bodies across known/foreign/missing/malformed
paths and missing/invalid authentication, zero database queries, no Location header,
and empty HEAD bodies. A valid old token also gets 404 on retired routes. If a
contractually required JSON 410 is chosen by F07, a small namespace-level tombstone
would need separate review/tests; it is unnecessary for closing this channel and
was not introduced. Never redirect integer URLs to resource UUIDs.

Re-listing preserves authorized access but cannot always reconcile ambiguous
client-local integer references to UUID-only results. If an identified consumer
needs exact reconciliation, F07 must authorize a **bounded, out-of-band** procedure:
prove client ownership and exact Integration/identity scope first, map only its
already-held authorized references, transfer only required mappings through the
approved private channel, limit retention/access and audit completion. Do not
create a public resolver, accept arbitrary global integer probes, export platform
mappings or put mapping pairs in monitoring logs. No mapping was generated here.
Past integer observations already stored by clients cannot be erased by retirement.

## 4. External-consumer evidence and classification

**EXTERNAL_CONSUMER_STATUS_UNKNOWN** — current assessment, not an inference from the
previous report. A fresh connection to the configured loopback development DB was
verified as non-production-selected and opened with `default_transaction_read_only=on`;
`SHOW transaction_read_only` returned `on`. Only aggregate metadata was selected:

| Distinct claim | Current evidence | Conclusion |
|---|---|---|
| Model/API implementation exists | Current models, routing, serializers, auth, services, schema, tests and guide | Confirmed implementation |
| Integration configured | Local Integration count 0; active 0/inactive 0 | None in this local DB; deployed inventory unknown |
| Credential issued | Local count 0; unrevoked 0/revoked 0; issuance range null | No local lifecycle evidence; no production claim |
| Session created | Local count 0; unexpired/unrevoked 0; revoked 0; issuance range null | No local sessions; no production claim |
| Actual external requests occurred | No accessible operational route logs/monitoring/deployment records or external client code found | Not confirmed; source/tests/docs do not prove traffic |
| Active integer-ID dependency | No authoritative consumer/owner/client-storage attestation accessible | Not confirmed; absence is also not established |

No credential material, hashes, tokens, Message content, identities or session
metadata were read/exported. No operational credential/session was issued, rotated,
revoked or modified. Synthetic test fixtures are not operational evidence. No
production connection or monitoring account was accessed. A loopback development
inventory is not a production inventory, including if zero records are returned.

## 5. Alternatives A/B/C

| Strategy | Preconditions | Smallest defensible work | Current decision |
|---|---|---|---|
| **A — direct retirement** | Sufficient authoritative evidence of no dependent clients, **or separately approved breaking cutover** | Remove legacy consumption registration; remove old session alias for full v1 retirement; preserve v2/admin/services/data; replace legacy expectations with retirement tests and update docs/schema | Preferred end state; operational prerequisite not met |
| **B — controlled transition** | Confirmed active dependent clients and an approved transition | Identify clients/owners, actual sunset date, migration instructions/monitoring, prohibit new v1 onboarding, then perform A | Conditional only; no approved date or owner invented. D10 stays open until disabled |
| **C — unknown status** | Evidence cannot establish absence or dependency | Preserve current availability; prepare exact diff, retirement rehearsal and F07 checklist; resolve the operational decision | **Selected now**; not approval of indefinite legacy retention |

No additional runtime feature flag or compatibility framework is needed. Deploying
a disabled-by-default legacy switch would itself impose the unapproved breaking
cutover. Existing product decisions D01–D09 do not establish the missing consumer
facts or approve a specific unknown-consumer shutdown date.

## 6. AC-01–AC-18 compliance matrix

There is exactly one row per requested identifier. **No original criterion text is
available.** Associations below marked “task focus” come solely from this task's
explicit focus list; they are not quotations or reconstructed acceptance wording.
No criterion receives PASS from an unavailable original. PARTIAL / OPERATIONAL
DEPENDENCY capture known supplied-focus blockers, while exact original conformance
remains unverified for all 18. F06 must obtain the authoritative artifact for the
independent reviewer; operational/privacy owners below concern the concrete gaps.

| AC | Original requirement / supplied task focus | Current code evidence | Actual test evidence | Status | Concrete remaining gap | Minimal remediation | Owner |
|---|---|---|---|---|---|---|---|
| AC-01 | Original unavailable; no focus supplied | Prior report has no authoritative numbered mapping | 421 checks cannot establish missing wording | NOT VERIFIED | Source text absent | Obtain original; compare without inventing wording | F06 |
| AC-02 | Original unavailable; no focus supplied | Same source limitation | Same limitation | NOT VERIFIED | Source text absent | Obtain original and map existing evidence | F06 |
| AC-03 | Original unavailable; task focus A01/A02/A03/A07/D02 | Secure UUID sources/scoped lookups; v1 integers remain | Current F06 public-ID tests passed, including separate-thread intra-turn tests; G06 confirms open legacy | PARTIAL | Global closure still has legacy exposure; exact text absent | Authorized v1 retirement after consumer decision; reviewer checks original | F07 |
| AC-04 | Original unavailable; no focus supplied | No authoritative numbered requirement | No exact-criterion result asserted | NOT VERIFIED | Source text absent | Obtain original and compare | F06 |
| AC-05 | Original unavailable; no focus supplied | No authoritative numbered requirement | No exact-criterion result asserted | NOT VERIFIED | Source text absent | Obtain original and compare | F06 |
| AC-06 | Original unavailable; task focus B07 and exact Feedback boundary | Report serializer excludes locator; Feedback exact, scoped, outside DP | Current B07/C06, Feedback reporting/schema and v5 stability tests passed | NOT VERIFIED | Exact original wording absent; known focus covered | Compare original; preserve explicit boundary | F06 |
| AC-07 | Original unavailable; task focus A01/A02/A03/A07/D02 | Secure surfaces UUID; legacy still global sequence | Current structural tests pass; legacy exposure test passes by confirming risk | PARTIAL | Same open legacy channel; exact text absent | Approved route retirement and external verification | F07 |
| AC-08 | Original unavailable; no focus supplied | No authoritative numbered requirement | No exact-criterion result asserted | NOT VERIFIED | Source text absent | Obtain original and compare | F06 |
| AC-09 | Original unavailable; task focus H05 | Panel/OpenAPI label Conversation unit, k limitation and exact Feedback | Current H01/H05 wording/schema test passed | NOT VERIFIED | Exact original wording absent | Compare original; no new person-level claim | F06 |
| AC-10 | Original unavailable; task focus compatibility and sunset | v2 exists; v1 accessible; no consumer-version binding | New rehearsal proves shared token/history continuity; G06 confirms legacy | OPERATIONAL DEPENDENCY | Consumer inventory/cutover approval; conditional sunset date/operator absent | Complete §9; choose A or approved B; no invented date | F07 |
| AC-11 | Original unavailable; no focus supplied | No authoritative numbered requirement | No exact-criterion result asserted | NOT VERIFIED | Source text absent | Obtain original and compare | F06 |
| AC-12 | Original unavailable; task focus E/F/G/B authorization | Existing owner/tenant/session/identity scopes preserved | Current F06, integration, Feedback and institution-isolation suites passed | NOT VERIFIED | Exact original wording absent | Compare original; retain scope-before-lookup | F06 |
| AC-13 | Original unavailable; no focus supplied | No authoritative numbered requirement | No exact-criterion result asserted | NOT VERIFIED | Source text absent | Obtain original and compare | F06 |
| AC-14 | Original unavailable; task focus H/F/T/ledger/retention/F05 | No existing file changed during assessment | Current accounting, N1, F05 structural and migration regressions passed; baseline hashes preserved | NOT VERIFIED | Exact original wording absent | Compare original; no algorithm/accounting edits | F06 |
| AC-15 | Original unavailable; task focus unchanged safeguards/gates | Gates False, profiles None, W=7; proposed patch not applied | Current K01/structural gate tests, checks and source audit passed | NOT VERIFIED | Exact original wording absent | Compare original; keep production locks closed | F06 |
| AC-16 | Original unavailable; task focus residual risks without fabricated acceptance | Exact Feedback, k-Conversations, secondary IDs and legacy risk documented | Current boundary/text tests pass; formal acceptance not executed | NOT VERIFIED | Original text and formal F08 decision absent | Independent residual-risk/privacy review; no implied acceptance | F08 |
| AC-17 | Original unavailable; no focus supplied | No authoritative numbered requirement | No exact-criterion result asserted | NOT VERIFIED | Source text absent | Obtain original and compare | F06 |
| AC-18 | Original unavailable; task focus objective completion conditions | Implemented secure contracts ready; legacy still mounted | Current G06 still exposes integers; simulated retirement is not deployment closure | OPERATIONAL DEPENDENCY | Accessible v1 sequences and original completion text absent | Complete approved A/B cutover, verify public closure, compare original | F07 |

## 7. Adversarial matrix coverage

Current results are from **2 new rehearsal tests + 403 selected regressions + 16
preservation regressions = 421 passed**, with no failed/skipped test in these runs.
The complete original matrix wording is missing; coverage is grouped according to
identifiers/meanings explicitly supplied in the task. It is not an invented exact
one-test-per-original-case certification.

| Matrix IDs | Evidence exercised in this assessment | Classification / remaining dependency |
|---|---|---|
| A01/D02 | Existing `test_A01_D02_conversation_gap` | Executed and passed; UUID source verified, no public global delta on secure paths |
| A02/A03 | Existing real Widget/v2 HTTP turn with five interleaved foreign Messages on another DB thread | Executed and passed; internal gap exists, public UUID-only responses |
| A04 | Existing integer/invalid Chat URL and object-unavailability tests | Executed and passed; no integer resolver |
| A05/A06 | Known foreign/user/session UUID tests | Executed and passed; scoped uniform denial |
| A07 | Strict payload/UUID schema/path tests and Feedback schema | Executed and passed on secure paths; G06 remains explicit exception |
| A08 | Reused Chat/Widget/v2 history/Feedback tests; new shared-token retirement continuity test; migration workflow test | Executed and passed; Chrome/Node prior baseline only |
| A09 | Existing six PostgreSQL migration tests, including backfill/resume/concurrent inserts | Executed and passed |
| A10 | Existing guarded downgrade/incomplete rollout tests | Automated regression passed; production recovery plan remains manual F07 |
| B01–B06 | Existing complete Feedback suite, institution-isolation suite and v2 wrappers | Executed and passed: exact updates, ownership, admin scope, filters/counts |
| B07/B08 | Strict report/schema fields and no private Message/evaluator output tests | Executed and passed; direct locator absent |
| C01–C05/D01 | Existing v5 Feedback-vs-snapshot/ledger equality and GET/HEAD tests | Executed and passed; no redraw/budget mutation. Existing v4 equivalent is prior full baseline, not rerun here |
| C06 | Locator-removal test plus explicit remaining timestamp/comment risk | Automated regression passed; full privacy acceptance remains manual F08 |
| D03 | Existing institution-summary contract preserved by hash; prior full baseline equivalent | Covered by existing equivalent; summary-specific test not rerun in this assessment |
| E01–E06 | Existing grouped malformed/numeric/missing/removed/foreign resource and ownership tests | Executed equivalents passed; exact unavailable original case wording unverified |
| F01–F06 | Existing Feedback Widget missing/bad/expired/revoked token, wrong Assistant/session tests plus foreign UUID tests | Executed equivalents passed; full `test_widget.py` / browser smoke not rerun |
| G01–G05 | Existing integration suite and secure v2 identity/tenant/renewal/token wrappers | Executed and passed; shared throttling tests also passed |
| G06 | Current `test_G06_legacy_is_still_an_open_D10_channel` | Executed and passed **by confirming accessible integers**; retirement operationally blocked |
| H01–H04/H05 | Existing panel/OpenAPI privacy text assertions | Executed equivalents passed; k-person risk acceptance not claimed |
| I01–I04 | Existing N1 failed contribution, late diagnostics, other tenant, no diagnostic read, v5 availability test | Executed equivalents passed; no new private-event-dependent state |
| J01–J03 | Existing role/staff/model-registration test in privacy-boundary suite | Executed and passed |
| K01 | Unmocked closed defaults plus fresh settings snapshot | Executed and passed |
| K02–K05 | Cohort accounting, F05 structural certification, selected no-resampling/lifetime-budget/N1 and migration tests; all original files hashed unchanged | Executed equivalents passed; complete F01–F05 suite remains prior 2,780-pass baseline, not rerun |
| Proposed retirement (additional) | Uniform no-query 404/OpenAPI removal and shared credentials/sessions/history/Feedback rehearsal | Two tests executed and passed **only in isolated test URLconf**; real v1 remains enabled |

## 8. Minimal F06 changes made

Only four new files were added; all preexisting files remain unchanged:

- `backend/tests/test_f06_legacy_retirement_plan.py`: two retirement-rehearsal tests,
  filling the missing cutover coverage without duplicating the integration stack.
- [Proposed routing diff](bk-019-f06-legacy-retirement-proposed.patch): **not applied**.
  It removes the v1 Conversation registration, obsolete URL-module import and old
  session alias. `git apply --check` passes. The candidate source was also loaded
  in memory and its actual routing graph verified: 13 current patterns, nine after
  proposal; admin/v2 routes remain. This is evidence preparation, not publication.
- This 16-section report and its [evidence JSON](bk-019-f06-d10-closure-evidence.json).

No production URLconf/view/serializer/authentication/migration, no existing test
expectation, no feature flag or privacy mechanism was changed. The old G06 test
still asserts real legacy exposure. The rehearsal does not silently mark v1 retired.

After approval, the routing diff is the runtime core of the cutover, not a complete
release bundle. Before deployment: replace the live G06 legacy-positive expectation
with a real retired-route assertion; move reusable legacy endpoint workflow tests
to v2/UUID fixtures while preserving internal-service PK tests; update schema/guide
legacy-state descriptions and sunset notices; run the relevant/full regression.
Do not delete `IntegrationConversationViewSet` or shared services merely because its
legacy registration is removed: v2 inherits that implementation. Do not reintroduce
an integer alias to keep old tests green. Production execution is F07 work.

## 9. Concrete F07 operational verification checklist

1. Name the accountable operator and enumerate actual deployed environments,
   ingress proxies/gateways, worker versions and API clients; distinguish demos.
2. With already authorized access, record non-sensitive registered/active Integration
   counts and credential issue/revoke ranges. No credentials/hashes/tokens exported.
3. Record session issue/expiry/revocation aggregates. Keep “configured”, “issued”,
   “session created”, “actual request” and “active integer dependency” as separate claims.
4. Obtain existing normalized route/method/status/time-bucket traffic evidence.
   Choose/document an observation window that covers infrequent/seasonal consumers;
   zero recent requests alone is insufficient. Do not log raw integer paths, headers,
   external identities, bodies or Message content to invent new monitoring evidence.
5. Obtain consumer-owner attestation of deployed URLs, integer parsing/storage,
   Feedback links, pagination, error/retry behavior and required historical references.
6. Classify absence/dependency/unknown with dated evidence and reviewer identity.
   If unknown persists, explicitly block affected cutover and D10 closure.
7. Choose A with sufficient evidence or separately approved breaking cutover. If
   active clients require B, identify each client/owner, prohibit new v1 onboarding,
   approve an **actual sunset date**, communicate it and track migration completion.
   Date/operator are presently **pending**, not invented or tacitly approved.
8. Migrate each client using the same Integration and exact identity, UUID listing/
   history and unchanged credentials/sessions. Approve any bounded out-of-band
   mapping separately; no public converter. Rehearse failures and in-flight POST recovery.
9. Prepare the reviewed routing/test/doc cutover bundle; inspect reverse-proxy
   rewrites, aliases, API caches and long-running workers. Drain legacy in-flight
   generation responses so no old worker emits integers after the asserted closure.
10. Execute only the approved production rollout; verify old namespace known/missing/
    foreign-shaped URLs uniformly unavailable from external ingress, no redirects or
    old cache responses, v2 workflows/old sessions intact, and no PK aliases anywhere.
11. Monitor normalized legacy rejection and v2 auth/4xx/5xx/429 aggregates, avoid blind
    POST retries, and use a reviewed forward recovery plan. Do not silently restore
    public integer IDs as rollback. Record the actual closure evidence/time.
12. Hand residual-risk and release evidence to F08. D10 retirement does not activate
    protected Analytics publication or authorize a production profile.

## 10. F08 residual-risk dependencies

Formal privacy/release assessment remains pending: Conversation-level adjacency
and k-Conversations per person; exact institution-authorized Feedback comments,
timestamps/counts; authorized `last_login`; secondary sequential identifiers;
historical integer observations retained by consumers; and any transition-period
legacy exposure. No per-person cap, tracking, fingerprinting, DP Feedback noise or
new privacy acceptance is introduced. F08 decides residual acceptance and protected
Analytics publication separately from F07 route retirement. Gates remain closed.

## 11. Remaining integer-ID exposure inventory

Current accessible legacy contract still emits Conversation integers on list/create
and Message integers on history/turns. Conversation integer paths and Message
integer Feedback paths remain accepted within the original authorized scope.
Feedback PUT returns no Message ID, but its integer locator must retire with the
other legacy routes. HEAD/OPTIONS retain route availability/metadata as described.
The old session exchange exposes no Conversation/Message sequence. Plural admin
Integration IDs and other D09 secondary IDs remain intentional separate residuals.
No secure Chat/Widget/v2 Conversation/Message PK alias was found or added.

## 12. Exact tests executed and results

These are **new executions during this assessment**:

| Execution | Result |
|---|---|
| `test_f06_legacy_retirement_plan.py` in isolated PostgreSQL `clarus_f06_closure` | **2 passed**, 6.75 s, exit 0 |
| Focused F06/integration/Feedback/isolation/cohort/F05 regression command below | **403 passed**, 79.37 s, exit 0 |
| Six migration tests + selected N1/no-redraw/lifetime-accounting regressions | **16 passed**, 18.08 s, exit 0 |
| `ruff check .` | Exit 0 |
| `ruff format --check .` | Exit 0; 345 Python files formatted |
| Django `check` | Exit 0; no issues |
| `makemigrations --check --dry-run` | Exit 0; no changes detected |
| `spectacular --validate --fail-on-warn` | Exit 0; no stderr warnings/errors |
| `git apply --check` on proposed diff | Exit 0; **patch not applied** |
| In-memory proposed routing source + fresh settings audit | Passed; 13 actual / nine proposed patterns; all gates closed |
| `git diff --check` and baseline source-hash preservation | Passed; full details in evidence JSON |

All Python tests use the existing provider-client prohibition and fake RAG. No
real OpenAI call. Tests wrote only dedicated disposable PostgreSQL fixtures, never
operational integrations. There was one pytest process at a time.

The 403-test command, preceded by
`venv/Scripts/python.exe backend/tests/f06_verify.py --database clarus_f06_closure`:

```bash
-m pytest backend/tests/test_f06_public_identifiers.py backend/tests/test_f06_privacy_boundaries.py backend/tests/test_integrations.py backend/tests/test_integration_throttling.py backend/tests/test_integration_openapi.py backend/tests/test_feedback.py backend/tests/test_feedback_openapi.py backend/tests/test_institution_admin_isolation.py backend/tests/test_cohort_api.py backend/tests/test_cohort_accounting.py backend/tests/test_f05_structural_contract.py -q --tb=short --reuse-db
```

The evidence JSON contains every exact argv, output/log hash, selected preservation
node ID, current route graph, source availability and Git inventory.

**Historical reported baseline only:** 2,780 backend passes/one Redis skip, 224 Node
passes and previous Chrome successes. They were inspected as prior evidence and
were **not** rerun or counted as assessment executions.

## 13. Unexecuted/manual checks

No production inventory/traffic observation, deployed-client interview, client
storage mapping, approved sunset, proxy/worker drain, production migration,
production retirement or external ingress post-cutover check was performed.
The original Claude artifact comparison, formal F08 acceptance, full 2,780-case
suite, Node/Chrome suite and external SMTP/screen-reader acceptance were not executed
in this assessment. Browser/Node code is unchanged; prior evidence is labeled above.
Hypothetical URLconf 404 checks do not establish that production v1 is unavailable.

## 14. H/F/T, F05 and gates preservation

All existing implementation files, migrations, tests and reports remain identical
to the assessment baseline. No H/F/T, P2, W=7, L1=60, ledger, reservation, retention,
F05 certificate/domain/classifier, v4 retirement or N1/R1/R2 behavior was modified.
Representative regressions and exact snapshot/ledger equality passed.

Fresh settings audit: activity=False, themes=False, cohort=False, isolated-test
mode=False, knowledge capture=False; privacy/cohort profiles=None; observation
window=7. Production configuration files are unchanged. GET/HEAD tests verify no
business/accounting mutation; normal authorized-read cache throttling remains as
before. No new production gate or default-off breaking switch exists.

## 15. Final Git status

Same branch and HEAD; empty staged diff; no commits or Git history changes.
All initial modified/untracked files are preserved. This assessment adds only the
new test, proposed patch, report and evidence JSON. Full baseline/final status,
per-file hashes and preservation assertions are in the evidence artifact.

## 16. Recommended next action and blockers

**F06 CODE READY — D10 LEGACY RETIREMENT PENDING F07**

F07 should obtain authoritative deployment/consumer evidence and a dated owner
confirmation, then approve A or a bounded B and perform the tested route cutover.
Use C until that decision is established; indefinite legacy operation is not an
approved resolution. The exact proposed diff is reviewable and is not applied.

Remaining blockers are explicit: unknown external-consumer dependency; unapproved
cutover/sunset/operator; currently accessible legacy integers; unavailable original
AC/matrix text for exact independent comparison; and separate F08 privacy/release
acceptance. No protected Analytics production publication is authorized here.
