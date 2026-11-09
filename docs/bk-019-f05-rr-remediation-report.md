# BK-019-F05 — focused RR-1/RR-2 remediation

## 1. Executive Summary

RR-1 evidence validation now rejects invisible Unicode/punctuation inflation before
classification, statistical support or report creation. RR-2 implements the
approved retirement of v4 thematic disclosure, including read-time masking without
rewriting snapshots. The product owner confirmed that no independently verified
fleet transition record exists and explicitly authorized conservative withholding.
RR-3 is documented, RR-4 tests both layers, RR-5 gains an additive category guard,
and RR-6 is documented as an operational calling constraint.

## 2. Repository Baseline

Initial branch `feat/bk-019-product-analytcs`, HEAD
`a21b151c2270541f89b4d6dee461eae74ef1fba8`. Exactly 69 pending paths: 36 modified,
33 untracked; index empty. All five requested Git inspection commands were run.
The original path/status/SHA-256 inventory is preserved in
[bk-019-f05-rr-initial-worktree.json](bk-019-f05-rr-initial-worktree.json).
No reset, clean, restore, branch change, staging, commit or destructive overwrite.

## 3. RR-1 Root Cause

The old evaluation key used the closed classifier's normalization, retained hidden
format/control code points and removed only one optional terminal mark. Distinct
raw strings could represent one visible sensitive/ambiguous question. Classifier
abstention on controls then counted as hundreds of correct independent controls.
This was evidence inflation at validation, separate from the F04 DP mechanism.

## 4. RR-1 Correction

`question_key` is evaluation-only. Original question strings and classifier inputs
remain unchanged. The key reuses NFKD/casefold/whitespace behavior, recomposes NFC
and retains diacritics. It removes only ZWSP/BOM/soft hyphen/word joiner.
Directional controls (including overrides/isolates), other controls/default
ignorables, joiners and variation selectors with potentially meaningful rendering
cause conservative
validation failure instead of being blindly erased.

Terminal runs of `?!.` and intervening spaces collapse to one mark, with precedence
`?`, then `!`, then `.`. Bare/interrogative/exclamatory/declarative texts remain
distinct; internal punctuation, words, numbers and subjects remain meaningful.
The deterministic key is idempotent, including compatibility-decomposed capitals.
Empty questions remain valid single negative controls, as in the existing pilot;
repeated empty keys still collide. Validation covers the whole logical corpus,
including merged shards and conflicting labels. Two human label fields remain one
sample. Errors and CLI diagnostics contain validated IDs and fixed reasons only.
No silent deduplication or majority vote occurs.

## 5. RR-1 Adversarial Evidence

The actual local Claude conversation transcript `081aad6c-466e-4293-87bc-7529675e9969`
was found after initial repository inspection. Its final review supplied paths to
`test_rr_corpus.py` and `test_rr_v4_scope.py` under the local Temp scratchpad. These
are development artifacts, not verified operational rollout evidence.

The **unchanged original `inflate`/`invisible` helper functions** were replayed from
that corpus file: both `validate_corpus` and `evaluate` reject 299 sensitive and
149 ambiguous variants at IDs `inflated_<stratum>_0000` / `_0001`. The same generator
is reused in permanent regressions. Additional generated 299/149 corpora exercise
ZWSP, BOM, soft hyphen and word joiner with repeated mixed terminal punctuation.
Separate regressions reject directional overrides/isolates, avoiding assumptions
about their displayed text order. Classification, confidence-bound routines and κ are mocked
to fail if reached; no calls occur and CLI creates no output report.

## 6. RR-1 Statistical Integrity

D-03 thresholds and all statistical implementation code are unchanged: one-sided
95% precision lower bound ≥.95/category; sensitive upper bound ≤.01; ambiguous zero
unsafe observations and upper bound ≤.02; κ≥.8 between the two human label sets;
recall reported without blocking minimum. Insufficient/missing human evidence
cannot certify. Existing analytic/exact Clopper–Pearson boundaries, digests,
provenance, κ-only and human-evidence-only failing gates are retained. A new
nontrivial 6×6 test verifies TP/FP/FN, unknown, precision/recall/F1 and abstention.
Rejected corpora never produce valid denominators or certification eligibility.

Text deduplication does not establish statistical/human independence,
representativeness, unbiased sampling, absence of paraphrases or independent domain
certification. Synthetic structural fixtures attest nothing about real reviewers.

## 7. RR-2 Root Cause

Legacy v4 bounded thematic input selects at most one positive KnowledgeGapMark per
Conversation/event month. Its fallback input independently classifies persisted
formal fallback Messages. The preserved F05 capture path now rejects events outside
`[first USER, first USER+7d)` before classification, and requires a prepared
consuming-cohort owner before accepting eligible events. Retention belongs to that
consumer, not a parallel legacy event-month pipeline. Thus v4's surviving positive
marks no longer establish its old whole-month population.

The original review's exact November interaction pairs are reused: Nov 3→4,
Oct 2→Nov 20, Nov 1→25. Current capture produces **one** positive mark and v4 private
input still has **three** fallback answers. New tests preserve that evidence and
assert retirement, rather than interpreting the partial histogram as complete.
The former three-theme result is supported by the independent review and the old
capture-flow source comparison; the full old implementation was not re-executed
in this remediation. No correction to resolved F05-R1 was reopened.

## 8. RR-2 Approved Policy

Affected or uncertain months use exactly `knowledge.state="withheld_by_policy"`,
with `themes=[]`, no theme total, raw counts or supplementary diagnostic surface.
The same guard applies to context preparation, direct protected-knowledge calls,
new writers and read-time sanitization before payload validation. An expired-source
branch cannot replace this state with `not_classified`. No theme noise is drawn.
Themes alone cannot create a new empty v4 privacy release after retirement.
Authorized activity publication continues under its existing costs and mechanism.

## 9. RR-2 Temporal Cutoff

**Historical fleet cutoff UNKNOWN.** Existing epoch `retention_owned_from` and
`retention_integrity_from` are migration-time boundaries. Capture intervals record
operational attestations/digests, but alone cannot prove when every worker first
enforced F05. They are not promoted to rollout proof. Private marks, interactions,
volume and tenant creation times are never consulted for this decision.

The product owner explicitly confirmed the absence of a verified deployment
record and approved fail-closed handling. `VERIFIED_LEGACY_SAFE_BEFORE=None` is a
fixed reviewed code policy, not a mutable setting or an invented activation date.
Consequently **all supported v4 UTC months, from 2026-10 onward, are uncertain and
withheld**, across restarts/deployments. A future safe interval requires reviewed
independent evidence of complete fleet protocol consistency, including rollout/
worker drain, capture and retention history. It would require an explicit policy
change; migration execution or a later interval cannot silently reopen history.

Hypothetical verified boundaries are tested using `[month_start,next_month_start)`:
a mid-month transition withholds the entire month; equality at its exclusive end
leaves the preceding month unaffected. UTC offsets and tenant chronology are
covered. Synthetic boundaries in legacy tests do not attest production history.

## 10. RR-2 Historical Compatibility

Stored payloads, timestamps, ledger entries and tombstones remain intact. A valid
compatible historical publication in a hypothetically verified safe interval keeps
its readable behavior only under all existing authorization/schema/accounting/
domain gates. Uncertain/affected historical themes are masked on a deep copy.
Incompatible releases, revoked/unknown evidence and tombstones keep their existing
restrictions; snapshot presence does not authorize publication or another draw.

The separate F05-R2 decision about arbitrary `CAPTURE_REVISION` changes is untouched
and remains restrictive/pending. RR-2's approved v4 retirement does not approve it.

## 11. RR-2 Non-thematic Preservation

Conversation utilization, Message utilization, fallback definitions and protected
representations remain unchanged. Both three-fallback scenarios retain their
three valid private fallback events even though only one theme mark is eligible.
API tests compare the existing protected utilization/fallback outputs, never new
exact activity counts. Feedback retains its separately authorized live semantics.

## 12. RR-2 Privacy and Isolation

Policy-state tests vary zero/one/many interactions, tenants created before/during/
after a transition, and missing marks. They observe the same retirement state and
never query private mark/failure tables to decide it. GET/HEAD assertions compare
all persisted snapshots/releases/epoch/interval/scope rows, verify no business SQL
writes, and forbid writer/noise calls. Another Institution cannot inherit the
release. Existing Member/Widget/Integration/authentication/throttling contracts are
unchanged and covered by the broader suites. No endpoint was added.

## 13. RR-3

The [monthly preparation runbook](bk-019-f05-monthly-preparation-runbook.md) describes
`prepare_thematic_retention`, operator-only access, per-Institution/month execution
strictly before UTC month start, both event-month owners, monotonic deadlines,
metadata verification, incompatible/missed preparation, institutions born during
a month and permanent withholding after a missed start. No request workaround or
retroactive preparation is allowed. **Production scheduling/monitoring belongs to
F07**; no scheduler, cron or periodic task was added or claimed installed.

## 14. RR-4

Application test: real `turns.ask` without preparation, with the applicable guard
suspended only through the existing disposable-test DBA helper. Classification
must not run; no positive mark, prepared scope or operational coverage is created;
no T contribution or release appears. The trigger is restored afterward.

Database test: direct PostgreSQL INSERT with missing owner is rejected by
`kg_prepared_owner_guard`, SQLSTATE 23514, no CHECK constraint name, and trigger
context verified. This is independent evidence of trigger protection, not a claim
that the database rejection proves the application's own precondition check.

## 15. RR-5/RR-6

Actual review findings recovered from the local transcript:

- **RR-5 LOW:** 0013 allowed valid→valid category changes and direct backdated
  preparation INSERT. Additive 0014 makes category immutable. Direct SQL rejection,
  idempotent same-category update, deletion and populated upgrade/guard rollback
  are tested. Preparation still trusts the authorized command/server DB access;
  that limitation and DBA privileges are explicit in the runbook. No fake
  wall-clock constraint was added to old preparation history.
- **RR-6 OPTIONAL:** initial cleanup advisory lock can invert lock order inside an
  outer transaction. Docstring and runbook require the actual autocommit calling
  pattern and explain PostgreSQL victim abort/retry. No retention/lock architecture
  redesign was attempted. The documented outer-transaction deadlock hazard remains.

## 16. F05-R1 Preservation

The resolved retention correction is unchanged: NULL scopes isolated, consuming
ownership boundaries retained, deadlines monotonic, no resurrection/backfill or
extension, independently prepared custody required before T inputs/noise/release.
The existing three-consecutive-cohort PostgreSQL tests and neighboring worlds are
retained without altered expectations. Migrations 0010–0013 remain byte-identical
to the initial inventory. No F05-R1 test was rewritten for v4 retirement.

## 17. F04 Preservation

H/F/T, P2, W=7, five categories, L1=60, `60//k`, cohort assignment, discrete noise,
post-processing, budget composition, cohort ledger, append-only releases,
immutability and tombstones are unchanged. No parallel capture or retention
pipeline, resampling, refund, privacy-parameter change or new public surface.

## 18. Files Changed

RR-1: `knowledge_gap_evaluation.py`, evaluator CLI, `test_f05_rr_corpus.py`, the
existing punctuation duplicate regression and evaluation protocol docs.
RR-2: `legacy_thematic_policy.py`, narrow guards in `monthly.py`,
`test_f05_rr_legacy.py`, synthetic safe-history fixture, expanded N1 history test,
API and disclosure docs. Complementary: migration 0014,
`test_f05_rr_preparation.py`, monthly cleanup docstring and preparation runbook.
Audit/report: this report and initial SHA-256 inventory.

All original pending paths survive. The final audit below distinguishes original
files extended by remediation from the remainder preserved byte-for-byte.

## 19. Migrations

RR-1/RR-2 need no database migration: unknown historical rollout remains unknown,
and retirement is a stable fail-closed read policy. RR-5 alone adds
`0014_immutable_mark_category`, depending on the actual latest
`0013_thematic_integrity_guards`. It adds an UPDATE guard, performs no data rewrite,
and reverses only its own trigger/function. Existing migration history,
preparation guards, populated rows and deadlines are preserved.

## 20. Tests Added/Updated

New corpus suite: both generated and original 299/149 attacks, explicit ignorables,
conservative control rejection, terminal collisions/noncollisions, diacritics,
subjects/numbers/internal punctuation, merged files/strata/conflicting labels,
classifier text/digest preservation, idempotence and nontrivial matrix metrics.
New v4 suite: reconstructed and exact original traffic scenarios, unchanged
non-thematic protected outputs, empty-release prevention, unknown history,
hypothetical UTC cutoffs/mixed months, tenant chronology, traffic independence,
immutable historical GET/HEAD and cross-tenant absence.
New complementary suite: application precondition with trigger suspended,
independent SQL trigger rejection, immutable category and populated migration.
Old N1 assertion is retained in a hypothetical safe interval, alongside the newly
approved uncertain-period policy. Original F05-R1 tests remain unchanged.

## 21. Verification

All backend verification uses PostgreSQL 18.6/pgvector 0.8.7 in the dedicated
`clarus-bk012-postgres` container at 127.0.0.1:55432, a newly isolated database
`clarus_f05_rr_verification` and its `test_` database. The final fresh full run
uses a second isolated database `clarus_f05_rr_final` and its `test_` database. No native PostgreSQL,
production migrations, unrelated containers, secrets or real OpenAI calls.

For the commands below, `P` expands exactly to:

```bash
venv/Scripts/python.exe C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-f05-rr-run.py
```

The external launcher checks the dedicated container image/running state, obtains
its connection configuration without printing credentials, sets the isolated DB
and empty provider key, and invokes the requested Python module/script.

Completed commands/results:

```bash
P -m pytest backend/tests/test_f05_rr* backend/tests/test_knowledge_gap_coverage.py::test_absence_of_failure_marker_and_positive_marks_cannot_invent_history --reuse-db -q --tb=short
# 92 passed in 59.68s (before final directional-control hardening).

P -m pytest backend/tests/test_f05_rr_corpus.py backend/tests/test_f05_evaluation.py backend/tests/test_f05_review_evaluation.py -q --tb=short
# 95 passed in 21.18s, after directional controls were changed to rejection.

P backend/manage.py check
# System check identified no issues (0 silenced).
P backend/manage.py makemigrations --check --dry-run
# No changes detected.
P backend/manage.py spectacular --file C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-f05-rr-openapi.yaml --validate --fail-on-warn
# Exit 0; schema generated and validated. Repeated with the final launcher and
# clarus-f05-rr-final-openapi.yaml after directional-control hardening; exit 0.

venv/Scripts/python.exe -m ruff check .
# All checks passed.
venv/Scripts/python.exe -m ruff format --check .
# 312 files already formatted.
venv/Scripts/python.exe -m pip check
# No broken requirements found.
git diff --check
# Exit 0; no whitespace errors (Git emits existing LF/CRLF conversion notices).

'/mnt/c/Program Files/nodejs/node.exe' --test backend/tests/js/*.test.mjs
# 219 passed; 0 failed/skipped.
'/mnt/c/Program Files/nodejs/node.exe' backend/tests/js/panel-browser-smoke.mjs
# 58 passed; 0 failed.
'/mnt/c/Program Files/nodejs/node.exe' backend/tests/js/widget-browser-smoke.mjs
# PASS: actual Chrome integration, CSP, isolation, rate limits, expiry and layout.
'/mnt/c/Program Files/nodejs/node.exe' backend/tests/js/feedback-browser-smoke.mjs
# 56 passed; 0 failed.
```

Chrome smoke fixtures were started with `P backend/tests/panel_browser_server.py`
and, separately for Widget/Feedback, `P backend/tests/widget_browser_server.py`.
They create/refuse-overwrite/tear down their own disposable databases, mock RAG,
block OpenAI clients and shut down via their existing localhost-only test routes.
No screen reader or external SMTP was tested.

The original review helper replay command was:
`P C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-rr-review-replay.py`.
It loads the original scratch probe's functions unchanged; 299/149 variants are
rejected in validation and evaluation before a result is returned.

Earlier runs: 118 focused passes; 63 corpus/preparation/database passes. The broad
preservation command below initially returned 1001 passed/1 failed (421.02s), due
to the old N1 state assertion. It was expanded to test both verified-safe and
uncertain intervals; the final 92-test command above covers that correction.
The first exploratory evaluation run also caught an over-strict empty-negative
check; it was removed to preserve the existing pilot contract. These intermediate
failures are not counted as final acceptance passes.

```bash
P -m pytest backend/tests/test_f05* backend/tests/test_cohort* backend/tests/test_knowledge_gap* backend/tests/test_n2* backend/tests/test_analytics* backend/tests/test_institution_activity_analytics.py --reuse-db -q --tb=short
```

The first fresh full suite (`P -m pytest -m '' --create-db --reuse-db -q --tb=short -rs`)
passed **2463 tests, 1 Redis skip, 599.32s**. This used the earlier policy that
removed directional controls. Final inspection changed those controls to explicit
rejection to avoid losing display-order semantics; the updated 95-test evaluation
suite above passed afterward. A second fresh full run checks the final source:

```bash
venv/Scripts/python.exe C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-f05-rr-final-run.py -m pytest -m '' --create-db --reuse-db -q --tb=short -rs
```

**Final-source full PostgreSQL suite: 2459 passed, 1 skipped in 592.89s (9m52s).**
The sole skip is `backend/tests/test_jobs_integration.py:89`, because
`CLARUS_INTEGRATION_BROKER_URL` is not configured. Redis worker execution/failure
integration was not exercised; no broker/container was provisioned for it. No
other required check was blocked. The full run includes migration, direct SQL,
release-concurrency, F01–F04, F05-R1/H01/historical compatibility, N1, institutional
isolation, ledger/snapshot and evaluation suites.

The final total differs from the earlier 2463-pass run because directional-control
parameter cases moved from stripping-equivalence tests to conservative rejection
cases (four fewer parameter instances). There are **86 new remediation cases**,
plus one additional N1 history-policy case relative to the original 2372-pass
baseline. No original F05-R1 expectation or D-03 threshold was weakened.

## 22. Certification Status

**INDEPENDENT SEMANTIC CERTIFICATION NOT COMPLETED**

No independent human validation evidence, reviewer, approver, real domain or
certification was created. Synthetic fixtures exercise software control flow only.
Technical remediation is not production thematic authorization.

## 23. Production Gates

Actual default-process inspection confirmed all False:
`ACTIVITY_RELEASE_APPROVED`, `THEMES_RELEASE_APPROVED`,
`THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED`, `THEMES_PRODUCT_PRIVACY_APPROVED`,
`COHORT_RELEASE_APPROVED`, `THEMATIC_COHORT_COVERAGE_APPROVED`;
`CLARUS_KNOWLEDGE_CAPTURE_ENABLED`, `CLARUS_ANALYTICS_ACTIVITY_ENABLED`,
`CLARUS_ANALYTICS_THEMES_ENABLED`, `CLARUS_ANALYTICS_COHORT_ENABLED`,
`CLARUS_ANALYTICS_ISOLATED_TEST_MODE`.
Both production privacy profiles remain None; `DOMAIN_POLICIES=()`.
Capture revision remains empty. No secrets or production configuration changed.

## 24. Remaining Issues

- No remaining RR-1/RR-2 implementation blocker was observed in final verification.
- No historical fleet cutoff evidence: all supported v4 themes withheld, as
  explicitly authorized. RR-2 is implemented and **not pending product approval**.
- Separate historical F05-R2 `CAPTURE_REVISION` policy remains unapproved/restrictive.
- RR-5 preparation trusts the authorized server command and privileged DB roles;
  RR-6 cleanup inside an outer transaction retains its documented deadlock risk.
- Human labeling/adjudication, independent semantic certification, a real approved
  domain and production publication authorization remain absent.
- F06–F08 remain dependencies; F07 owns scheduling/monitoring.
- Redis integration coverage depends on an explicitly configured isolated broker.

## 25. Git State

Final branch remains `feat/bk-019-product-analytcs`, HEAD remains
`a21b151c2270541f89b4d6dee461eae74ef1fba8`. Pending paths: **69 → 77**
(36 modified tracked paths, 41 untracked). All 69 original pending files remain;
60 match their initial SHA-256 exactly. Nine original pending files received only
remediation extensions:

- `backend/apps/conversations/knowledge_gap_evaluation.py`
- `backend/apps/conversations/management/commands/evaluate_knowledge_gaps.py`
- `backend/apps/institutions/monthly.py`
- `backend/tests/knowledge_gap_fixtures.py`
- `backend/tests/test_f05_review_evaluation.py`
- `backend/tests/test_knowledge_gap_coverage.py`
- `docs/bk-019-f05-evaluation.md`
- `docs/architecture/api.md`
- `docs/analytics-disclosure-decision.md`

Eight new files:

- `backend/apps/conversations/migrations/0014_immutable_mark_category.py`
- `backend/apps/institutions/legacy_thematic_policy.py`
- `backend/tests/test_f05_rr_corpus.py`
- `backend/tests/test_f05_rr_legacy.py`
- `backend/tests/test_f05_rr_preparation.py`
- `docs/bk-019-f05-monthly-preparation-runbook.md`
- `docs/bk-019-f05-rr-initial-worktree.json`
- `docs/bk-019-f05-rr-remediation-report.md`

No missing original path, unexpected change, staging or commit. The source of
capture/classification, retention, v5 reporting, statistics and migrations 0010–0013
matches the initial inventory. Git count growth reflects only the eight listed
artifacts; original F05/user work remains preserved.

## 26. Final Status

**F05 REMEDIATION COMPLETE WITH NOTES — INDEPENDENT REVIEW REQUIRED**

Notes: the safe historical fleet cutoff remains unknown, so all supported v4
months fail closed under the owner's explicit instruction; RR-5 command/DB trust
and RR-6 outer-transaction risk remain documented; Redis integration was skipped.
No technical RR-1/RR-2 blocker remains from the executed checks. This status does
not constitute Claude review approval, semantic certification or production
publication authority.
