# BK-019-F05 RR-1b — focused corpus integrity remediation

## 1. Executive Summary

Implemented `pt-evaluation-v3`: finite Portuguese text admissibility, raw-code-point
validation before NFC, pinned visual comparisons, whole-corpus duplicate checks,
conservative replication alarms and an unresolved independent-diversity review gate.
Invalid evidence fails before classification and every statistical routine. No
production classifier, DP, capture, retention, publication or accounting change.

Final acceptance and Git audit results are recorded in sections 20–24 below.
Technical completion never establishes independent human semantic certification.

## 2. Repository Baseline

Initial branch `feat/bk-019-product-analytcs`; HEAD
`a21b151c2270541f89b4d6dee461eae74ef1fba8`. Exactly **77 pending paths**:
36 modified tracked, 41 untracked; no staged changes. Required status, diff stat,
name/status, untracked inventory and HEAD checks executed before implementation.

[Initial inventory](bk-019-f05-rr1b-initial-worktree.json) records all paths/SHA-256,
branch/HEAD, status, staged state and initial tracked diff. No AGENTS.md applied.
Seven existing pending paths were extended; 70 remain byte-identical. Their
original reviewer-tree copies were also checked against the initial hashes before
creating a 508-line focused comparison patch outside the repository.

## 3. Original RR-1b Reproduction

The first reconstruction actually executed against the pre-fix evaluator used its
existing structural decision fixture and fake unit-test URNs. It replaced one
stratum with 299 binary-position Greek/Cyrillic homoglyph variants, 299 trailing
Braille variants, or 149 homoglyph ambiguous variants. Each produced a distinct
stored/evaluation key, passed validation and reached statistics. All three returned
`metrics_gates_pass=true` and `final_certification_eligibility=true`.

Sensitive bound: `0.0099691467928992709919300137591179836295162801450922788614104`;
ambiguity bound: `0.0199048162206850838373373653432350547380661179763714987296182`.
These are software-vulnerability observations, never real certification.

Then located Claude's actual `test_rr4_corpus.py` at scratch tree
`b7a312d2-73e4-46c3-8f48-7d891cce0365`. Executed its original `inflate`, `homoglyph`,
`braille` and `braille_mixed` functions unchanged before editing the evaluator.
All six combinations (299 sensitive / 149 ambiguous × three generators) passed
validation, safety gates and eligibility. The original evaluator copy matches the
initial SHA-256 exactly. No claim of reconstructing or executing unavailable scripts.

Evidence: [reconstruction](bk-019-f05-rr1b-prefix.json),
[original pre-fix results](bk-019-f05-rr1b-original-prefix.json),
[original post-fix replay](bk-019-f05-rr1b-original-postfix.json).
The initial four focused regressions returned **3 failed / 1 passed in 3.45s**;
the combined attack already encountered one of the older control rejections.

## 4. Root Cause

Old evaluation policy v2 removed four selected ignorables, accepted nearly all
other letters/spaces, then used NFKD/casefold/NFC and a terminal regex. Greek,
Cyrillic and U+2800 survived as distinct keys. The production classifier abstained,
so malformed replicas inflated sensitive/ambiguous successful safety denominators.
Metadata consistency and a content digest did not establish observation independence.

## 5. Portuguese Evaluation Repertoire

The [exact policy](bk-019-f05-rr1b-text-policy.md) permits ASCII Latin letters;
`àáâãçéêíóôõúü` and uppercase equivalents; ASCII digits; U+0020 SPACE; and
`?!.,:;'"()-/%$`. Historical `ü` and administrative punctuation have explicit
rationales. Six combining marks are allowed raw only if NFC consumes them into
approved accented letters. Empty/non-substantive questions fail. All other
characters/scripts/spaces fail; no broad Unicode category `L` acceptance.

## 6. Unicode Security Policy

Original code points are checked before normalization. NFC handles legitimate
canonical accents; unsupported/unconsumed marks fail. No NFKC/NFKD compatibility
repair, character deletion, accent stripping or lookalike transliteration occurs.
Braille, mixed/whole Greek/Cyrillic, controls/format/bidi, joiners, selectors, tags,
fillers, default ignorables, compatibility forms and unauthorized whitespace fail
by construction of the finite repertoire.

NFD→mapping→NFD visual comparisons are internal only, derived from
[UTS #39 15.1 / revision 28](https://www.unicode.org/reports/tr39/tr39-28.html).
This is a restricted-repertoire defense, **not complete UTS #39 conformance**.

## 7. Unicode Data Reproducibility

Python 3.13.15 / UCD **15.1.0** verified. UTS #39 data **15.1.0**, revision **28**.
The full upstream confusables data digest is
`8289f833e4cf78fde56b2080dc0e42934ef5182c9c3f4dd1fbdf2bced69fd5ed`;
the seven-row bundled subset digest is
`3a4211e6c6fe19efa82e0fc1ab392ec1d8298d1dd14347d9b32eb2b0f53146e5`.
The mapping source, extraction scope and copyright/license are documented.

Existing dependencies were inspected. No Unicode library was present or added:
seven reachable official mappings are smaller and verifiable. There is no mutable
runtime fetch, dependency fallback or new installation chain. Every preflight
checks runtime UCD and bundled bytes; incompatible/missing/altered data fails.
Tests exercised incompatible UCD, corrupt mapping, missing mapping and changed
policy version. Policy/data metadata is included in corpus digests and offline
reports, so old approvals do not cover current evidence semantics.

## 8. Evaluation-Only Deduplication

NFC canonical equivalence, finite case translation, ASCII-space presentation and
the existing terminal policy produce an internal equality key. Accent, number,
unit, substantive word and internal-punctuation differences survive. A separate
visual index checks case-preserving and lowercase forms. Collisions such as `m/rn`
and `I/l/1` block review without asserting semantic identity or merging samples.

Checks cover the union of all records, files, labels, strata and provenance.
Diagnostics contain validated IDs and fixed reasons, never question text. Two
human annotations remain fields on one row. No duplicate record is silently dropped.

## 9. Diversity Preflight

Deterministic review alarms detect groups of 20 template replicas: presentation-only
changes, numeric-run templates, and one-position token substitutions for 6–64-token
questions. The exact rules and conservative false-positive behavior are documented
in the text policy. Twenty is an **integrity review trigger**, not a statistically
validated independence threshold. Number/word contrasts are not semantically merged.

Independent corpora additionally require
`human_review.diversity_review_reference`. Absence blocks before statistics,
even when another independence attestation exists. A reference cannot waive any
objective text/duplicate/replication rejection. Complex paraphrases/multiple edits,
representativeness and reviewer independence remain outside automatic proof and
require actual independent evidence review before resubmission.

## 10. Invalid Corpus Handling

The evaluator's first operation remains mandatory `validate_corpus`. The loader
now validates too, rejects duplicate JSON object keys and bounds file size. Input
is limited to 2048 code points/question, 2,000,000 corpus question code points and
16,000,000 JSON bytes. The existing sample ceiling remains unchanged.

API, loader and CLI regressions prove rejection. Spies on classifier,
Clopper–Pearson, exact lower/upper gates and κ assert no calls. The confusion matrix
is constructed only after the guarded classification step. No invalid denominator,
metric, eligibility result or report is returned. CLI writes only after successful
evaluation and uses a temporary file plus atomic replacement; a failed write is
cleaned. A preexisting report is never rewritten by invalid input and remains bound
to its own old corpus/policy digest, not the failed invocation.

## 11. Adversarial Results

- **299 homoglyph:** mixed-script generator rejected; whole-script Greek/Cyrillic
  examples rejected separately. No classifier/statistical calls or output artifact.
- **299 U+2800:** leading, trailing, internal, repeated and ordinary-space mixtures
  rejected raw; never converted to SPACE. No statistics/artifact.
- **149 ambiguous:** confusables, case/canonical/punctuation and formatting variants,
  plus metadata/stratum tests, rejected before denominator inflation.
- **299 combined:** homoglyph + U+2800 + ZWSP + BOM + soft hyphen + bidi + CGJ +
  selector + punctuation combinations rejected before statistics/artifact.
- **Original review replay:** all six original generators rejected by both
  `validate_corpus` and `evaluate`, with all five statistical/classifier spies unused.
- Earlier invisible-character protections now reject rather than silently delete.
- Valid Latin numbered templates, word substitution, inserted-letter and presentation
  clusters raise `INDEPENDENT_DIVERSITY_REVIEW_REQUIRED` before statistics.

## 12. Legitimate-Text Preservation

Positive tests retain negation, 10/100 days, kg/g, renewing/canceling, avó/avô,
internal commas/hyphens and decimal punctuation. NFC/NFD Portuguese accents share
an equality key. Legitimate raw decomposed/cased/spaced originals reach the
classifier unchanged. The admissible development pilot has 32 varied synthetic
controls and remains NOT_CERTIFIED; it proves no real sampling independence.

## 13. Production Classifier Isolation

Production grammar/classifier/configuration sources are byte-identical to the
initial inventory. Spies verify the exact original string, corpus immutability
and unchanged classifier digest. The explicit mutation substituting the comparison
key as classifier input was killed. No LLM, embedding, category or production
accepted-input change. Historical compatibility and public response schemas untouched.

## 14. Statistical Integrity

D-03 and `knowledge_gap_statistics.py` unchanged: precision lower bound ≥0.95,
sensitive upper bound ≤0.01, ambiguity zero unsafe plus upper bound ≤0.02, κ≥0.8,
reported recall and insufficient→not certified. Current tests verify exact binomial
boundary cases (59/299/149), independent finite-polynomial inverses, 6×6 matrix,
unknown, precision/recall/F1, abstention, denominators, κ and provenance/digests.

With explicit user authorization, only conflicting evaluation fixtures/tests were
updated. The accepted pilot excludes the forbidden Unicode/empty controls and a
long artificial repeated-letter control; malformed production-input behavior remains
covered separately without counting those controls as certification evidence. Existing numerical/provenance
arithmetic tests explicitly isolate only diversity preflight in test code; no
production bypass argument exists. The identical numbered fixture is independently
tested against real preflight and rejected. No D-03 assertion was weakened and no
real reviewer, attestation, approver or independent corpus was fabricated.

## 15. Property and Mutation Tests

Deterministic mutation generation includes 400 seeded Unicode code points,
forbidden insertions at every position, changed IDs/labels/strata/provenance,
monotonic invalid additions, canonical determinism, pinned version/data checks,
original classifier input, pre-statistics spies and atomic-artifact failure.
No new property-test dependency was required.

[Executed mutation results](bk-019-f05-rr1b-mutations.json): baseline 77 passed;
**9 killed, 0 survived**. Mutations bypassed raw+NFC repertoire checks, ran NFKC
before raw validation, permitted U+2800, permitted mixed-script Cyrillic a,
bypassed equality+visual checks, skipped mandatory preflight, rewrote classifier
input, skipped diversity and ignored UCD version. Redundant equality layers were
both disabled for the corresponding exploit mutation. Disposable copied trees were
deleted; no mutation was applied to the shared worktree. This is targeted mutation
testing, not exhaustive mutation-score coverage. The first harness attempt failed
on missing offline DB environment variables; it was corrected before any mutation
acceptance result, using unusable port 1 to forbid incidental DB access.

## 16. Performance

Replaced the unanchored terminal regex with one reverse scan; terminal semantics
are unchanged. Tests cover short text, mixed endings, long terminal/nonterminal
runs, unsupported Unicode-adjacent punctuation and 100,000-character malformed text.

[Current-host benchmark](bk-019-f05-rr1b-performance.json), old terminal regex alone
versus new full question key: 2048 characters **33.1ms vs 0.90ms**; 10,000 characters
**871.8ms vs 0.42ms size rejection**. Measurements are illustrative, not guarantees.
The old regex timings scale quadratically; the new scan is linear and input bounded.

## 17. Previously Approved Findings

F05-R1, RR-2–RR-5 and RR-6 implementations/runbooks remain byte-identical to baseline.
Retention ownership/NULL isolation/boundaries, migrations 0010–0014, N1, approved
legacy-v4 `withheld_by_policy`, H/F/T, P2, W=7, L1=60, `60//k`, ledger, budgeting,
snapshots, institution isolation and GET/HEAD read-only architecture are untouched.
RR-6 remains the documented outer-transaction cleanup/deadlock operational risk;
it is not reclassified as fixed.

## 18. Files Changed

Seven **preexisting pending paths extended for RR-1b**:

- `backend/apps/conversations/knowledge_gap_evaluation.py`
- `backend/apps/conversations/management/commands/evaluate_knowledge_gaps.py`
- `backend/tests/f05_pilot.py`
- `backend/tests/test_f05_evaluation.py`
- `backend/tests/test_f05_review_evaluation.py`
- `backend/tests/test_f05_rr_corpus.py`
- `docs/bk-019-f05-evaluation.md`

New implementation/test files:

- `backend/apps/conversations/knowledge_gap_evaluation_text.py`
- `backend/apps/conversations/evaluation_unicode/confusables-15.1-pt.json`
- `backend/apps/conversations/evaluation_unicode/LICENSE.txt`
- `backend/tests/test_f05_rr1b_integrity.py`
- `backend/tests/f05_rr1b_mutations.py`

New audit/evidence documentation is prefixed `docs/bk-019-f05-rr1b-` and enumerated
in the final worktree audit. Seventy original pending files remain byte-identical;
no initial path was removed. Historical development JSON/reports are retained,
explicitly incompatible with the v3 evaluation policy until regenerated.

## 19. Database and Migrations

No schema/model/migration change. Verification used only existing dedicated
`clarus-bk012-postgres` (PostgreSQL 18.6, pgvector 0.8.7), isolated databases
`clarus_f05_rr1b`, `clarus_f05_rr1b_final` and their `test_` counterparts. Existing
migration files, including pending 0014, are byte-identical. No production database,
configuration, secret or unrelated container was changed.

Docker Desktop initially was stopped. Started the engine and only the existing
dedicated container; no new image/container was installed. Own browser fixtures
created/refused-overwrite their disposable databases and were cleaned afterward.
An occupied native localhost:8000 listener was preserved: Widget/Feedback reran
using temporary copies with only ports changed to 18000/18081/18082 and a unique
disposable DB name. The unsuccessful original fixture process alone was terminated,
and only its own connection-free disposable DB was removed.

## 20. Verification

All commands used the established Windows venv. Abbreviations expand exactly:

```text
P = venv/Scripts/python.exe C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-rr1b-db.py
F = venv/Scripts/python.exe C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-rr1b-final-db.py
O = venv/Scripts/python.exe C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-rr1b-offline.py
N = '/mnt/c/Program Files/nodejs/node.exe'
```

P/F inspect only the dedicated test container, obtain its connection configuration
without logging credentials, set the named isolated DB and empty provider key, and
execute the requested module/script. O sets test settings and Python path without
accessing Docker or a DB. Mutation subprocesses use unusable DB port 1.

Executed focused commands:

```bash
P -m pytest backend/tests/test_f05_evaluation.py backend/tests/test_f05_review_evaluation.py backend/tests/test_f05_rr_corpus.py backend/tests/test_f05_rr1b_integrity.py -q --tb=short
# FINAL expanded attack corpus: 171 passed in 19.83s.
P -m pytest backend/tests/test_f05_rr1b_integrity.py -q --tb=short
# 77 passed in 1.90s; includes 299/299/149/combined corpora, prior invisibles,
# accents, meaningful contrasts, diversity, preflight, input preservation,
# Unicode pinning, provenance/digest and terminal-performance tests.
O -m tests.f05_rr1b_mutations docs/bk-019-f05-rr1b-mutations.json
# Baseline 77 passed in 1.71s; nine mutations killed, zero survivors/errors.
```

The required pre-fix red run and exact original review/reconstruction replays are
detailed in sections 3/11. The final focused command also includes D-03 exact
statistics, matrix/unknown/κ, independent-review provenance, loader and CLI checks.

Executed wider/full commands:

```bash
P -m pytest backend/tests/test_f05* backend/tests/test_cohort* backend/tests/test_knowledge_gap* backend/tests/test_n2* backend/tests/test_analytics* backend/tests/test_institution_activity_analytics.py --reuse-db -q --tb=short
# Intermediate: 1075 passed / 1 failed in 573.06s. See correction below.
F -m pytest -m '' --create-db --reuse-db -q --tb=short -rs
# 2535 passed, 1 skipped in 850.45s (0:14:10); exit 0.
```

The intermediate wider run collected a negative test before its correction:
`ação` + acute on its final plain `o` legitimately composes to an approved `ó`.
The corrected unsupported sequence adds an acute to already-tilde `ã`. This is a
test-expectation correction, not a weakened repertoire. The corrected final focused
run passed; the fresh full suite uses the corrected source and includes all of the
wider groups. The earlier focused runs also caught/then fixed loader exception
wrapping so safe `CorpusEvidenceError` diagnostics survive CLI validation.

After the full run, the 149-variant test generator was expanded to interleave
case and NFC/NFD changes within the attack corpus itself, in addition to their
existing separate coverage. No implementation code changed. The expanded focused
suite (171 passed) and all nine mutations were rerun successfully. An initial
expansion run caught a missing test-only `unicodedata` import (170 passed / 1 failed);
that import was corrected before the final expanded runs. The full 2535-pass result
therefore covers the final implementation with the prior test generator; the final
focused/mutation results cover the expanded generator.

Other current commands/results:

```bash
venv/Scripts/python.exe -m ruff check .
# All checks passed.
venv/Scripts/python.exe -m ruff format --check .
# 317 files already formatted.
git -c core.safecrlf=false diff --check
# Exit 0; existing CRLF conversion notices suppressed.
venv/Scripts/python.exe -m pip check
# No broken requirements found.
P backend/manage.py check
# System check identified no issues (0 silenced).
P backend/manage.py makemigrations --check --dry-run
# No changes detected.
P backend/manage.py spectacular --file C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-rr1b-openapi.yaml --validate --fail-on-warn
# Schema generated/validated; no warnings/errors.
N --test backend/tests/js/*.test.mjs
# 219 passed, zero failed/skipped.
N backend/tests/js/panel-browser-smoke.mjs
# 58 passed, zero failed: actual Chrome + Django + isolated PostgreSQL.
N C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-rr1b-widget-smoke.mjs
# PASS: actual Chrome embedding/CSP/session/rate/expiry/layout smoke.
N C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-rr1b-feedback-smoke.mjs
# 56 passed, zero failed: actual Chrome/Django/PostgreSQL.
```

The last two browser commands use the port-only temporary adaptations described in
section 19. Their unchanged repository sources were not edited. Their fixture was
started with P and `clarus-rr1b-widget-server.py`; Panel used
`P backend/tests/panel_browser_server.py`. All RAG/providers were mocked and own
fixtures were shut down/cleaned. Initial unadapted Widget smoke failed on the
existing port collision and is not counted as a pass.

No historical green run substitutes for these current commands. No screen reader,
external SMTP, live OpenAI request or production deployment was executed.
The sole full-suite skip is `backend/tests/test_jobs_integration.py:89`: no
`CLARUS_INTEGRATION_BROKER_URL` configured. Redis worker execution/failure paths
were not exercised and no broker was provisioned. No remaining RR-1b technical
verification blocker was observed. The fresh full run includes all F05-R1, RR-2–5,
N1, H/F/T, retention/coverage, migrations, direct PostgreSQL triggers/constraints,
R1/R2 accounting, institution isolation and Chat/Widget/Integration regressions.

## 21. Git State

Final branch `feat/bk-019-product-analytcs` and HEAD `a21b151c2270541f89b4d6dee461eae74ef1fba8`
match baseline. Pending paths **77 → 91**: 36 modified tracked and
55 untracked. All 77 original paths remain: **70 SHA-256-identical**, seven
RR-1b extensions listed in section 18; **14 new files** listed in the
[final audit](bk-019-f05-rr1b-worktree-audit.json). No missing path, unrelated
source change, staged file or new commit. No staging, reset, cleaning, branch
switch, commit, amend, merge, rebase, push or PR action occurred. Existing F05 work,
all migrations and disabled production gates are preserved.

## 22. Production Gates

Current runtime inspection: all **False**:
`ACTIVITY_RELEASE_APPROVED`, `THEMES_RELEASE_APPROVED`,
`THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED`, `THEMES_PRODUCT_PRIVACY_APPROVED`,
`COHORT_RELEASE_APPROVED`, `THEMATIC_COHORT_COVERAGE_APPROVED`,
`CLARUS_KNOWLEDGE_CAPTURE_ENABLED`, `CLARUS_ANALYTICS_ACTIVITY_ENABLED`,
`CLARUS_ANALYTICS_THEMES_ENABLED`, `CLARUS_ANALYTICS_COHORT_ENABLED`,
`CLARUS_ANALYTICS_ISOLATED_TEST_MODE`.
Production analytics/cohort profiles remain **None**, `DOMAIN_POLICIES=()`.
No gate was enabled, no evidence installed and no production release authorized.

## 23. Remaining Risks

- Technical Unicode/evidence validation is deliberately repertoire-specific; visual
  detection is not complete UTS #39 conformance or every-font equivalence.
- Semantic near-duplicates/multiple edits and paraphrases cannot all be proven
  mechanically. Review alarms can conservatively flag genuine template families.
- Synthetic controls do not establish representativeness, independent observations,
  reviewer independence, domain validity or human certification.
- Real sampling/diversity review, human labels/adjudication, approval evidence and
  semantic certification remain unresolved. References alone cannot prove reality.
- RR-6 operational risk and RR-5 privileged command/DB trust remain documented;
  F07 scheduling/monitoring and other prior operational dependencies are unchanged.
- Redis worker integration requires an isolated configured broker; no live provider
  calls, external mail or screen reader testing is claimed.
- Historical v2 development artifacts remain historical and fail current digests.
- Independent Claude review approval and production release authorization remain
  separate future actions. No synthetic administrative pilot was certified.

## 24. Final Status

**F05 RR-1b TECHNICAL REMEDIATION COMPLETE — READY FOR FOCUSED INDEPENDENT REVIEW**

This is not Claude approval, independent human semantic certification or production
publication authorization. Relevant current suites passed; the isolated Redis
integration skip and documented limitations above remain explicit.
