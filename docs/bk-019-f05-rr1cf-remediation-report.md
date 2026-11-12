# BK-019-F05 — focused RR-1c / RR-1d / RR-1e / RR-1f remediation

## 1. Executive Summary

Added classifier-effective and immediate presentation duplicate checks, ordered
short-question insertion/deletion review, and exact current-policy evidence
compatibility. All are enforced before certification statistics. Production
normalization and grammar semantics remain unchanged; capture/publication refuse
incompatible certification evidence while operational history remains recordable.

This report distinguishes technical checks from independent human certification.
No real domain, reviewer, approval, certification or production release was created.
Final acceptance results and status appear in sections 21–24.

## 2. Repository Baseline

Initial branch `feat/bk-019-product-analytcs`, HEAD
`a21b151c2270541f89b4d6dee461eae74ef1fba8`. **91 pending files**, including 36 modified
tracked paths and 55 untracked files; no staged files. Git's short status groups the
two Unicode data files into one directory line, so individual-file counts use
`git ls-files --others --exclude-standard` plus the tracked diff paths.

Executed the required status, diff stat/name-status, untracked inventory and HEAD
checks before source edits. [Initial inventory](bk-019-f05-rr1cf-initial-worktree.json)
records SHA-256 for every original pending file. Raw baseline copies were also
saved outside the repository for focused comparison. No applicable AGENTS.md was
found. HEAD alone was never used as the F05 implementation baseline.

## 3. RR-1c Root Cause

Production `normalize` performs NFKD, casefold, removes six Portuguese accent marks
and collapses whitespace. `classify_in_policy` then removes **one** terminal `?` or
`.` and trims the remainder. `!` is retained. Earlier raw length/control guards
can return `unknown` before any effective text exists.

The v3 evaluation equality key intentionally retained diacritics and terminal
question/declaration distinctions. Thus it distinguished observations the actual
classifier could not distinguish. Accent replicas of seven questions reached 750
accepted rows and passing D-03 metrics, including structural eligibility.

## 4. RR-1c Correction

Extracted the existing normalization/terminal block, unchanged, into pure
`knowledge_gaps.classifier_text`. Production invokes it after its original guards;
evaluation invokes **the same function**, never an approximate replica. The
original `normalize` source is identical to the recorded baseline.

An additional corpus-wide effective-input index rejects the second collision and
names both IDs. The diagnostic explicitly describes representational resolution,
not semantic identity. `avó` and `avô` remain different Portuguese words, but the
current classifier's representation collapses them and they cannot establish two
independent observations of different classifier behavior.

Original strings still reach classification. The classifier manifest now includes
the extracted helper. A recorded exact pre-extraction source fixture verifies
**2,256 classification comparisons** across closed prefixes/subjects, terminal/case/
NFD variants, invalid controls, long inputs and absent policy. No accepted
production input or category outcome was broadened.

## 5. RR-1c Adversarial Evidence

Located original review scripts in scratchpad
`733e236f-0825-4936-9919-571896ff7b88`. Executed `probe_accent.py` unchanged before
correction, using its original `probe_common` helpers. Its misleading docstring
says eight questions; the actual data has **seven effective inputs / 750 samples**.
It passed all metric gates and returned `final_certification_eligibility=true`.

After correction, the unchanged original program aborts on IDs `probe_00000` and
`probe_00001`, before classifier or statistical calls. A permanent additional
750-row test combines accents, case, SPACE runs, NFC/NFD and terminal variants;
it also has exactly seven effective inputs and rejects before predictions.

[Pre-fix evidence](bk-019-f05-rr1cf-prefix.json) and
[original post-fix replay](bk-019-f05-rr1cf-postfix.json) contain safe summaries,
not accepted certification artifacts. All provenance URNs are explicitly fake
review probes, not independent human evidence.

## 6. RR-1d Root Cause and Correction

The former diversity stage waited for 20 equal token presentations. Nineteen
wrappers per base could therefore multiply accepted support. Added a separate
`presentation_key` after Unicode/canonical/visual/effective checks. It removes
unambiguous peripheral whole-question wrappers and review-demonstrated superficial
punctuation. A second equal presentation key rejects immediately; no warning-only
path, silent merge, majority vote or fixed variant tolerance exists.

Meaningful internal punctuation, numeric signs, currency, percentages and ordered
substantive content remain. Ambiguous nested quotation/parenthesis structures and
numeric parentheses require diversity review instead of asserting equivalence.
Ordinary internal quotation/parenthesis uses remain admissible individually.

The [exact v4 policy](bk-019-f05-rr1cf-policy.md) documents these distinctions.
All earlier canonical/visual protections remain active, independently of this key.

## 7. RR-1d Adversarial Evidence

Executed the unchanged `letters`, wrapper and base-generator AST statements from
original `probe_follow.py`, excluding its unrelated 20k/100k scale probes and CLI
scratch writes. **16 bases × 19 wrappers = 304** were accepted before correction;
sensitive support 304 reached PASS. Overall eligibility was false only because
those strata-only inputs lacked other required statistical support.

The original-order corpus now aborts immediately at classifier-effective equality.
A reordered version of the same 304 rows isolates the presentation-specific
boundary, and pairwise wrapper tests prove immediate rejection where effective
classifier inputs differ. Quotes, nested/redundant wrappers, parentheses, peripheral
punctuation and changed IDs/labels/strata/provenance are covered.

## 8. RR-1e Root Cause and Correction

The previous one-token template signature ran only for 6–64-token questions and
missed insertion/deletion relationships. New ordered token indexes apply uniformly
to 2–64 tokens. Exact sequences plus single-token-deletion signatures find insertion,
deletion and substitution candidates in either arrival order, without all-pairs
fuzzy matching.

A candidate produces `DiversityReviewRequired`, retaining the existing
`INDEPENDENT_DIVERSITY_REVIEW_REQUIRED` diagnostic model. It is **not** an assertion
of semantic equality. Fewer than two lexical tokens or excessive signature length
also requires review; no short/long input is silently presumed independent.

Sensitive, ambiguous and out-of-domain strata receive identical mandatory checks.
The previous coarse token/numeric alarms remain additional review signals. Genuine
independent sampling/diversity provenance remains mandatory and cannot override
objective Unicode, duplicate or active review failures.

## 9. RR-1e Adversarial Evidence

Executed the original `probe_more.py` short-accent call with unchanged
`probe_common.variants`: **299 variants** of a four-token question previously
reached support 299 and a passing sensitive bound. They now fail classifier-effective
uniqueness before statistics.

Reconstructed **299 padding variants** using the original `letters` generator,
preserving the demonstrated short stem. The literal short-prefix comprehension in
`probe_more.py` produces only 90 tokens despite its “299” label; the reconstruction
actually contains 299 distinct records. It previously passed validation and the
sensitive gate; now it aborts as uncertain single-token diversity.

Permanent tests cover every length 2–5, all three negative strata, insertion/deletion
in either order, single-token decisions, and independent varied controls. Neither
invalid nor review-required samples enter accepted denominators.

## 10. RR-1f Evidence Compatibility

Before correction, controlled otherwise-passing fake approval metadata was accepted
with missing, obsolete or incorrect evaluation-policy metadata. Now `evidence_valid`
requires exact canonical-JSON compatibility with current policy identifiers and
aggregate rules digest, existing evidence/classifier/domain digests, schema/report
versions, independent origin, separate reviewers and human/diversity attestations.

Current identifiers are `pt-evaluation-v4`, `nfkd-portuguese-v1`,
`production-classifier-text-v1`, `peripheral-wrappers-v1` and
`ordered-single-deletion-v2`; schema/report versions remain 1. UCD/data remain
15.1.0, UTS #39 revision 28. Unicode mapping SHA-256 remains
`3a4211e6c6fe19efa82e0fc1ab392ec1d8298d1dd14347d9b32eb2b0f53146e5`.
Current aggregate rules SHA-256:
`367f0c8f712777b6bc307abeab131bc75ce719226be459350fbbfac413128bd3`.

The aggregate covers material repertoire/configuration/limits/schema contracts and
actual normalization, comparison, token/diversity, loader, validator, evaluator,
corpus-digest and metadata implementations. Existing code identity utilities were
reused, adding deterministic sorted frozenset encoding. Hash-seed subprocess tests
prove stable digests. Changing effective rules or code without changing its version
still invalidates the older evidence. This is conservative implementation identity,
not a claim of cryptographic proof of human review or complete program attestation.

Historical reports/corpora are preserved byte-for-byte, never automatically upgraded,
relabeled, approved or deleted. Each mismatch test starts with a passing current
structural fixture, changes one field and reseals the ordinary report digest, so
an unrelated hash failure cannot substitute for the policy compatibility check.

`matches_runtime` additionally checks declared certification claims through
`capture_evidence_compatible`, shared by capture, current interval and coverage; monthly/cohort publication and read eligibility
continue through `publishable_policies` → `evidence_valid`. Capture configuration
identity includes text-policy metadata, the authorization helper and the actual
shared `matches_runtime` predicate. A freshly recorded interval whose raw configuration fields match still cannot
authorize capture or claim current operational coverage with stale evidence.
Operational transition recording after revocation/invalidity remains possible;
recording alone grants neither positive capture nor publication. Unapproved
diagnostic domains retain their previous capture contract.

## 11. Unified Validation Pipeline

```text
loader / direct evaluate / CLI
  → schema + declared provenance
  → RR-1b raw repertoire + NFC
  → canonical + visual equality
  → actual classifier-effective equality
  → immediate peripheral presentation equality
  → token/diversity review + independent diversity provenance
  → classification + matrix + D-03 statistics
  → eligibility + current-policy evidence compatibility
  → external independent human authorization (not performed)
```

No supported evaluator/report entry point bypasses preflight. Tests put sentinels
on classification, Clopper–Pearson, exact lower/upper gates and κ; all remain unused
for rejected/review-required corpora. Matrix construction follows guarded predictions.
CLI writes only accepted complete offline reports, atomically. No invalid or
review-pending corpus returns passing eligibility or an accepted certification file.

## 12. Statistical Independence Limitations

Automatic checks establish specified text integrity, not independent sampling,
representativeness, reviewer independence, absence of paraphrases, correlated
multi-edit templates or contamination. Actual human labeling, adjudication,
provenance/diversity review and approval remain unresolved requirements.

The signature rule deliberately causes conservative review flags. The purposive
contrast set is not a population false-positive estimate. Current-host
measurement of the eleven substantive contrast pairs: **nine review-required,
two accepted together, zero asserted exact equivalents**. Thirty varied synthetic
development controls reach statistics without such alarms, but are not independent
certification evidence. No embedding, LLM, learned model or new dependency was added.

## 13. D-03 Preservation

No statistical threshold or implementation changed. Per-category one-sided 95%
precision lower bound ≥0.95; sensitive upper bound ≤0.01; ambiguous zero observed
unsafe plus upper bound ≤0.02; κ≥0.8; recall reported without a new blocking minimum;
insufficient evidence never certifies.

Current tests retain exact Clopper–Pearson/binomial boundary behavior (59/299/149),
6×6 matrix including unknown, precision/recall/F1, abstention, denominators, sample
support, κ and provenance/digest behavior. No suspicious row is silently removed
and the remainder certified. Explicit test-only arithmetic isolation remains
non-production and synthetic; the real preflight rejects its repetitive fixture.

## 14. Adversarial and Property Tests

- Original 750/304/299 probes and reconstructed 299-padding attack actually replayed.
- Expanded 750 case/accent/SPACE/NFC/NFD/terminal combinations.
- Immediate pairwise presentation checks, including redundant wrappers.
- Corpus-wide identity across IDs, labels, strata, reviewer metadata and file unions.
- Short lengths 2–5 in sensitive/ambiguous/out-of-domain strata; explicit single-token
  handling; insertion/deletion in both orders and uncertain substantive substitutions.
- Negation, numbers/units, different intents/subjects and internal punctuation never
  silently merged as proven equivalence; classifier-accent collisions explained.
- Original classifier input/corpus immutability and exact pre-extraction outcomes.
- RR-1b homoglyph/U+2800/invisible/control/canonical-accent/data-version regressions,
  including its seeded Unicode properties and terminal performance checks.
- Current versus missing/old/wrong policy/data/component/rules identifiers, synthetic
  evidence, missing human attestations, existing classifier/domain mismatch and
  unchanged historical report bytes.
- Implementation/global-rule changes invalidate evidence without a version bump;
  hash-seed determinism; current-policy gates remain off.
- Loader/direct/CLI sentinels prove rejection before statistical functions/artifacts.
- PostgreSQL capture and publication refuse stale evidence even after a fresh interval
  records it; classifier is never invoked. Historical transition assertions unchanged.

Final shared-predicate focused result: **351 passed in 80.93s**, including all five original historical
compatibility parameter cases. Final broader/full results are in section 21.

## 15. Mutation Results

[Required seven mutations](bk-019-f05-rr1cf-mutations.json): baseline **120 passed,
1 DB case deselected**. Each mutation executed independently in a disposable copy:

| Mutation | Safeguard removed | Targeted property | Result |
|---|---|---|---|
| M-C1 | classifier-effective check | independent effective guard | KILLED, 1 failure |
| M-D1 | restored 19-presentation tolerance | second-record rejection | KILLED, 1 failure |
| M-E1 | restored fewer-than-six-token exemption | lengths 2–5, three strata | KILLED, 12 failures |
| M-E2 | disabled insertion/deletion candidate checks | both arrival orders | KILLED, 2 failures |
| M-F1 | ignored policy-version compatibility | otherwise valid old-version field | KILLED, 1 failure |
| M-F2 | ignored Unicode mapping digest | otherwise valid wrong-digest field | KILLED, 1 failure |
| M-P1 | bypassed direct API preflight | four inflated attack corpora | KILLED, 4 failures |

The JSON records exact locations, substitutions, targeted tests and exit/summary
results. C1/D1 unit tests explicitly isolate the named application control from
other redundant layers. No database constraint is claimed as the reason for a kill.
Offline subprocesses use unusable DB port 1; the actual DB authorization case is
executed separately in PostgreSQL. No mutation survived or was left in the worktree.

The existing [RR-1b nine mutations](bk-019-f05-rr1cf-rr1b-mutations.json) were also
executed again: **9 killed, 0 survived**, baseline 77 passed. Their previous historical
results file was preserved. Initial mutation infrastructure encountered a formatter-
changed replacement anchor; it was corrected before successful final execution.
This is targeted coverage, not an exhaustive mutation score.

## 16. Legitimate-Input Preservation

Negation, numerical values, units, substantive service/intent words, numeric signs,
percentages, internal punctuation and appropriate Portuguese NFC/NFD remain distinct
where production preserves them. Uncertain near contrasts require review instead
of exact merging. Production's avó/avô resolution limitation is reported explicitly.

Ambiguous outer quotation/numeric-parenthesis structures fail to review, while
ordinary internal quotes/parentheses and signed units remain admissible individually.
All original classifier inputs remain unchanged. The development pilot excludes two
former presentation/near-miss controls and now contains 30 synthetic records; the
production negative-control tests remain intact. Historical pilot artifacts remain
historical and incompatible until genuine reevaluation.

## 17. Previous F05 Findings

F05-R1 consuming ownership, historical NULL isolation, boundaries, deadlines,
three-cohort behavior, N1 availability and no incomplete T/no unjustified budgeting
are preserved. Approved RR-2 legacy v4 retirement, trusted cutoff/mixed-month logic,
`withheld_by_policy`, non-thematic metrics and historical policy remain unchanged.
RR-3–RR-5 accepted runbook/application/DB protections are preserved. RR-6 remains
its accepted outer-transaction cleanup/deadlock operational risk, not a claimed fix.

Existing accepted retention/history tests were not rewritten to accommodate the
new validator. When an initial capture-authorization placement blocked historical
transition recording, implementation was corrected; the original five historical
parameter cases now pass unchanged.

## 18. Core Privacy Preservation

No H/F/T aggregation, sampler, P2, L1=60, `60//k`, W=7, cohort partition, accounting,
append-only ledger, release uniqueness, snapshot/tombstone, institution authorization,
GET/HEAD read-only, retirement, retention or production gate setting was modified.
Operational preparation and transition recording keep their existing protocol.
No new public reporting field, enum, publication mechanism or certification service.

## 19. Files Changed

Twelve original pending paths received focused changes:

- `backend/apps/conversations/knowledge_gaps.py`: exact pure-helper extraction only.
- `backend/apps/conversations/knowledge_gap_evaluation_text.py`: extra keys, review
  signatures, exact policy metadata and rules digest.
- `backend/apps/conversations/knowledge_gap_evaluation.py`: mandatory additional indexes.
- `backend/apps/conversations/knowledge_gap_domains.py`: evidence/capture compatibility.
- `backend/apps/conversations/knowledge_gap_configuration.py`: helper identities,
  deterministic frozenset encoding and policy-bound capture identity.
- `backend/apps/conversations/knowledge_gap_coverage.py`: small capture-authorization guard.
- `backend/tests/f05_fixtures.py`: current fake structural metadata, never real approvals.
- `backend/tests/f05_pilot.py`: remove two now-invalid evidence controls.
- `backend/tests/test_f05_review_evaluation.py`: current pilot count.
- `backend/tests/test_f05_rr_corpus.py`: new representational/review expectations and
  varied matrix fixture, preserving arithmetic assertions.
- `backend/tests/test_f05_rr1b_integrity.py`: preserve Unicode tests while distinguishing
  effective collisions/review from semantic identity and current version/count.
- `docs/bk-019-f05-evaluation.md`: current-policy pointer.

New test resources: attack generators, integrity/evidence tests, mutation harness,
and exact pre-extraction classifier source fixture. New `rr1cf` documents record
policy, before/after probes, mutations, initial/final inventory and this report.
All other original pending paths remain byte-identical; full audit in section 22.

## 20. Migrations

No model/schema/migration change. Migrations 0010–0014 retain their initial SHA-256.
Only isolated test schemas/databases were created/recreated. PostgreSQL 18.6 with
pgvector 0.8.7 uses the already-running dedicated `clarus-bk012-postgres` container.
No production database, secret or unrelated container was changed.

## 21. Verification

Commands use the established Windows venv. Exact abbreviations:

```text
P = venv/Scripts/python.exe C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-rr1cf-db.py
Q = venv/Scripts/python.exe C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-rr1cf-focus-db.py
F = venv/Scripts/python.exe C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-rr1cf-final-db.py
O = venv/Scripts/python.exe C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-rr1b-offline.py
N = '/mnt/c/Program Files/nodejs/node.exe'
```

P/Q/F inspect only the dedicated test container, load its connection configuration
without printing credentials, set respectively `clarus_f05_rr1cf`,
`clarus_f05_rr1cf_focus`, `clarus_f05_rr1cf_final`, clear the provider key and invoke
the requested module/script. Their `test_` databases are separate. O is the existing
offline test-settings launcher; mutation children explicitly set DB port 1.

Executed focused/authorization commands:

```bash
Q -m pytest backend/tests/test_f05_rr1cf* backend/tests/test_f05_classifier_configuration.py backend/tests/test_f05_evaluation.py backend/tests/test_f05_review_evaluation.py backend/tests/test_f05_rr_corpus.py backend/tests/test_f05_rr1b_integrity.py backend/tests/test_f05_review_remediation.py::test_r2_restrictive_historical_compatibility_pending_product_policy --reuse-db -q --tb=short
# 351 passed in 80.93s after the shared capture/coverage predicate correction.
Q -m pytest backend/tests/test_f05_classifier_configuration.py backend/tests/test_f05_rr1cf_evidence.py::test_incompatible_evidence_blocks_capture_and_publication backend/tests/test_f05_review_remediation.py::test_r2_restrictive_historical_compatibility_pending_product_policy --reuse-db -q --tb=short
# 60 passed in 64.39s, including final authorization implementation binding.
O -m tests.f05_rr1cf_mutations docs/bk-019-f05-rr1cf-mutations.json
# Baseline 120 passed/1 DB case deselected; 7 killed/0 survived.
O -m tests.f05_rr1b_mutations docs/bk-019-f05-rr1cf-rr1b-mutations.json
# Baseline 77 passed; 9 killed/0 survived.
```

Executed wider/full commands on fresh isolated test databases:

```bash
P -m pytest backend/tests/test_f05* backend/tests/test_knowledge_gap_retention* backend/tests/test_knowledge_gap_coverage* backend/tests/test_cohort_accounting.py backend/tests/test_cohort_inputs.py backend/tests/test_cohort_closure.py backend/tests/test_n2_publication_security.py --create-db --reuse-db -q --tb=short
# 643 passed in 709.89s (0:11:49), final source.
F -m pytest -m '' --create-db --reuse-db -q --tb=short -rs
# 2656 passed, 1 skipped in 1069.11s (0:17:49), final source; exit 0.
```

An earlier same-round full run reached **2656 passed/1 Redis skip in 695.47s**
before the final capture/coverage consistency assertion was added. It is not used
as a substitute for final-source verification above. A targeted red test then
proved a freshly matching invalid interval could still pass `matches_runtime`.
The refusal was centralized there; the current interval and monthly coverage now
share capture authorization. Current-scope focused checks and the final full run
exercise the corrected source.

Other executed commands:

```bash
venv/Scripts/python.exe -m ruff check .
# All checks passed.
venv/Scripts/python.exe -m ruff format --check .
# 323 files already formatted.
git -c core.safecrlf=false diff --check
# Exit 0; existing CRLF conversion notices suppressed.
venv/Scripts/python.exe -m pip check
# No broken requirements found.
P backend/manage.py check
# System check identified no issues (0 silenced).
P backend/manage.py makemigrations --check --dry-run
# No changes detected.
P backend/manage.py spectacular --file C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-rr1cf-openapi.yaml --validate --fail-on-warn
# Generated and validated, exit 0, no warnings/errors.
N --test backend/tests/js/*.test.mjs
# 219 passed, zero failed/skipped.
N C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-rr1cf-panel-smoke.mjs
# 58 passed, zero failed: actual Chrome/Django/PostgreSQL.
N C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-rr1cf-widget-smoke.mjs
# PASS on final source with temporary module-readiness wait; all original assertions retained.
N C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-rr1cf-feedback-smoke.mjs
# 56 passed, zero failed: actual Chrome/Django/PostgreSQL.
```

Browser fixtures use temporary port copies (and one Widget module-readiness wait) (Panel 19098, Widget 19000/19081/
19082) and unique disposable DB names; repository JS/server files are unchanged.
Started with `P C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-rr1cf-panel-server.py`
and `.../clarus-rr1cf-widget-server.py`. Real Chrome/CDP, Django/PostgreSQL, mocked
RAG/processing and forbidden OpenAI clients; own fixtures are shut down/cleaned.
Earlier browser passes (Panel 58, Widget PASS, Feedback 56) were repeated against
fresh processes after the final source correction. No external SMTP or screen
reader was tested.

Intermediate failures/corrections, not counted as acceptance passes:

- Pre-fix focused regressions: four attacks failed rejection as intended, **4 failed
  in 18.90s**. Original executions separately proved statistics/eligibility inflation.
- Aggregate bytecode serialization initially encountered frozenset constants; fixed
  by deterministic encoding in the existing utility. Formatter/anchor issues in
  mutation infrastructure were corrected before successful final execution.
- The initial authorization refusal inside hashing prevented original historical
  transition cases from recording incompatible configurations. A targeted run
  returned **1 failed/1 passed**; the original test assertions were preserved and
  implementation corrected. Partial wider/full runs were stopped/superseded.
- Two presentation edge probes exposed ambiguous nested quotes/numeric parentheses;
  now they require review instead of exact merging. Their superseded partial suite
  was stopped, not reported green.
- The new capture test needed an explicit test-epoch fixture after a Django flush;
  it now creates only its isolated missing test row. No production data is seeded.
- Two repeated Widget runs failed the initial greeting assertion because the harness
  waits for a static launcher element before asynchronous module initialization; the earlier pass and final fresh-fixture retry are reported separately. A readiness wait was added only to the temporary runner before its unchanged
  greeting assertion. No repository UI/smoke file or product assertion was changed.
- The additional shared-coverage red test failed once before the last correction;
  current metadata equality alone cannot override incompatible evidence.

No original approved retention/history regression was rewritten. Final backend
runs include F05-R1, RR-2–5, H/F/T, N1, R1/R2/accounting, retention/coverage,
historical compatibility, migrations, PostgreSQL trigger/constraint/concurrency,
F01–F04, institution isolation and Chat/Widget/Integration tests. Redis broker
integration remains unexercised without `CLARUS_INTEGRATION_BROKER_URL`; no broker
or unrelated container was provisioned. No live OpenAI request occurred.

## 22. Git State

Initial and final branch `feat/bk-019-product-analytcs`, HEAD
`a21b151c2270541f89b4d6dee461eae74ef1fba8`. Pending individual files **91 → 104**
(36 modified tracked, 68 untracked). All 91 initial paths remain:
**79 byte-identical**, twelve scoped extensions listed in section 19. **13 new files**
are enumerated in the [final hash audit](bk-019-f05-rr1cf-worktree-audit.json).

No staged file, new commit, reset, clean, branch switch, discarded pending path,
push or PR. Raw SHA-256 comparison, not counts alone, proves preservation.
All migration files and previous historical reports match initial bytes.
The focused comparison patch against verified raw copies was saved outside the repo.

## 23. Remaining Risks

- No unresolved RR-1c–RR-1f technical defect was observed in the executed final checks.
- No automatic proof of semantic/sample independence, representative sampling,
  genuine reviewer independence or absence of multi-edit paraphrases/contamination.
- Conservative near-duplicate/wrapper review can flag legitimately different inputs;
  review is not silent semantic merging. Active alarms cannot be waived by a string
  attestation alone; evidence must be resolved/resubmitted under independent review.
- Real diversity review, labeling/adjudication, semantic certification, real-domain
  approval and production release authorization remain incomplete and separate acts.
- RR-5 privileged DB/command trust and RR-6 operational risk remain documented.
- Redis worker integration needs its configured isolated broker; no live provider,
  external SMTP or screen reader coverage is claimed.
- Pinned runtime/data incompatibility deliberately invalidates evidence. Harmless
  implementation refactors can conservatively require reevaluation/reapproval.
- No claim of full UTS #39 conformance, font-independent equivalence, complete semantic
  duplicate detection or independent Claude approval.

## 24. Final Status

**F05 RR-1c–RR-1f REMEDIATION COMPLETE — READY FOR FOCUSED INDEPENDENT REVIEW**

This is not independent Claude approval, independent semantic certification,
real-domain approval or authorization to publish thematic Analytics.
