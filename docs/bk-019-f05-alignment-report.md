# BK-019-F05 — final alignment for independent Claude Code review

## 1. Executive Summary

D1–D8 are formally approved by the product owner. The existing foundation was
inspected first; the [pre-implementation gap matrix](bk-019-f05-alignment-gap-matrix.md)
records existing compliance and the precise missing behavior. The architecture,
classifier, census enumeration/coverage, Unicode controls and Analytics runtime
were preserved. Incremental corrections activate the approved zero-discrepancy G
criterion, recompute policy evidence, implement D8 utility revisions, align the
existing internal CLI and clarify the contract and report boundaries.

Technical evaluation remains separate from genuine human certification,
institutional approval and publication. No actual human approval, production
policy, preregistration event or release authorization was created. D1–D8 are
implemented decisions, not pending product choices.

**F05 STRUCTURAL CONTRACT ALIGNED — READY FOR INDEPENDENT FINAL REVIEW**

## 2. Baseline and Worktree Preservation

Initial branch: `feat/bk-019-product-analytcs`. HEAD:
`a21b151c2270541f89b4d6dee461eae74ef1fba8` (`a21b151`). The new inspection found
**114 individual pending files**, 36 modified tracked and 78 untracked, with no
staged changes. It did not assume the earlier count was still accurate.

The required status, diff stat, diff name/status, untracked list and HEAD commands
were executed before behavior changes. The [initial inventory](bk-019-f05-alignment-initial-worktree.json)
records those outputs and raw SHA-256/length of every pending file. Original bytes
were copied to `/tmp/clarus-f05-alignment-baseline`. No reset, clean, wholesale
rewrite, branch switch, staging, commit, amend, merge, rebase, push or PR occurred.
All changes are incremental against the actual uncommitted foundation, not HEAD.

Final branch/HEAD are unchanged; staged diff is empty. There are **124
individual pending paths** (36 modified tracked, 88 untracked).
All 114 original pending paths remain: **105 byte-identical** and
**9 scoped extensions** listed in section 11. There are 10 new paths.
The [final raw-hash audit](bk-019-f05-alignment-worktree-audit.json) records every
original initial/final SHA-256, all new paths, final status/name inventories and
unchanged staging/branch/HEAD. Its own hash is excluded to avoid self-reference.
No counts-only preservation claim is made.

## 3. D1–D8 Compliance Matrix

| Decision | Already implemented | Gap found / incremental correction | Tests | Final technical status |
|---|---|---|---|---|
| D1 | Shared production G generator, canonical enumeration, exact nonempty coverage | Retained; updated approved protocol identity | Existing T-C01–C04 / T-B controls | Implemented |
| D2 | Error counts, A/B/adjudication records | Replaced permanent decision-blocked status with computed PASS iff complete G and zero discrepancies; κ nonblocking | Zero/one-error and forged PASS; one-category undefined κ | Implemented |
| D3 | Actual closed positive path uses question + effective policy | Approved context-free assumption and limits now explicit in protocol/report/docs; classifier unchanged | Existing alternative-path/recorded-source regressions; assumption assertions | Implemented assumption, external contextual safety not established |
| D4 | Separate descriptive utility, recall/abstention, origin groups, null independent N | Replaced pending status with NONBLOCKING_DESCRIPTIVE; production utility review explicitly required | Bad/absent utility cannot change G result; grouping preserved | Implemented |
| D5 | Labels/declarations separated; old stub already rejected | Replaced constant-False predicate with policy-bound evidence recomputation plus explicit unverified external-approval statuses | Recompute instrumentation, consistent PASS/FAIL status, forged/absent attestation, disabled publication | Implemented technical/governance boundary; genuine external evidence absent |
| D6 | Separate adversarial results, zero census contribution; RR-1 suite intact | Retained without adding text detectors | Existing Unicode/equivalence/wrapper attacks; independent failure counts | Implemented |
| D7 | Runtime/enumerator already supported authorized subsets | Preserved; added all/one/several/empty and unauthorized-terminal coverage; five global report coordinates remain | Subset PASS even with small G and undefined κ; empty G rejected | Implemented |
| D8 | Only proposed documentation existed | Added strict immutable registration + sequential revisions with reasons, fixed same-stratum reserve, full linkage, retained originals and changed approval binding | T-E01–E05, rehashed bad order/reason, history corruption, reserve exhaustion, no predictions before freeze | Implemented structure/consistency; chronology requires external audit |

The previous D1–D8 decision-pending labels are no longer active. The prior foundation
report/reproduction/verification JSON remain historical audit records and are not
rewritten. Its living contract file links explicitly to the approved current
[alignment contract](bk-019-f05-alignment-contract.md).

## 4. D-03 Contract Transition

The product owner expressly superseded D-03 statistical blocking thresholds **for
G**. The sole blocking technical census criterion is a complete nonempty census
plus zero adjudicated category discrepancies. D-03 confidence bounds, minimum
sample sizes, sensitive/ambiguous negative-stratum supports and κ thresholds do
not block or authorize G certification. A one-category four-element G can pass
with undefined κ; no sampled precision threshold is smuggled into that result.

Legacy arithmetic routines and their regression tests remain available. The old
v1 evaluator explicitly labels its results as legacy descriptive statistics,
sampling independence unverified and D-03 superseded for G. Legacy
`final_certification_eligibility`/`all_required_gates_pass` remain non-authorizing
False; `metrics_gates_pass` describes only the old arithmetic. Confidence bounds
are conditional calculations, not established population-level estimates from
unverified convenience samples. Historical reports are preserved, not upgraded.

## 5. Grammar Census

`knowledge_gaps.py`, including grammar/normalization/router/guards, is unchanged
in this alignment. `enumerate_grammar`, canonical G, collision handling, coverage,
and frozen census validation are retained from the foundation. G is derived from
the actual classifier and effective DomainPolicy, never from submitted samples.
The unit is an effective recognized positive terminal with an authorized category.
Raw normalization/presentation variants do not add units.

Policies can authorize one, several or all five fixed categories. Empty/invalid
policies cannot pass vacuously. Unauthorized terminals, subjects, missing/extra or
effective-duplicate rows remain rejected even with different IDs or new hashes.
The report matrix retains the fixed five categories plus unknown; the production
thematic vector remains five-dimensional and unchanged.

The existing conservative enumerator blocks unsupported/unreviewable terminals,
normalization/category collisions or alternative loaded classifier paths instead
of silently omitting them. No new policy or production subject was installed.
Its code-level completeness claim is limited to the current closed-match path and
successfully enumerated policy; it is not universal contextual semantic safety.
D3's context-free assumption is explicitly approved for this methodology, not
asserted as a fact about real-world interpretation.

## 6. Evidence Verification

The approved protocol is `f05-census-v2`, census purpose `certification_census`,
retaining strict schema v2. Proposal protocol `f05-census-proposal-v2` and incomplete
legacy reports are incompatible for new grammar certification. The protocol digest
binds approved D1–D8 and the D8 implementation; existing classifier, policy, G,
taxonomy/configuration and text-policy bindings remain in the census identity.

`verify_technical_evidence()` reconstructs G and recomputes exact coverage,
predictions, human annotation consistency, matrix/category values, error count,
κ and technical PASS/FAIL. It compares the whole result and protocol identity.
A technically verifiable FAIL report remains useful evidence, but never a PASS.
Success fields, forged completeness, changed labels/digests, missing fields,
duplicate JSON keys, nonfinite values or old protocols cannot bypass the checks.

`policy_evidence_status()` checks the DomainPolicy evidence envelope's exact report
hash and validated classifier/policy identities, then invokes that verifier and
derives `technical_census_pass` from the verified result. `evidence_valid()` now
uses this computed outcome and requires separately verified external human and
institutional authorization. Tests instrument recomputation while preserving the
implementation digest; a constant-False placeholder no longer satisfies the test.
The old nine-field stub remains rejected.

The existing CLI dispatches strict schema v2 using the current trusted policy
registry resolved by institution/assistant IDs. It does not install a submitted
policy. Optional utility/adversarial files remain separate. Direct/CLI reports
match exactly under explicit UTF-8 decoding. Legacy CLI behavior stays available
for diagnostics. Output writes remain atomic and no command certifies or publishes.

## 7. Human Attestation Separation

Software checks labels, adjudication references, declared reviewer structure,
artifact consistency and the technical census criterion. It does not establish
actual reviewer identity/independence, authorized approval, representativeness,
context-free interpretation in the world or absence of prior result inspection.

The report distinguishes computed `technical_census_result`, methodological
assumptions, declared versus verified attestation, domain approval and publication.
`certification_decision` is `NOT_CERTIFIED_EXTERNAL_REVIEW_REQUIRED` even after
technical PASS. Actual external human and institutional verification statuses stay
False because no trustworthy evidence/authorization was supplied or configured.
There is no report-controlled override. Arbitrary names, hashes, commits, approval
strings or DomainPolicy booleans do not authenticate governance.

An eventual real institutional approval must be a distinct reviewed authorization
action bound to the exact evidence and institution/assistant, with independently
verifiable reviewers and an identified authorized approver. The current technical
preparation does not fabricate that action or a positive production path. Existing
isolated downstream authorization mocks are unchanged; real security tests do not
use them to claim actual approval.

## 8. Utility and Adversarial Separation

Raw utility lists retain required `origin_group` and provenance. They are explicitly
unregistered descriptive observations. Declared variants contribute to record
metrics and declared group counts, never automatically to independent N; that
value remains null. Recall/abstention are reported without convenience-sample
population confidence claims. D8 artifacts add declared independent-evaluation
structure, while external authenticity remains unverified.

Utility is nonblocking for technical G preparation. Actual usefulness must be
evaluated and reviewed before production. A low-recall utility result, missing
utility corpus or adversarial failure cannot silently change the defined G
population/criterion or waive separate production review obligations.

Adversarial controls retain separate counts/failures and zero census contribution.
Original 750/seven-effective, 304-presentation, 299-short, homoglyph, U+2800,
invisible, padding and wrapper regressions are retained. No vocabulary expansion,
fuzzy matcher, embedding, LLM or paraphrase detector was added.

## 9. D8 Provenance and Replacement

The new `knowledge_gap_utility.py` handles only the missing D8 artifact workflow.
It preserves the existing utility metrics rather than replacing them.

Registration binds protocol revision/implementation, evaluation attempt,
classifier/policy, external preregistration reference, predeclared objective criteria,
complete original corpus and fixed-order reserve. Every sample retains origin
group, provenance and stratum. Registration produces a frozen digest and revision
0 without predicting utility records. Canonical G integrity checks are separate.
No external preregistration record or trustworthy timestamp is invented.

Explicit replacement validates all prior history, requires an active sample,
predeclared criterion, nonempty reason and evidence reference, then automatically
chooses the first unused reserve record of the same stratum. There is no caller
choice of a favorable reserve ID, wrapper exception or automatic outcome-based
substitution. Each operation creates exactly the next revision, records every
previous corpus digest and retains original/excluded records and reserve entries.
Exhaustion, missing reasons, wrong order/stratum, altered registration or broken
linkage fail before utility prediction. Tests also rehash invalid content to prove
that rejection depends on the rules rather than only a stale hash.

`utility_approval_binding()` computes exact attempt/registration/current-corpus/
revision identity, explicitly not an approval. Every replacement changes this
binding; prior external approval is incompatible. A changed utility corpus also
changes the containing report/evidence digest. No approval block is accepted in
the utility artifact. The software verifies declared structure and consistency,
not actual chronology, objective applicability, human independence or selection
bias. Reports mark these external verification statuses False.

G itself has no replacement operation. Removing/replacing a required G element
makes the census incomplete; changing policy creates a different applicable identity.

## 10. Acceptance Matrix

The supplied T-A01–T-H05 invariants remain the reference. B/D were described as
groups without individual identifiers in the task history; no unseen case numbers
are invented. H is mapped to the five requested preservation groups.

| Case | Current coverage / outcome boundary |
|---|---|
| T-A01 | Approved strict v2 report and CLI/direct parity |
| T-A02 | Missing fields/labels rejected; existing tests retained |
| T-A03 | Duplicate IDs/JSON keys and wrong types rejected |
| T-A04 | Classifier/policy/protocol/text-policy identities checked; subset scope bound |
| T-A05 | Frozen census/registration/revision tampering rejected |
| T-B group | Original text attacks retained; variants do not add canonical G members |
| T-C01 | Complete G plus zero discrepancies yields computed PASS |
| T-C02/C03/C04 | Missing/extra/effective duplicate G rejected, independent of IDs |
| T-C05 | Ten variants from one declared group remain one declared group, independent N null |
| T-C06 | Adversarial samples never inflate census N; failures reported separately |
| T-C07 | Utility origin_group required, including registration/reserve |
| T-D group | Reviewer independence, sampling, context and selection bias are external requirements, not automated proofs |
| T-E01 | Explicit fixed-order same-stratum replacement produces next revision/history |
| T-E02 | Missing reason/criterion/evidence rejected, including after author rehashing |
| T-E03 | No census member replacement/removal allowed |
| T-E04 | Prior approval content binding and report/evidence digest incompatible after utility replacement |
| T-E05 | No silent automatic wrapper exception or outcome-based replacement |
| T-F01 | Old nine-field stub rejected |
| T-F02 | Fully recalculable PASS/FAIL reports verifiable; policy authorization recomputes |
| T-F03 | Wrong adjudicated label cannot be hidden by forged PASS/success booleans |
| T-F04 | Other classifier/DomainPolicy/proposal protocol rejected |
| T-F05 | Authenticity of human attestation cannot be conclusively established by declarations |
| T-G01/G02 | Computed technical success and declared attestation cannot replace genuine external approval or valid census |
| T-G03 | Current unmocked production gates and policy authorization remain closed |
| T-G04 | Effective subject/policy identity change invalidates old evidence |
| T-H01 | Existing legacy compatibility and RR-2 v4 retirement regressions |
| T-H02 | Fixed taxonomy, KnowledgeGapMark and recorded classifier behavior regressions |
| T-H03 | Disabled gates, empty production registry, profile None |
| T-H04 | Existing H/F/T, P2, W=7, L1=60 and institution/assistant isolation regressions |
| T-H05 | Existing retention, accounting, ledger/snapshot and cohort publication regressions |

All executable results are recorded below. External human requirements are not
reported as passing software tests. No D1–D8 item remains decision-blocked.

## 11. Files Changed

Nine preexisting pending files were extended:

| Path | Incremental change |
|---|---|
| `backend/apps/conversations/knowledge_gap_census.py` | Approved protocol/result/assumptions and existing utility dispatch; enumerator/coverage retained |
| `backend/apps/conversations/knowledge_gap_domains.py` | Policy-bound evidence recomputation and explicit external-authorization statuses |
| `backend/apps/conversations/knowledge_gap_configuration.py` | New authorization helper included in capture implementation identity |
| `backend/apps/conversations/knowledge_gap_evaluation.py` | Legacy D-03 output explicitly superseded/non-authorizing |
| `backend/apps/conversations/knowledge_gap_statistics.py` | Module documentation only; mathematical routines unchanged |
| `backend/apps/conversations/management/commands/evaluate_knowledge_gaps.py` | Schema dispatch/current-policy context and separate optional utility/adversarial inputs |
| `backend/tests/test_f05_structural_contract.py` | Two decision-blocked assertions adapted to approved technical PASS/FAIL and still-uncertified result |
| `docs/bk-019-f05-evaluation.md` | Current approved contract and D-03 supersession |
| `docs/bk-019-f05-structural-contract.md` | Historical proposal retained with explicit current-contract supersession link |

New source: `backend/apps/conversations/knowledge_gap_utility.py` (only missing D8
artifact workflow). New tests: `backend/tests/test_f05_contract_alignment.py`
(**36** approved-contract delta cases). New `alignment-*` documents contain the
initial inventory, pre-implementation gap matrix, approved contract, this report,
mutation results, verification evidence and final audit. The final inventory lists
every new path and hash. All other **105 original pending paths are byte-identical**.
A scoped diff was generated against `/tmp/clarus-f05-alignment-baseline`, rather
than confusing HEAD with the uncommitted foundation.

Previously approved F05-R1/RR-2–RR-6 implementation, historical reports/corpora,
Unicode data/validators, all migrations and Analytics runtime remain preserved.
The final audit compares raw bytes of all 114 original pending paths, not only Git
file counts or the committed HEAD. A scoped diff against the raw baseline remains
available outside Git for independent review.

## 12. Verification

All results below were executed during this alignment against the present source.
The [verification artifact](bk-019-f05-alignment-verification.json) records commands,
outputs/raw-log hashes, current source hashes and environment limits. S/F/O are
expanded there to the existing Windows venv and isolated launchers. PostgreSQL
**18.6** / pgvector **0.8.7** use the already-running dedicated test container.
Only new isolated `clarus_f05_alignment` / `clarus_f05_alignment_full` and their
`test_` databases were used; no production database was modified.

| Check | Result |
|---|---|
| Pre-implementation approved-delta red tests | 28 failed, 1 passed; genuine missing behavior/API reproduced |
| Final delta tests: `O -m pytest backend/tests/test_f05_contract_alignment.py -q --tb=short` | 36 passed in 3.00s |
| Focused PostgreSQL command below | 181 passed in 61.42s |
| Full backend: `F -m pytest -m '' --create-db --reuse-db -q --tb=short -rs` | **2750 passed, 1 skipped in 806.59s (0:13:26)** |
| `venv/Scripts/python.exe -m ruff check .` | All checks passed, exit 0 |
| `venv/Scripts/python.exe -m ruff format --check .` | 331 files already formatted, exit 0 |
| `git -c core.safecrlf=false diff --check` | Exit 0 |
| `S backend/manage.py check` | No issues, exit 0 |
| `S backend/manage.py makemigrations --check --dry-run` | No changes detected, exit 0 |
| `S backend/manage.py spectacular --file C:/Users/gabri_fe0vgg3/AppData/Local/Temp/clarus-alignment-openapi.yaml --validate --fail-on-warn` | Validated, no warnings/errors, exit 0 |
| `node.exe --test backend/tests/js/*.test.mjs` | 219 passed, 0 failed/skipped |
| Chrome Panel / Widget / Feedback | 58 passed / PASS / 56 passed; all clean teardown exit 0 |
| Current RR-1c–RR-1f mutation harness | Baseline 120 passed, 1 DB deselected; 7 killed, 0 survived |
| Current RR-1b mutation harness | Baseline 77 passed; 9 killed, 0 survived |
| Census/protocol digests, hash seeds 1/37/999 | Identical across three independent processes |
| Current unmocked gate snapshot | All gates False; registry empty; profile None; W=7 |

Focused PostgreSQL command:

```bash
S -m pytest backend/tests/test_f05_contract_alignment.py backend/tests/test_f05_structural_contract.py backend/tests/test_f05_rr1cf_evidence.py backend/tests/test_f05_classifier_configuration.py backend/tests/test_f05_review_remediation.py::test_r2_restrictive_historical_compatibility_pending_product_policy --create-db --reuse-db -q --tb=short
O -m tests.f05_rr1cf_mutations docs/bk-019-f05-alignment-rr1cf-mutations.json
O -m tests.f05_rr1b_mutations docs/bk-019-f05-alignment-rr1b-mutations.json
```

The final full suite includes current G/subset/evidence/D8 tests and all existing
Unicode/RR-1, F05-R1 retention, RR-2 v4 retirement, F01–F04, N1/R1/R2, H/F/T,
accounting/composition, PostgreSQL migrations/constraints/triggers/concurrency,
snapshot/ledger integrity, GET/HEAD and institutional-isolation tests. The one
Redis integration case was skipped because its isolated broker URL is not set.
External SMTP and screen-reader testing were not performed.

Intermediate diagnostics, not counted as final passing verification:

- First implemented offline run: 375 passed, 2 failed, 2 DB deselected. The two
  new tests needed a digest-preserving call spy and explicit UTF-8 report decoding
  on Windows. Fixes changed instrumentation/decoding, not security assertions.
  The next offline run passed 377 / 2 deselected before seven additional D8 tests;
  final delta/PostgreSQL/full runs include those additional tests.
- Initial draft lint flagged compact test statements/import order; formatting and
  import fixes resolved them without changing rules or adding lint exemptions.
- First Chrome Panel run: 44 passed, 1 failed with activation timeout. Server logs
  showed CSRF correctly rejected native form navigation with `Origin:null` because
  the smoke submitted before `activation.js` initialized. The **external temporary
  runner** was updated to await the existing module; original assertions and
  production CSRF/UI code were preserved. Fresh final runs passed Panel 58,
  Widget PASS and Feedback 56. The existing Widget readiness wait was retained.
  This initial failure is preserved in verification evidence, not hidden.

Chrome uses current application source, unique disposable DBs and ports
19298 / 19200 / 19281 / 19282. Mutations execute only in temporary copies.
No real provider call or production action was used to demonstrate a positive path.

No old test result is substituted for current execution. Development fixtures
contain synthetic declarations only. No real OpenAI client call was made.

## 13. Privacy Preservation

The classifier and normalization are byte-preserved in this alignment. The five
category codes/vector, `60//k`, L1 sensitivity 60, P2, W=7, H/F/T algorithms, DP noise,
cohort composition/accounting, ledger/snapshot integrity, F05-R1 retention ownership,
historical NULL isolation, migrations 0010–0014, RR-2 thematic-v4 retirement,
F01 GET/HEAD read-only behavior and tenant/assistant isolation are unchanged.

Authorization implementation identity intentionally changes because evidence is
now recomputed through its helper. Old operational identity is not silently
rebound, and no historical approval is rewritten. That is a fail-closed integrity
change, not a privacy-mechanism or retention change. No database migration/public
API addition is needed. The full PostgreSQL suite supplies the runtime regression
evidence; the raw audit separately verifies preservation.

## 14. Production Gates

The current unmocked process recorded:

```json
{
  "capture_enabled": false,
  "cohort": {
    "COHORT_RELEASE_APPROVED": false,
    "THEMATIC_COHORT_COVERAGE_APPROVED": false
  },
  "disclosure": {
    "ACTIVITY_RELEASE_APPROVED": false,
    "THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED": false,
    "THEMES_PRODUCT_PRIVACY_APPROVED": false,
    "THEMES_RELEASE_APPROVED": false
  },
  "domain_policy_count": 0,
  "evidence_valid_none": false,
  "observation_days": 7,
  "production_privacy_profile": null,
  "themes_enabled": false
}
```

No settings file, release constant, production privacy profile, production policy
registry entry or capture revision was enabled/edited. Test-only permissions remain
scoped to the existing isolated fixtures. Technical PASS is not production approval.

No capture, semantic certification, domain approval or publication was enabled.
All production policies remain absent. No human reviewers, approvers or real-domain
certificates were manufactured; the old nine-field fixture remains negative.

## 15. Remaining External Requirements

D1–D8 are approved and implemented. Remaining prerequisites are external work:

- Genuine independent A/B labeling and adjudication for the actual domain G.
- Externally verifiable reviewer identity/independence and actual human attestation.
- An identified authorized institutional approver and a distinct reviewed
  authorization action bound to exact evidence, policy and institutional ownership.
- Trustworthy external attestation/authorization evidence supplied through a
  reviewed governance integration/action; none is currently configured.
- Actual utility evaluation and usefulness review before production, with genuine
  preregistration chronology and exclusion applicability independently auditable.
- Existing operational/privacy/release prerequisites: authorized deployment,
  quiescent transition, prospective retention preparation, current coverage and
  explicit separate production release approval.
- Actual publication authorization; no technical report grants it.

Hashes identify matching content and commits record repository changes. Neither
alone establishes authorship, independent review, representative sampling,
legitimate authority or pre-result timing. No actual domain has been certified.
The existing RR-3–RR-6 trust/operational limitations remain documented and are not
claimed resolved by this certification-contract alignment.

## 16. Final Status

**F05 STRUCTURAL CONTRACT ALIGNED — READY FOR INDEPENDENT FINAL REVIEW**

This status concerns technical readiness for independent Claude Code final review.
It is not real human certification, institutional approval or production permission.
