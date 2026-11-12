# T05 — N2 conservative domain classification; publication disabled

**Authoritative product decision:** no themes may be published until independent
validation and separate explicit product/privacy approval. Tests do not authorize
publication. N2 supersedes the earlier generic lexical classifier and its local
96.15% precision claim. That corpus did not establish safety for personal inputs.

## Classification policy version 2

Category kinds remain Canais de atendimento, Documentação exigida, Prazos,
Procedimentos and Requisitos. These are NOT a global fallback taxonomy. Only a
reviewed `DomainPolicy` in `knowledge_gap_domains.py` can associate an explicit
Institution/Assistant pair with benign institutional service subjects and a
subset of category kinds. The production registry is empty. Institutional admins
cannot create/edit profiles, keywords, grammar or approval flags.

`classify(question, institution_id=..., assistant_id=...)` returns unknown when
scope is absent/foreign, no policy matches, the policy is ambiguous or the whole
question lacks sufficient positive domain evidence. A generic term such as prazo,
requisitos, atendimento, documento, procedimento, processo, emissão or renovação
is never sufficient. No free-form categories, provider calls, embeddings or queues
are introduced. The classifier uses a deliberately small closed language:

- An approved intent expression (such as a general request for required documents).
- One complete, explicitly reviewed benign institutional service description.
- The ENTIRE normalized question must match, with at most one terminal `?`/`.`.

No arbitrary suffix/prefix slots or discarded contextual clauses exist. Negation,
conflicting intents, personal/family/employment/medical context, quotations,
unrecognized synonyms and spelling variants fail closed. This intentionally
accepts false negatives. Category presence or service-domain membership is not
blanket authorization to publish personal situations involving that service.

Normalization: casefold and NFKD, ordinary Portuguese accent removal and whitespace
normalization. Only the ordinary accent set is removed; combining letters are
retained so normalization cannot silently erase that contextual data. Unicode
control/format/surrogate characters are rejected. Mixed-script near-misses and
unconsumed invisible characters do not match. This is NOT general-purpose content
moderation or a guarantee of understanding every Unicode/semantic attack.

## Classification v2 capture and provenance (historical migration)

The existing `taxonomy_version` column now versions the complete classifier/domain
policy (value 2). Labels alone did not change, but trust/meaning did. New captures
are tagged 2; every rule/domain/subject revision must use a new version. V1 rows
are unvalidated and excluded by aggregation, never silently relabeled or backfilled.
The source turn passes its trusted Conversation institution/Assistant scope and
its own in-memory question. No historical Message pairing by ID/order/proximity.

A data-only migration records the version-2 deployment epoch in the existing
epoch model, independently of private activity. Coverage is never backdated to
the v1 migration epoch. An
additional reviewed effective date and approval date per domain prevent pre-review
months from becoming eligible by simply toggling publication flags. Missing,
partial operational coverage remains unavailable. Individual classification failures
do not determine public availability. The classifier-v2 migration needed no new
tables/columns; N1 subsequently adds independent operational intervals. That earlier
migration only inserts the missing v2
epoch; no existing classification or snapshot is deleted or rewritten. A metadata-only
rollback invalidates the v2 epoch; reapplication records a fresh deployment date.

Marks remain potentially personal derived data through their Conversation FK;
there are no question/answer copies, user/session fields, Admin or individual
endpoint. Capture failures use savepoints and fixed logs without exception text.

## Separate publication boundary

`THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED=False` and
`THEMES_PRODUCT_PRIVACY_APPROVED=False` are additional server code locks. They
apply even to the ordinary isolated Analytics test mode. Existing themes release
lock and backend flag remain in force; the R1/R2 mechanism additionally requires
an explicit privacy profile, absent in production defaults. Dedicated tests simulate
approvals via monkeypatch only; no such approval exists in production code.

Publication additionally requires per-domain independent validation, publication
approval, an explicit `approved_from` date, effective coverage for the whole month,
correct ownership and category scope. This considers ALL configured domains of
the institution, not just a favorable individual category. Closed months, seven
consolidation days, protected recurrence threshold 10, alphabetical ordering,
no residual/ranking/raw counts and immutable snapshots remain. After R1/R2,
one Conversation/month selects at most one eligible fixed category, and all bins
(including raw zero) are protected before recurrence decisions. False positives
and suppression are possible; this does not relax classifier approval.
The [R1/R2 proof and utility report](../bk-019-r1-r2-remediation.md) scopes the
numerical guarantee and preserves the N2 gate. Classification and aggregate publication are different decisions.

When withheld, the API explicitly says withheld_by_policy, not zero/empty observed
activity. An empty themes list is accompanied by that state. V1 snapshot themes are
masked BEFORE payload validation, preserving separately authorized Feedback and
protected utilization and avoiding leaks through JSON/HTML/old snapshots. Stored
snapshots remain untouched for recovery; revoking domain approval also masks them.

N2/D8 retention now also bounds unpublished months: the earlier of publication
+ 30 days or UTC month closure + 45 days. Capture is independently server-gated,
off by default. Purge and legacy internal diagnostics commit atomically; prospective public
retention eligibility follows independent operational policy history; no historical reconstruction
or retroactive Conversation/Message/Feedback retention is introduced. Production
scheduling must be configured/verified externally. See the
[retention remediation](../bk-019-d8-retention-remediation.md).

## Evaluation

The original Claude artifact was recovered read-only; 23 sensitive probes are
versioned separately from 10 additional context-free probes and the new 134-case
synthetic acceptance candidate. The new acceptance corpus is separate from rule
and tuning fixtures and uses different benign service subjects. It is a locally
maintained candidate, **not independent reviewer approval**. Results and corpus
provenance are in the [N2 report](../bk-019-n2-remediation-report.md).

Zero unsafe categorizations in that corpus is necessary to consider release, never
proof of zero real-world error, anonymity, or publication authorization. Actual
profiles, broader evaluation, cross-metric inference, D10 identifiers and all
remaining privacy decisions still require review.


## N1 operational availability

The [N1 coverage history](../bk-019-n1-coverage-remediation.md) replaces public
availability based on individual CoverageFailure markers. A compatible, independently
certified global operational timeline must cover the UTC month. Classifier epoch
and domain approvals remain necessary, but do not prove capture activation.
Individual errors contribute no valid category and do not discard other captures.
The public methodology always describes valid captured classifications with partial
processing coverage. Unknown categories and error counts are not disclosed.
The numeric R1/R2 mechanism and all classifier/publication approval gates remain
unchanged; configuration certification is not production disclosure approval.
