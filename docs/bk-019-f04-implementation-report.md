# BK-019-F04 — Cohort privacy foundation and accounting v2

> Historical report for the partial implementation. Current decisions, corrected
> F coverage and final validation are in [the closure report](bk-019-f04-closure-report.md)
> and [statistical notes](bk-019-f04-statistical-notes.md). Statements below about
> unapproved P2/W, selective F width and missing T integration describe that baseline.

## 1. Implementation Summary

**F04 PARTIAL — PRODUCT DECISIONS REQUIRED.** Independently testable H/F/T
mechanisms, cohort aggregation, exact distribution calculations, cohort accounting,
additive storage, database append-only protections, internal H/F publication and
a separate proposed API v5 are implemented. Production publication remains disabled.
Thematic publication lifecycle remains blocked: N2 and independent coverage of the
cohort observation window are unresolved. BK-019 is not reported complete.

No production profile, B_max, observation window or category thresholds were
approved or installed. No production connection, migration, publication, Git branch
change, commit, push or PR was performed.

## 2. Repository Baseline

- Branch: `feat/bk-019-product-analytcs`.
- HEAD: `d7e204f072311c565fd3d76f22344a96e366e988`.
- Initial working tree: clean.
- Confirmed F01 commits in history: `a122767` (read/write separation), `04a01d6`
  (pending publication), `d7e204f` (report). Source and regressions also establish
  Institution locking, active/creation eligibility, durable command transactions,
  classification semantics and no reader publication.
- Existing API definitions version: **4**, preserved. New separate contract: **5**.
- Inspected `privacy.py`, `privacy_accounting.py`, `disclosure.py`, `monthly.py`,
  contribution aggregation, Conversation/Message persistence, original-turn capture,
  marks, coverage, D8, serializers, panel and test privacy fixtures before editing.
- Existing mechanism is an exact two-sided geometric sampler, implemented as the
  difference of two independent geometrically distributed integers using exact
  Bernoulli trials with `secrets.randbelow`; it was reused without alteration.
- V1 models/migrations, including legacy tombstone seeding and rollback guard,
  were inspected and preserved. The old verification base database had no ledger
  table; that observation says **nothing about production**. F04 verification uses
  its own isolated database, described below.
- No standalone F03 report or original backlog file was found in this checkout.
  The explicit F03 recommendations in the task and existing repository decision
  documents supplied context. No missing source was treated as product approval.

## 3. Confirmed Architecture and Deviations

Architecture C is implemented: first-USER cohort, fixed observation window,
separate H/F/T vectors, and costs composed over covered cohorts. V2 extends the
existing numerical mechanism/accounting rather than replacing the v1 system.

Conservative implementation choices:

- Any v1 history for an Institution blocks independent v2 draws until an audited
  compatibility/migration design exists; known costs are still evaluated.
- Unknown v1 costs are errors/blockers, never zero.
- A changed profile must start in compatible future months. A cohort month cannot
  mix profile digests. Quarterly inputs must have identical profiles; compatible
  mixed-q convolution is deliberately not inferred.
- T aggregation, vector mechanism, recurrence calculation and quarterly
  post-processing are testable. Its real writer remains explicitly closed, even
  if an isolated test bypasses general release approval.
- The default v4 endpoint/panel stays compatible. V5 has a separate endpoint and
  prepared renderer; the panel does not automatically opt into it.

The blocked T writer needs a reviewed operational coverage/retention integration
for `[cohort start, cohort month end + W)`, including cross-month marks. Existing
N1 month certification cannot establish that new claim. This is not supplied by
setting a flag or by the statistical false-positive calculation.

## 4. Cohort and Observation-Window Semantics

One complete Conversation is the unit. Adjacency adds/removes that Conversation
and its eligible derived records. No natural-person or Widget-session grouping is
inferred. Institution ownership uses existing FKs and tenant consistency filters.

`min(Message.created_at WHERE role='user')` establishes its UTC calendar cohort.
Conversation creation time is never substituted. An empty/no-USER Conversation
contributes zero. Events are admitted only in `[first USER, first USER + W)`.
All H/F/T inputs for one aggregation come from one PostgreSQL statement/MVCC
snapshot. SQL returns only counts, flags and authorized taxonomy codes, not texts.
The existing exact fallback content comparison remains inside SQL.

W=7 is used **only in candidate test fixtures**. The production window setting is
`None`. Finalization is calendar month end plus **W+1 days**, independent of
private activity; for W=7 the threshold is 00:00 UTC on day 9 of the next month.

Later months do not acquire another contribution from an old Conversation.
Long-running/resumed Conversations are intentionally undercounted: later questions
and answers outside W disappear from these estimands. This is not an unrestricted
Message total. Parallel composition assumes ordinary persistence retains the
first USER timestamp/role; privileged historical edits/backdating are outside that
assumption and must not become an operational import path without review.

## 5. H — Utilization/Intensity Family

Each eligible Conversation contributes one unit to exactly one candidate cell:
1, 2–4, or at least 5 persisted USER questions inside W. Technical attempts count
without requiring an ASSISTANT response. The add/remove L1 sensitivity is 1.

Three independent cell noises form **one sensitivity-1 vector release**, with
cost `1/q_H`, not `(1/q_H)^3`. T01 is the sum of those protected cells; there is
no separate total draw. Its count interval uses the exact distribution of their
sum, then clamps endpoints to nonnegative integers.

Intensity uses nonnegative projected protected cells, normalized to 10000 basis
points with deterministic integer rounding. These proportions are point estimates,
not confidence intervals. **T02 changes product meaning** from raw Message count
to question intensity per Conversation. This remains a proposed contract change.

## 6. F — Conversation-Level Fallback Family

The disjoint cells are answered Conversations with at least one deterministic
fallback, and answered Conversations without one, using responses inside W.
Unanswered technical attempts enter neither cell. Multiple responses/fallbacks
within a Conversation do not create additional contributions. Sensitivity is 1.

The new estimand is the percentage of **answered Conversations** experiencing at
least one deterministic fallback. The RAG classifier is unchanged; this is not the
percentage of responses that were fallbacks.

Each cell receives independent exact geometric noise. A simultaneous confidence
rectangle is projected through `a/(a+b)` with exact Fractions, then rounded
outward to basis points. Release requires a positive protected lower denominator,
feasible cell ranges and outward-rounded width <=1500 basis points. All branches
use protected values and public mechanism parameters, including negative/zero
noisy cells. No raw numerator/denominator selects publication status.

**Coverage limitation:** the unconditional guarantee regards the confidence
procedure in which withholding means the full [0,1] set. It does not promise 95%
coverage among intervals actually emitted. At synthetic q=1/2 and true cells
(10,30), exact finite-support enumeration with an explicit omitted-mass bound
places conditional coverage below **6.44%**. This is a mathematical counterexample,
not P1/P2/P3 utility approval. Low/medium-volume conditional bounds are recorded in
the utility artifact. The resulting product interpretation needs review.

## 7. T — Knowledge-Gap Family

The existing five-category taxonomy, conservative classifier, `unknown`, N1 and
N2 restrictions are preserved. There is no new LLM classifier or question copy.
Two nullable derived fields were added to KnowledgeGapMark: `cohort_month` and
`observation_days`. Existing rows remain NULL; they are never reconstructed from
Message ordering or upgraded by later `get_or_create` calls.

On authorized prospective original-turn capture, the actual persisted response is
verified against the existing deterministic classifier and its Conversation.
First USER time and W determine metadata eligibility. Event-month storage and D8
cleanup remain unchanged. Capturing metadata requires an explicit configured
window; production has none. The authorized category or unknown is preserved.

Distinct approved categories receive `60/k` integer units for k=1..5. Their sum is
60; unknown is excluded. Add/remove sensitivity is **60 units**, and T noise uses
cost `(1/q_T)^60`, not sensitivity-1 calibration. No category-level raw weights
reach an API.

A one-sided threshold for each of the fixed five protected cells uses exact noise
tails; the union bound is at most 1% for categories with **zero protected input**.
This proves no semantic classifier error rate. T's monthly statistics and
three-month post-processing are independently testable; actual thematic
publication and the API themes array remain blocked.

## 8. Exact Privacy Analysis

For one cell, `P(Z=z)=(1-q)/(1+q) q^|z|`, with infinite integer support. Independent
coordinates yield likelihood ratio at most `q^(-||d||_1)`. Hence family costs are
`exp(epsilon_H)=1/q_H`, `exp(epsilon_F)=1/q_F`, and
`exp(epsilon_T)=(1/q_T)^60`. No floats authorize release.

For c cells, their noise sum is `NB(c,q)-NB(c,q)`. Its exact PMF at z>=0 is

`q^z (1-q)^(2c) sum_{k>=0} C(k+z+c-1,c-1) C(k+c-1,c-1) q^(2k)`.

The coefficient is a polynomial in k. Newton finite differences and
`sum C(k,j)x^k = x^j/(1-x)^(j+1)` evaluate the infinite series exactly. A second
polynomial-geometric identity sums its infinite tail. Monotone integer search
finds the minimal radius. There is no normal approximation, fixed unverified
radius, Monte Carlo proof or truncated sampler.

H uses the exact three-cell sum radius with tail <=1/20. F uses per-cell tail
<=1/40, giving simultaneous coverage at least `(39/40)^2 > .95` before selection.
Quarterly F uses sums of three noises in each cell. T chooses t with
`5 P(S>=t) <= .01`; symmetry gives the exact tail calculation. These are utility
coverage probabilities, not DP delta. The numerical mechanism is pure epsilon DP
under its declared adjacency, conditional on the stated architecture assumptions.

## 9. Cohort-Aware Ledger and B(m)

AnalyticsCohortRelease records Institution, family, canonical month, partition,
mechanism, exact rational cost, complete public profile/version/digest, explicit
covered cohort bounds, immutable protected vector and creation time. The current
monthly design enforces `cohort_start=cohort_end=month`.

`exp(B(m))` is the exact product of costs covering m. H/F/T for m compose
sequentially. Truly disjoint first-USER cohorts compose in parallel, so the
long-horizon bound is `max_m B(m)`, not a product over all later calendar months.
Every existing row is validated. Same-cohort ceilings cannot be increased by a
profile transition. Future profiles do not remove any old charge or tombstone.
V1 reservation also checks v2 history, preventing an incompatible draw in reverse.

## 10. v1/Legacy Compatibility

V1 ledger rows, snapshots, profiles and historical migrations are unchanged.
Because v1 did not record cohort attribution, F04 conservatively models its cover
as universal rather than assigning cost to its publication month. Known v1 costs
are multiplied into every affected cohort; unknown cost blocks accounting.
An orphan historical snapshot also blocks v2. An Institution with any incompatible
v1 history receives no independent v2 draw. Snapshot deletion never refunds cost.

Production record existence is **unverified**. The prepared read-only repeatable-read
SQL procedure is in `docs/audits/bk-019-f04-legacy-read-only.sql`; it inspects
schema, profiles, unknown costs, orphan snapshots, tombstones and ownership.
It has not been executed in production. An authorized audit must precede any
production migration/activation; current disabled flags do not establish emptiness.

## 11. Append-Only Protections

PostgreSQL triggers reject UPDATE/DELETE and statement-level TRUNCATE on both v1
and v2 release tables. There is no application flag, GUC, admin-button exception or
runtime bypass. Snapshots remain deletable; their release evidence is permanent.
Readers verify v2 snapshot content against the immutable protected evidence.
Migration reversal cannot discard consumed v2 records; the original v1 rollback
protection remains in its original migration.

Schema owners/superusers can alter/drop triggers or tables, change replication
settings, restore backups or remove databases. Those privileged operations remain
outside the application guarantee. Production role ownership/DDL privileges need
audit; no production roles were changed or assumed to be restricted.

Django's disposable test flush requires owner maintenance. A test-only harness
explicitly disables **only the truncate trigger during teardown**, restores it
immediately, and requires a `test_` PostgreSQL database. The triggers remain on
for ordinary TRUNCATE assertions. Existing deliberate ledger-corruption tests now
use an explicit schema-owner helper to preserve their fail-closed reader checks.
No application code imports this helper.

## 12. Schema and Migrations

New additive migrations only:

- `conversations/0009_knowledgegapmark_cohort_month_and_more`: nullable prospective
  cohort/window evidence; no data backfill.
- `institutions/0004_analyticscohortrelease_analyticscohortsnapshot_and_more`:
  v2 release/snapshot models, unique Institution/family/month key independent of
  definitions version, family and cohort-coverage checks.
- `institutions/0005_release_append_only`: PostgreSQL release protections and
  guarded reversal.

Historical migrations were not edited. Migrations ran only in disposable test
PostgreSQL databases. Populated historical fixtures verify preservation and NULL
cohort metadata. Existing migration tests now use historical models/projections
when operating against historical schemas.

## 13. Publication Lifecycle

`analytics_cohorts --month YYYY-MM --family H|F|T` is the new internal writer.
There are no force, privacy-profile or approval arguments and no new scheduler.
For H/F it uses an outer durable transaction, locks Institution, revalidates gates,
profile and active status, checks creation/calendar eligibility and exact accounting,
then atomically inserts release and snapshot. Errors roll both back.

Uniqueness plus the Institution lock serialize same-month sampling and competing
family reservations. Retry, post-commit output errors, definition/profile changes
and deleted snapshots do not create another draw or charge. Readers do not publish.
T immediately remains unavailable pending its separate lifecycle prerequisites.
D8 cleanup and its existing operational command remain independent and unchanged.

Quarterly F requires all three calendar-month protected inputs and matching
profile/taxonomy evidence. It sums their immutable protected cells, then applies
the exact three-noise interval. Missing/deleted/incompatible months are unavailable,
never true zeros. T's statistical quarterly path has analogous tests but no enabled
source publication lifecycle. No quarterly draw, quarterly budget charge or longer
retention of first-month raw marks is introduced.

## 14. API/OpenAPI Contract

The separate `/api/institution/analytics/cohorts/` contract has definitions version
5. It preserves existing authentication, active Institution/admin permission,
throttles, GET/HEAD behavior and private/no-store caching.
`cohort_month` labels H, `quarter` labels conversation fallback/themes, and
`feedback_month` labels the existing separately authorized Feedback reporting.
There is no intensity alias for `utilization.messages` and no reuse of v4's
response-level fallback field.

Explicit states include not published, not consolidated, policy withheld,
insufficient protected evidence and reserved classification unavailable. Withheld
values have no numeric substitute. Themes are constrained to an empty array until
approval. No raw counts, hidden denominators, content, identities, seeds or raw
weights are serialized. OpenAPI uses named v5 state enums and validates separately
from the unchanged v4 schema. See `docs/architecture/api.md` for the field mapping.

## 15. Frontend Changes

A v5 renderer labels Conversation count intervals, protected question-intensity
proportions, quarterly Conversation fallback and separately dated Feedback.
Unavailable states stay textual; no withheld-to-zero conversion occurs. It uses
text DOM methods and fixed fields. The panel still requests v4 by default.
Unit tests and real Chrome smoke checks cover the new contract/rendering along
with existing desktop/mobile, focus and CSP behavior.

## 16. Mathematical Tests

Independent checks cover the one-cell closed form, explicit two-cell convolution,
negative-binomial finite sums with rigorous remainder bounds for three/six noises,
central-mass versus exact-tail identities, minimal radii, N=250, vector calibration,
negative noisy cells, unconditional F rectangle coverage, exact conditional
selection bounds/counterexample, scaled T sensitivity and the five-category union
bound. No Monte Carlo results are described as mathematical proof.

## 17. Concurrency and Regression Tests

Real PostgreSQL, independent connections and row locks test same-family races,
distinct families, competing ceilings, gate/active revocation while waiting,
pre-commit invisibility, real deferred-FK commit failure, snapshot insertion failure,
post-commit command error/retry, deleted snapshots, definition/profile transitions,
append-only UPDATE/DELETE/TRUNCATE, tenant separation and tenant-local rollback.
Populated migrations and existing F01/R1/R2/N1/N2/D8 tests remain in verification.
SQLite is not used.

## 18. Long-Horizon Utility and Budget Results

All entries below are **test-only candidates**, not selected production settings.
Rational q is rounded upward from the target exp(-epsilon/sensitivity), so actual
cost is slightly below the nominal epsilon. Test-only ceiling 5 is an illustrative
rational exp(B_max), not an approved ceiling.

| Candidate | H exact 95% radius | H interval at protected sum 250 | F monthly / quarterly cell radius | T monthly / quarterly threshold units |
|---|---:|---|---|---|
| P1 | 25 | [225,275] | 37 / 59 | 1657 / 2460 |
| P2 | 17 | [233,267] | 18 / 29 | 1105 / 1640 |
| P3 | 10 | [240,260] | 7 / 12 | 664 / 985 |

For 24, 60 and 120 months with all H/F/T families in each disjoint cohort, exact
per-cohort costs remain constant at each profile's H×F×T rational cost. Their
informational log renderings are approximately 0.5, 0.8 and 1.5 respectively;
**none is approved**. No historical budget was reset or old limit raised.

The utility JSON contains exact-calculation renderings, centered protected F
interval examples, and conditional coverage bounds with explicit omitted mass.
Centered interval examples are not estimates of release probability. The T joint
zero-input false-positive upper bounds remain <=1% monthly and quarterly; they
make no semantic classifier quality claim. See `backend/tests/cohort_utility.py`
for reproduction and `docs/bk-019-f04-utility-test-only.json` for results.

## 19. Files Changed

Production foundation:

- `backend/apps/institutions/cohort_privacy.py`, `cohort_contributions.py`,
  `cohort_accounting.py`, `cohort_reporting.py`, `cohort_api.py`.
- Institution models, URLs, existing v1 accounting interlock and the internal
  `analytics_cohorts` command; three additive migration files listed above.
- Conversation mark model/prospective capture and base settings (closed gates).
- Panel v5 renderer and its dispatch from the existing renderer.

Tests/evidence:

- `test_cohort_inputs.py`, `test_cohort_mechanism.py`, `test_cohort_accounting.py`,
  `test_cohort_publication.py`, `test_cohort_migrations.py`, `test_cohort_api.py`.
- Test-only candidate fixtures, utility script and explicit DB-owner helper;
  `conftest.py` teardown harness.
- Existing F01 adversarial ledger test, mark-field assertion and three historical
  migration test modules adapted to the additive schema.
- Node cohort tests and browser smoke additions.
- This report, utility JSON, read-only audit SQL and API architecture documentation.

The exact working-tree inventory remains available in `git status --short`;
all implementation files are intentionally uncommitted for independent review.

## 20. Verification

Environment: existing Windows Python 3.13.15 virtualenv; PostgreSQL 18.6 with
pgvector 0.8.7 in the existing dedicated `clarus-bk012-postgres` container,
port 55432. F04 uses `clarus_f04_verification` / `test_clarus_f04_verification`;
browser smoke uses its own disposable database and was shut down afterward.
No unrelated container or local secrets were changed. The temporary external F04
launcher obtains dedicated-container credentials in memory without printing them,
selects only the isolated database and disables OpenAI keys. Tests forbid real
OpenAI client construction; browser generation/processing is mocked.

Commands use the temporary external F04 launcher described above; all database
commands target only its isolated PostgreSQL databases.

| Check | Actual result |
|---|---|
| Focused `pytest backend/tests/test_cohort*.py --reuse-db -q --tb=short` | **84 passed, 36.35 s** |
| Mathematical mechanism tests, separate final run | **22 passed, 0.53 s** |
| Migration/capture/publication/API regression batch | **93 passed, 33.87 s** |
| Complete backend, `pytest -m '' --reuse-db -q --tb=short` | **2150 passed, 1 skipped, 386.64 s** |
| Complete Node suite | **216 passed, 0 failed** |
| Chrome/CDP smoke with real Django sessions and PostgreSQL | **57 passed, 0 failed** |
| `ruff check .` / `ruff format --check .` | Passed; 273 Python files formatted |
| `manage.py check` | No issues, 0 silenced |
| `manage.py makemigrations --check --dry-run` | No changes detected |
| `manage.py spectacular --validate --fail-on-warn` | Passed, no warnings/errors |
| `git diff --check` | Passed |
| `pip check` | No broken requirements |
| Exact utility artifact reproduction | Completed for P1, P2, P3 |

The optional Redis worker integration test was explicitly attempted and skipped:
`CLARUS_INTEGRATION_BROKER_URL is not configured`. It is unrelated to the
PostgreSQL privacy/concurrency tests, which ran without SQLite substitution.
Earlier failures in OpenAPI enum generation and historical-schema test fixtures
were corrected and reverified; no failed result is represented as a pass.
Production SQL audit and production migrations were not run.

## 21. Unresolved Product Decisions

Required before activation: approve the changed H/T02 and conversation-level F
estimands; choose W and thresholds; approve a rational profile and cohort ceiling;
review interval/withholding interpretation and conditional undercoverage; approve
quarterly availability/compatibility behavior; establish T cohort-window coverage
and its D8-compatible lifecycle; complete independent N2 classifier evaluation;
authorize and complete the production legacy/privilege audit. No production
profile or approval was inferred from candidate utility results.

## 22. Remaining Privacy Risks

One person may create many Conversations, with substantially weaker group privacy.
Widget sessions are not reliable person identity. Controlled traffic can manipulate
activity. Exact Feedback is outside this mechanism. D10 global sequential IDs
remain a separate side channel. Operational publication states need independent
assessment; statistical noise does not establish classifier quality. The numerical
adjacency guarantee is not an end-to-end privacy claim for Feedback, D10 or the
entire application. Privileged DBA actions remain outside append-only guarantees.
Production history/role permissions have not been audited.

## 23. Final Status

**F04 PARTIAL — PRODUCT DECISIONS REQUIRED.** H/F architecture and independently
testable H/F/T mechanisms/accounting are implemented for review. T's real
publication lifecycle is intentionally blocked pending the requirements above.
Production activity/thematic gates remain false, production profile/window remain
unset, and no production migration or disclosure occurred. BK-019 is not complete.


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
See [F06 report](bk-019-f06-implementation-report.md). No publication gate is enabled.
