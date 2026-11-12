# BK-019-F05 — approved structural certification contract

D1–D8 are **formally approved by the product owner in the Final Alignment task**.
They are binding product decisions, distinct from earlier F05 D-01–D-04. This
contract supersedes the blocking role of D-03 confidence thresholds for G. It
approves neither a human reviewer nor any real institutional domain or release.

## Population and technical criterion (D1/D2/D3/D7)

The existing shared production generator defines
`G = G(classifier, effective DomainPolicy)`. G consists of canonical effective
positive grammar elements with their authorized category mappings, not arbitrary
submitted rows and not every raw spelling. The existing guards, normalization,
intent prefixes and production classifier are unchanged.

For each supported policy, the census must contain every required G element
exactly once. Missing/extra/effective-duplicate rows, changed IDs concealing a
repeated element, incompatible identities, incomplete A/B/adjudicated labels or
unrecorded adjudication are rejected. The technical result is **PASS exactly when
this nonempty census is complete and every adjudicated label matches its
classifier-authorized category**. An honest complete census with discrepancies
is an auditable FAIL, never a passing technical evaluation. A forged PASS is rejected.

The global taxonomy remains exactly five categories. Each DomainPolicy can
explicitly authorize one, several or all five. G includes only that subset and the
policy's subjects. Reports retain all five global category coordinates, with zero
support for unauthorized categories. Empty/invalid domains cannot pass vacuously.
The existing enumerator conservatively blocks unsupported/unreviewable policies,
normalization/category collisions and alternative classifier paths; it never
silently drops their terminals. No production grammar is expanded or repaired.

D3 explicitly assumes that this classifier is context-free **for this G contract**.
The implementation's only positive path depends on the entire normalized question
and effective policy. This assumption does not prove that real institutional or
conversational interpretation is context-free. Zero discrepancies for G establish
neither universal semantic safety, 100% real-world precision, handling of all
sensitive/ambiguous questions nor useful recall for authentic questions.

κ is descriptive and nonblocking for G, including when undefined for a one-category
policy. The approved technical criterion is exact completeness plus zero errors.
No Clopper–Pearson bound is applied to the complete finite census.

## Evidence, schema versions and integrity

The existing v2 schema is retained with the approved protocol identifier
`f05-census-v2` and census purpose `certification_census`. The earlier
`f05-census-proposal-v2` is unsupported for new certification. Legacy v1 reports
remain diagnostic/audit artifacts and cannot authorize grammar certification.

`prepare_census(policy)` remains an unlabeled template: reviewers and all human
labels start null. Existing `enumerate_grammar`, `census_digest`, `corpus_digest`
and `verify_technical_evidence` are reused. The protocol digest now binds the
approved D1–D8 decisions and D8 implementation identity. G/category mapping,
classifier/DomainPolicy identity, taxonomy/configuration, effective text policy,
protocol version and annotation content are reconstructed and checked. The report
embeds the actual census and optional separate utility/adversarial inputs.

`verify_technical_evidence()` recomputes coverage, predictions, labels, confusion
matrix, category counts, errors, agreement and the technical PASS/FAIL. It compares
the entire output, using strict schemas/JSON and deterministic serialization.
It can verify an honest FAIL report as consistent evidence; that is not a PASS.
Missing/extra fields, duplicate JSON keys, nonfinite numbers, incompatible versions,
old policy/classifier identities and tampered results are rejected. The old
nine-field success stub remains rejected. Supplied success/approval booleans
cannot replace this recomputation.

The report explicitly separates:

- `evidence_structure_valid` and `technical_census_result` (computed);
- `methodological_assumptions` (D3, scope and limitations);
- utility and adversarial results (separate purposes/counts);
- `attestation_declared` versus `attestation_verified=False`;
- `domain_approved=False` and `publication_authorized=False`;
- `certification_decision=NOT_CERTIFIED_EXTERNAL_REVIEW_REQUIRED`.

The notice is `TECHNICAL EVALUATION — NOT HUMAN CERTIFICATION`. Synthetic test
records and declarations are explicitly development-only; no actual human
certification data or approver identities are generated.

## Human review, institutional action and publication (D5)

`policy_evidence_status(policy)` now validates the policy-bound evidence digest and
validated classifier/policy digests, invokes full evidence recomputation and
reports the actual technical census result. `evidence_valid(policy)` uses that
computed result **and requires verified external human and institutional approval**.
The latter statuses remain False because no trusted external attestation or
institutional authorization was supplied/configured. This is an external governance
requirement, not an unapproved product decision or a missing positive test fixture.

Arbitrary reviewer/approver names, an author-written approval block, hashes,
DomainPolicy approval booleans or a commit cannot establish identity, independence,
legitimate authority or real review. A real certification requires identified
independent reviewers, externally verifiable review evidence and an identified
authorized institutional approver acting through a distinct reviewed authorization
action bound to the exact artifacts. That future governance integration/action
must not accept author-controlled declarations as proof. No such record is created
by this work. Existing downstream privacy/retention tests retain explicit, isolated
authorization dependency mocks; unmocked security tests exercise the real boundary.

Technical PASS therefore means prepared for independent review. Actual production
additionally requires genuine utility review, the existing independent privacy/
release gates and operational prerequisites. All production gates remain disabled.
No report, registration or revision automatically approves a domain or publishes.

## Utility and adversarial evaluation (D4/D6)

The existing utility evaluator is retained. Records require `origin_group` and
provenance. Record count and declared group count are separate; ten variants from
one declared group are one declared group, not ten independent observations.
`independent_observations` remains null. Recall, precision, matrix and abstention
are descriptive; no unverified convenience-sample interval is presented as a
population estimate. Utility results are nonblocking for **technical preparation**;
actual usefulness must be evaluated and reviewed before production authorization.
Missing utility evidence does not prevent a technically correct G census, but does
not satisfy this separate production prerequisite.

Plain utility lists are explicitly unregistered descriptive observations. An
independent utility evaluation must instead use the D8 registration/revision
artifact below. Structural registration alone does not prove independence or
representativeness. All utility evidence remains separate from G.

Adversarial Unicode, presentation, padding, homoglyph, wrapper and equivalence
controls remain executable regressions with zero contribution to census N. Their
failures are recorded separately and must be addressed by the security/release
review; a G PASS does not waive them. The original RR-1 suites are retained. No
new paraphrase detector, wrapper vocabulary or similarity threshold is introduced.

## D8 declared provenance, reserve and revision artifact

`knowledge_gap_utility.py` adds a small pure artifact workflow, not a database or
workflow engine. Its strict structure is:

```text
schema_version = 1
registration:
  protocol_revision = f05-utility-preregistered-v1
  protocol_digest
  evaluation_attempt
  classifier_digest, policy_digest
  preregistration_reference
  exclusion_criteria[]: id, description
  initial_samples[]: id, question, reference_label, origin_group, provenance, stratum
  reserve[]: same fields, array order is the fixed selection order
registration_digest
revisions[]:
  revision (0, 1, 2, ...)
  previous_corpus_digests[] (entire preceding digest sequence)
  exclusion: null for 0, otherwise sample_id, criterion_id, reason, evidence_reference
  replacement: null for 0, otherwise excluded_id, reserve_id
  corpus_digest
```

`prepare_utility_protocol(...)` freezes caller-supplied corpus, reserve, objective
criteria, attempt and external preregistration reference into revision 0, without
predictions. It does not create an external preregistration record. The original
samples and reserve remain present and unchanged in every subsequent artifact.

`replace_utility_sample(...)` is explicit and pure: it checks the whole previous
artifact, requires an active excluded record, a predeclared criterion, a nonempty
reason and external evidence reference, and chooses the **first unused reserve
entry of the same stratum**. Callers cannot choose a favorable reserve ID. The
replacement occupies the excluded record's position, produces exactly the next
revision, links every previous corpus digest and retains all originals and
exclusions. Exhaustion, wrong strata/order, absent reasons, silent removals,
broken history, reused reserve entries and frozen-registration changes fail.
There is no detected-wrapper exception or outcome-based automatic replacement.

`validate_utility_protocol()` reconstructs every intermediate active corpus and
digest before prediction. `utility_approval_binding()` returns the exact attempt,
registration digest, current corpus digest and revision for external comparison.
It is explicitly **not an approval**. Each replacement changes that binding; prior
approval cannot be reused. A changed utility artifact also changes its containing
report/evidence digest. No approval block is accepted inside the utility artifact.

The software verifies declared structure and consistency, not whether criteria
were truly objective/applicable, preregistration truly preceded predictions,
reviewers were independent, or someone inspected outcomes and rebuilt a history.
These require trustworthy external audit evidence. The report records those
verification statuses as False. Hashing or committing an artifact does not supply
that missing evidence.

For G, substitution is never allowed: removing/replacing a member makes coverage
incomplete; changing DomainPolicy requires a compatible new G/evidence identity.

## Existing CLI and direct API

Direct use remains `prepare_census`, `evaluate_evidence`, `verify_technical_evidence`
and the utility functions above. The existing `evaluate_knowledge_gaps` CLI now
accepts v2 using `--institution-id` and `--assistant-id` to resolve the current
trusted internal DomainPolicy registry. It never installs a submitted policy.
Optional `--utility` and `--adversarial` JSON files are evaluated separately.
No production policy is installed by these options. `--evaluated-at` remains
legacy-only because v2 reports are deterministic artifacts, not proof of timing.

```text
python manage.py evaluate_knowledge_gaps --corpus census.json --output report.json \
  --institution-id ID --assistant-id ID [--utility utility.json] [--adversarial controls.json]
```

The command still writes atomically only after valid evaluation and always states
NOT_CERTIFIED / production DISABLED. Legacy v1 invocation and its hygiene checks
remain available as qualified diagnostic arithmetic. D-03 precision/abstention/κ
thresholds no longer block or authorize G certification. Historical corpora,
reports, migrations, runtime algorithms and previously accepted limitations remain
preserved. See the [alignment report](bk-019-f05-alignment-report.md) for exact
current-run verification and the acceptance-matrix crosswalk.
