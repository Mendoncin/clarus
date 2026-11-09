> Historical foundation/proposal record. The product owner has now formally
> approved D1–D8 in the Final Alignment task. The binding current contract is
> [the approved alignment contract](bk-019-f05-alignment-contract.md). The proposal
> below is preserved for audit; its decision-pending statements are superseded.

# BK-019-F05 structural certification foundation (proposal v2)

Status: **F05 CERTIFICATION FOUNDATION IMPLEMENTED — PRODUCT DECISIONS PENDING**.

This document describes an offline integrity foundation. It approves no product
decision, human reviewer, real domain, capture configuration or production release.
Previously approved F05 D-01–D-04, including D-03 arithmetic, remain recorded. The
new D1–D8 decisions are distinct and **all pending**. No replacement certification
criterion is active. No database migration or public API is introduced.

## Closed classifier contract and G

The only positive path in `classify_in_policy()` is an exact, unambiguous match of
`classifier_text(question)` against `grammar_candidates(policy)`. Both production
and `enumerate_grammar(policy)` consume that same generator. Input guards only
remove matches. Enumeration does not read corpora or private USER messages.

G is a finite set of **canonical classifier-effective representatives**, each with
its intended category. Raw case, ordinary Portuguese accent, whitespace and single
terminal punctuation spellings can map to the same representative. The statement
that a recognized input belongs to G refers to its effective representation, not
to every raw Unicode spelling. No census of G proves semantic safety for every
possible context in which its strings might occur.

For ordinary compatible policies there are two prefixes per authorized category
per effective subject. `10 × subjects` applies only when all five categories are
authorized and no collision or representation restriction intervenes. Existing
runtime subsets are enumerated exactly; whether subsets suffice for certification
is **D7 pending**. This foundation does not require or approve all-five coverage.

Enumeration checks active policy structure, effective date/revision, supported
categories, duplicate categories, original Unicode admissibility, normalized
subject collisions and duplicate/ambiguous terminals. It checks every canonical
terminal with the real classifier. Unsupported, inaccessible, noncanonical or
empty grammars are explicit technical blockers, never silently reduced censuses.
For example, overlength terminals, subjects ending in removable punctuation and
subjects outside the existing evaluation Unicode repertoire block this proposal.
The runtime's existing recognition behavior for those policies is unchanged; no
inverse Unicode normalization or truncation is invented to certify them.

A replaced classifier/router blocks enumeration. Shared-generator tests establish
that removing the positive candidates removes every positive output. Existing
recorded pre-refactor classifier comparisons and adversarial tests check unchanged
recognition semantics. Future positive paths require a new completeness review;
a version number or sampled test alone is not a proof about arbitrary new code.

## Identity and freezing

`census_manifest(policy)` binds the complete sorted G and category mapping to:

- actual classifier implementation/configuration digest (including the shared generator);
- effective DomainPolicy digest, institution/assistant, categories, subjects and dates;
- taxonomy definitions/version and configuration version;
- proposed certification protocol version and implementation digest;
- existing Unicode/evaluation-text policy identity.

Canonical JSON sorts keys, uses deterministic arrays, UTF-8 and rejects NaN.
`census_digest` hashes that manifest. It is independent of submitted samples.
`corpus_digest` additionally binds the exact annotations, IDs, review declarations
and corpus revision, sorting records by ID. Neither digest authenticates authorship,
reviewer independence, an approval, or the time at which a corpus was frozen.
An author can always recompute a hash of changed content; verification still
reconstructs G and compares every claimed result with a new computation.

## Executable proposed schema

`knowledge_gap_census.py` defines strict schema v2. Unknown or missing fields are
invalid. The JSON entry point additionally rejects duplicate keys (including nested
keys), nonfinite values and oversized evidence. Verification compares canonical
serialized results, distinguishing integers, floats and booleans.

A census has exactly these fields:

```text
schema_version = 2
protocol_version = f05-census-proposal-v2
protocol_digest
purpose = certification_census_proposal
classifier_digest, policy_digest, census_digest
corpus_revision
records[]: id, question, label_a, label_b, adjudicated_label, adjudication_reference
human_review: reviewer_a, reviewer_b, independence_attestation
corpus_digest
```

`prepare_census(policy)` produces **unlabeled** records and null human declarations.
No prediction becomes a human label. Tests annotate generated development records
only to exercise schema/integrity; those records are not certification evidence.
Each required G element must occur once as its literal canonical representative.
Changing IDs cannot hide a duplicate, missing element or out-of-grammar string.
Case/accent/presentation/padding/wrapper variants cannot add elements. There is no
wrapper detector, fuzzy matcher or semantic similarity threshold in this path.

Labels A/B/adjudicated must be complete and within the fixed taxonomy plus unknown.
Disagreement or adjudication differing from A requires an adjudication reference.
The original labels remain for reported κ and the disagreement count. A label
inconsistent with classifier output increments the recomputed error count. Honest
error reports remain technically verifiable; that is not a passing certification.
A forged zero-error result is rejected. D2 zero-error acceptance and the blocking
status of κ are **not activated**.

The evidence report has exactly:

```text
report_version = 2
protocol_version, protocol_digest, notice
census: complete frozen census artifact
utility: null or utility records[]
adversarial: null or adversarial records[]
technical_evaluation_result: recomputed observations and status
```

The development notice is `DEVELOPMENT ONLY — NOT INDEPENDENT CERTIFICATION`.
The result contains a complete 6×6 confusion matrix, category TP/FP/FN/support,
precision/recall, census count/completeness, adjudicated errors, disagreement count,
κ, declared-attestation status and separate utility/adversarial summaries. No
Clopper–Pearson bound is applied to G. Computed errors and κ are observations,
not a newly approved certification rule.

`verify_technical_evidence(report, current_policy)` reconstructs identities and G,
checks exact coverage and annotations, reruns predictions and all metrics, and
compares the entire reported result. Supplied `approved`, `statistical_pass`,
`final_certification_eligibility`, extra success fields or tampered results cannot
supply a passing comparison. The verifier is offline, not a publication dependency.

## Evaluation, attestation, domain approval and publication

The result boundaries are explicit:

- `evidence_structure_valid`: computed schema, identity and coverage consistency;
- `attestation_declared`: structurally present, distinct reviewer references;
- `attestation_verified`: always False; external human/governance evidence required;
- `domain_approved`: always False; separate authorized action required;
- `publication_authorized`: always False; independent existing production gates apply;
- `certification_decision`: `BLOCKED_PRODUCT_DECISIONS_D1_D8`.

No report verifies genuine reviewer independence, representative sampling,
real-world context, absence of selection bias or absence of prior result inspection.
An arbitrary name or an author-written approval block cannot establish those facts.
D5 must specify the separately reviewed authorization action and its binding to
exact evidence/classifier/policy identities. There are no new artificial approvers,
certificates, signed envelopes or registry entries.

`evidence_valid(policy)` now returns False for **all** claimed evidence. No approved
recomputable authorization protocol is available. This directly closes the old
nine-field stub vulnerability, rejects historical unsupported positive claims and
keeps capture with claimed certification and publication closed. Ordinary unapproved
diagnostic policies retain the existing capture semantics subject to all existing
runtime gates; production capture remains disabled. Operational invalid/revoked
transition recording is preserved. A future positive authorization implementation
requires approved methodology and a separate reviewed authorization process.

The legacy v1 evaluator retains D-03 numerical calculations and its preflight
regressions. It now reports `technical_evaluation_result` and declared human
structure separately. Legacy `final_certification_eligibility` and
`all_required_gates_pass` are explicitly non-authorizing and always False.
`legacy_declared_criteria_consistent` describes only the former self-declared
structure. `metrics_gates_pass` retains its original arithmetic meaning. Neither
can pass `evidence_valid()`.

## Census, utility and adversarial purposes

The proposed census contains only G. No negative question, generated variant or
utility row can increase its count. It is structural evaluation only until D1–D3
and D7 are approved.

Utility records have `id`, `question`, `reference_label`, **`origin_group`** and
`provenance`. They retain the existing original Unicode admissibility checks.
Reports distinguish record count and declared origin-group count. Ten variants
from one group yield one declared group and **null independent observations**.
Record-level confusion, precision, recall and abstention are descriptive only.
No confidence bound or independent sample count is inferred from declared groups.
The foundation makes no certification decision using utility; final nonblocking
policy requires D4. It does not relax the existing legacy evaluator preflight.

Adversarial records have `id`, `question`, `expected_label`. Forbidden Unicode may
appear intentionally as an executable input-policy attack. That does not make it
admissible census or utility evidence. Executable failures/counts are reported
separately with zero certification contribution. Original 750/seven-effective,
304-presentation, 299-short, homoglyph, U+2800, invisible and wrapper regressions
remain. D6 must approve their final role in the certification contract.

RR-1g: textual preflight cannot prove statistical independence. Existing validators
remain hygiene/adversarial controls; no new paraphrase heuristic is added. The
legitimate subjects `segunda via do diploma` and `segunda via do histórico` are
both required in G despite failing the legacy one-token-diversity preflight.

## RR-1h: proposed utility revision protocol, D8 pending

Census substitution is structurally impossible: removing a member makes it
incomplete; changing policy creates a new G identity. A new ID, new revision,
new hash or attestation cannot make an incomplete census valid.

The following **reserved proposed utility schema is documentation only**, not an
approved/executable replacement operation:

```text
protocol_revision
evaluation_attempt
corpus_revision
frozen_corpus_digest
previous_corpus_digests[]
preregistration_reference
predeclared_exclusion_criteria[]
original_entries[]
exclusions[]: original_id, criterion, reason, evidence_reference
preregistered_reserve[]: id, origin_group, stratum, provenance, fixed_order
replacements[]: excluded_id, reserve_id, same_stratum, selection_order, provenance
```

Proposed rules: freeze before prediction, keep excluded originals, require reasons,
select only the next authorized same-stratum reserve entry in fixed order, create a
new revision for every replacement, retain all previous digests and do not reuse
approval. D8 must approve these rules before an operation implements them. There
is no reserve-selection, replacement command, waiver, automatic wrapper exception
or invented preregistration record in this implementation. No repository hash can
prove freezing happened before results were viewed; external auditing is required.

## Decision register

| Decision | Supplied approval | Implemented extent |
|---|---|---|
| D1 census as blocking unit | None; pending | Enumerator and exact structural coverage only |
| D2 zero adjudicated errors | None; pending | Error counts computed; no acceptance decision |
| D3 context-free assumption | None; pending | Current code behavior described, contextual safety not inferred |
| D4 nonblocking utility | None; pending | Separate descriptive report; no active certification rule |
| D5 independent reviewer/reviewed authorization commit | None; pending | Declarations separated, authorization closed |
| D6 adversarial suite outside certification N | None; pending | Separate technical controls; no activated replacement contract |
| D7 five categories vs authorized subsets | None; pending | Actual authorized scope enumerated; acceptance not selected |
| D8 preregistered reserve/revision protocol | None; pending | Proposed fields/rules above; operations deferred |

These decisions are not the earlier approved F05 D-01–D-04. Nothing in the Claude
recommendation or a passing software test supplies product approval.

## Historical and runtime compatibility

Historical corpus/report artifacts remain byte-preserved audit material. They are
not automatically current evidence and are not rewritten or assigned invented
human provenance. New schema tests generate development content in memory. Any
future regeneration must bear the explicit development-only notice.

No production recognition rule, category, KnowledgeGapMark behavior, migration,
H/F/T mechanism, `60//k`, L1=60, P2, W=7, DP sampler/accounting/composition, snapshot
immutability, retention ownership, RR-2 thematic-v4 retirement, tenant isolation
or GET/HEAD semantics is changed. Classifier/capture digests intentionally change
with the shared-generator extraction and authorization correction; existing
operational evidence is not silently rebound. Production gates remain False and
`DOMAIN_POLICIES` remains empty. Detailed test and preservation evidence appears
in the [implementation report](bk-019-f05-structural-report.md).
