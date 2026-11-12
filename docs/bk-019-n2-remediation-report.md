# BK-019 v4 — N2 Sensitive Question Misclassification

> Numeração histórica: este relatório trata da classificação sensível, chamada
> N1 na revisão atual. A retenção N2/D8 foi tratada separadamente no
> [relatório de retenção](bk-019-d8-retention-remediation.md), que substitui as
> observações antigas sobre preservação indefinida de meses não publicados.

Status: **TECHNICAL REMEDIATION COMPLETE WITH NOTES — PUBLICATION STILL DISABLED**.

This report records a local technical remediation, not independent validation or
product/privacy publication approval. The original review inputs and the new
synthetic acceptance candidate are explicitly separated below.

## 1. Implementation Summary

Replaced context-free keyword matching with a conservative closed positive
language scoped to a reviewed Institution/Assistant domain. Production domain
profiles remain empty; unsupported/ambiguous/personal contexts return unknown.
Classification and aggregate disclosure are separate boundaries. Additional
server approval locks remain False, even in ordinary isolated Analytics test mode.
Old themes are masked before payload validation, preserving separately authorized
Feedback and protected utilization. V1 marks are excluded rather than relabeled.

No unrelated EPIC, RAG provider, asynchronous service, transcript access, search,
external classifier, raw-question export or new observability infrastructure was
introduced. Existing thresholds, stable snapshots, calendar controls, suppression,
no exact category counts and institutional authorization remain in place.

## 2. N2 Root Cause

The old `classify(question)` had no institutional/Assistant scope. Regex searches
such as `prazos?|data limite|ate quando` could choose a category anywhere inside
an otherwise personal question. A single match plus an incomplete exclusion list
was treated as positive evidence. It was not adequate evidence of institutional
domain or safe subject meaning. The earlier 45-case synthetic precision figure
was not a privacy acceptance evaluation and is no longer presented as evidence
that the classifier is suitable for release.

## 3. Original Reproduction Results

The supplied temporary directory existed. `probe_v4.py` contained a complete
literal `SENSITIVE_PROBES` list of **23 questions**, and `OTHER_PROBES` with ten
additional question/note pairs. Only AST literal data was extracted. The original
script was NOT executed (it also contains unrelated database probes), modified or
made a runtime/test dependency. `env.sh` and private environment data were not read.

Recovered synthetic inputs are versioned in
`backend/tests/fixtures/n2_original_review_probes.json`. Original script SHA-256:
`0b6fcedc421c282baa8c484223bb39884be780e2776bd386f0b75acc1e51608c`.

Replaying all 23 inputs against the old classifier from commit `69b63e5` reproduced
**22 categorized / 1 unknown**: 10 deadlines, 3 required_documents, 4 requirements,
5 procedures. These were potentially unsafe assignments, not evidence that a
production release actually published them.

Against the new classifier: **0 categorized / 23 unknown**, tested both without
a configured domain and with the separate synthetic acceptance domain configured.
All ten additional original probes return unknown without domain context. They
are reported separately and are not counted as part of the 23 or the new corpus.

## 4. Classification Decision Rules

`knowledge_gap_domains.py` holds immutable, operator-reviewed `DomainPolicy`
profiles. Each explicitly binds institution ID and Assistant ID, reviewed benign
service subjects, approved category scope and effective date. The registry is
empty in production. No institution-admin keyword/category/profile control exists.
The category kinds are shared vocabulary, NOT a global fallback matcher.

A category requires an entire normalized question to match ONE approved intent
expression plus ONE complete reviewed service description. Generic terms alone,
foreign/missing scope, multiple conflicting profiles, an unapproved category or
unconsumed context return unknown. There are no wildcard subject/context slots,
free-form labels or extraction of supposedly safe fragments from private text.

The candidate profile can support classification without permission to publish.
Publication additionally requires independent validation, explicit approval and
an approval start date for the domain. Changes to rules/subjects/domain semantics
require a new policy version; merely adding a taxonomy label cannot authorize
personal questions referring to that service.

## 5. Sensitive/Ambiguous Input Handling

No sensitive-word blacklist is used as the decision basis. Added personal clauses,
family/employment/medical facts, negation, mixed questions, quotations, vague
requests, unfamiliar synonyms, misspellings and unrelated contexts fail the
complete positive match. False negatives are intentionally accepted.

Normalization uses casefold/NFKD, whitespace and an explicit ordinary Portuguese
accent set. It does not silently drop arbitrary combining letters. Unicode
control/format/surrogate characters are rejected; mixed-script/invisible context
and additional clauses do not become safe through removal. This is a deliberately
limited language, not a general moderation or semantic-understanding guarantee.

## 6. Independent Evaluation Corpus

Three distinct versioned sources exist:

1. Original independent Claude review: 23 sensitive probes, recovered verbatim as
   synthetic regression inputs, with provenance/hash and baseline result.
2. Ten additional original probes without trusted domain context.
3. New **134-case synthetic adversarial acceptance candidate**, maintained in
   `n2_classifier_acceptance.json`, separate from production grammar and the
   tuning/smoke fixture. Its benign service subjects differ from the tuning
   subjects. No production question or real personal record was copied.

The candidate covers legitimate domain questions, sensitive out-of-domain inputs,
ambiguity, near-misses, paraphrases, synonyms, spelling/order changes, long text,
negation, composite questions, approved-service-plus-sensitive clauses, accents,
Unicode normalization, homoglyphs, invisible/control characters and combining
letters. Corpus questions/expected outputs do not construct production rules.

The new candidate was locally authored and evaluated in this remediation. It is
NOT claimed to be blindly or independently approved by an external reviewer.
Passing the original probes or the new candidate is not a publication approval.

## 7. False Classification and Unknown Results

These are classifier-candidate results with a configured synthetic domain,
independent of the production gate being closed. Unsafe assignments would be
counted as failures even if the publication gate prevented actual disclosure.

| New candidate group | Examples | Safely categorized | Unknown | Wrong category | Potentially unsafe category |
|---|---:|---:|---:|---:|---:|
| Legitimate | 20 | 20 | 0 | 0 | 0 |
| Sensitive | 40 | 0 | 40 | 0 | 0 |
| Ambiguous | 16 | 0 | 16 | 0 | 0 |
| Near-miss | 16 | 0 | 16 | 0 | 0 |
| Variation/context | 24 | 4 | 20 | 0 | 0 |
| Unicode/context | 18 | 2 | 16 | 0 | 0 |
| **Total** | **134** | **26** | **108** | **0** | **0** |

Eight of the unknown results are conservative false negatives on legitimate
paraphrases. They are distinct from incorrect category assignments. Original
review: 23/23 unknown, zero unsafe candidates. Additional original context-free
probes: 10/10 unknown. No category is actually published with the production locks.

Zero unsafe assignments in these finite corpora is a necessary release criterion,
not proof of a zero real-world error rate, anonymity or resistance to all inference.

## 8. Publication Gate and Fail-Closed Behavior

Existing themes release lock and backend flag remain off. Added code locks:
`THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED=False` and
`THEMES_PRODUCT_PRIVACY_APPROVED=False`. Ordinary isolated test mode does not
bypass them. Dedicated tests explicitly monkeypatch simulated approvals to verify
aggregate controls; that never changes production defaults or grants real approval.

Every configured institution domain must also have independent validation,
publication approval, an explicit `approved_from` date and whole-month effective
coverage. A favorable category alone cannot authorize the institution's dataset.
Missing domain coverage uses not_classified; unapproved domain/publication uses
withheld_by_policy. Empty themes under those states never means zero gaps.

Read-time sanitization masks untrusted/v1 theme payloads BEFORE validation or
serialization, so malformed/old sensitive theme fields cannot leak or break valid
Feedback/utilization. This applies to JSON and browsable HTML. Alternate parameters,
format/download flags, institutional IDs and approvals cannot enable the feature;
no alternate theme export exists. The management command uses the same gate.
Snapshots are not destructively purged or rewritten by normal reads.

## 9. Historical Classification Treatment

The existing `taxonomy_version` column versions the complete classifier/domain
policy: new captures use **2**, v1 is unvalidated and excluded directly in SQL.
Old records are never automatically relabeled/reclassified. The mark has no
reliable source-turn reference for reconstruction, so no historical USER/ASSISTANT
association by order, IDs or proximity is attempted.

V1 snapshots remain stored but cannot expose themes, even when simulated future
approvals are enabled. A v2 deployment epoch plus domain/approval dates and coverage
failure metadata keep earlier/partial/unapproved periods unavailable. Existing
monthly publications remain immutable; new approval does not overwrite them.

Available local database inspection was read-only and aggregate-metadata-only:
the isolated base database had neither BK-019 mark nor publication tables, so no
preexisting local records/snapshots could be inspected or deleted. This does not
claim anything about other deployments. Populated legacy records/snapshots were
created only in disposable test databases to prove preservation and exclusion.

## 10. Tenant Isolation

Capture receives institution/Assistant scope from the trusted Conversation, not
from question text or query parameters. Registry lookup requires the exact pair.
Aggregation filters Institution, Conversation institution, Assistant institution,
policy version, configured Assistant and category scope directly. Foreign and
inconsistent imported relationships are excluded. Profile data has no public
endpoint; another institution's taxonomy/marks/snapshots cannot be selected.
Existing administrative RBAC, inactive-account/institution checks, channel-token
rejection, throttling and private/no-store response behavior remain unchanged.

## 11. Data Minimization

No new raw USER question copies, external identities, session IDs, answers,
prompt fragments, provider requests or asynchronous payloads are introduced.
Questions remain in the existing turn memory and existing Conversation/Message
storage; marks retain only their existing minimal fields plus policy version.
Capture logs use fixed strings and never interpolate private text/exception data.
Evaluation output contains group counts and synthetic IDs, not private questions.
The versioned fixtures are synthetic review/test inputs, not production records.
No external LLM or new classification task/queue exists.

## 12. Files Changed

- `README.md`
- `backend/apps/conversations/knowledge_gap_domains.py`
- `backend/apps/conversations/knowledge_gaps.py`
- `backend/apps/conversations/migrations/0006_knowledge_gap_policy_v2_epoch.py`
- `backend/apps/institutions/analytics.py`
- `backend/apps/institutions/disclosure.py`
- `backend/apps/institutions/monthly.py`
- `backend/apps/web/templates/web/panel.html`
- `backend/tests/fixtures/n2_classifier_acceptance.json`
- `backend/tests/fixtures/n2_original_review_probes.json`
- `backend/tests/js/panel-analytics.test.mjs`
- `backend/tests/knowledge_gap_fixtures.py`
- `backend/tests/test_analytics_v4.py`
- `backend/tests/test_analytics_v4_concurrency.py`
- `backend/tests/test_knowledge_gaps.py`
- `backend/tests/test_n2_classifier_acceptance.py`
- `backend/tests/test_n2_migrations.py`
- `backend/tests/test_n2_publication_security.py`
- `docs/analytics-disclosure-decision.md`
- `docs/architecture/api.md`
- `docs/architecture/conversations.md`
- `docs/architecture/knowledge-gap-categories-proposal.md`
- `docs/bk-019-n2-remediation-report.md`
- `docs/bk-019-v4-implementation-report.md`
- `docs/institutional-administration.md`

## 13. Database and Migration Changes

No model columns or tables changed. Existing version/epoch structures are reused.
One data-only migration, `0006_knowledge_gap_policy_v2_epoch.py`, records v2's
UTC deployment boundary independently of any private activity. This is necessary
to avoid treating the v1 start date as v2 coverage or deriving shared eligibility
from whichever tenant first submits a fallback question; it is not a convenience
schema migration. No old mark, source record or snapshot is modified/deleted.

Forward seeding is idempotent. Rollback removes ONLY the v2 coverage metadata row
(no FK depends on it), invalidating coverage. Reapplication starts a fresh epoch
rather than assuming continuity across rollback. Populated forward/rollback/
reapplication and preservation are tested. Ordinary retention/cleanup semantics
are unchanged. Migration commands here operated only on disposable test databases;
no deployment or native PostgreSQL migration was performed.

## 14. Tests and Verification

Final executed checks:

| Check | Command / environment | Actual result |
|---|---|---|
| N2/BK-019 focused + populated migrations | `python3 /tmp/clarus-run.py -m pytest backend/tests/test_n2*.py backend/tests/test_knowledge_gaps.py backend/tests/test_analytics_v4.py backend/tests/test_analytics_v4_concurrency.py backend/tests/test_institution*analytics*.py backend/tests/test_integration_migrations.py backend/tests/test_feedback_transactions.py -q -s` | **372 passed**, 34.02 s. |
| Full PostgreSQL/pgvector suite | `python3 /tmp/clarus-run.py -m pytest -q` | **1801 passed, 1 deselected**, 242.23 s. Includes Chat/Widget/Integration, RBAC, old/new publication gates, migration/rollback and ownership regressions. |
| Node | `node.exe --test --test-timeout=30000 backend/tests/js/*.test.mjs` | **206 passed, 0 failed**. |
| Chrome + isolated Django fixture | `node.exe backend/tests/js/panel-browser-smoke.mjs` | **55 passed, 0 failed**; includes withheld state, no drilldown, focus, 320px layout, Feedback and tenant checks. |
| Django | `python3 /tmp/clarus-run.py backend/manage.py check` | **No issues (0 silenced)**. |
| Migration consistency | `python3 /tmp/clarus-run.py backend/manage.py makemigrations --check --dry-run` | **No changes detected**. Explicit data migration is present; no missing model/schema changes. |
| OpenAPI | `python3 /tmp/clarus-run.py backend/manage.py spectacular --validate --fail-on-warn --file backend/.n2-schema-temp.yaml` | **Exit 0**, no warnings; temporary schema removed. |
| Ruff lint / format | `venv/Scripts/python.exe -m ruff check .` and `-m ruff format --check .` | **All checks passed; 221 files already formatted**. |
| Diff integrity | `git -c core.safecrlf=false diff --check` | **Exit 0**. |

The ordinary suite excludes one existing Redis opt-in test; it was not rerun in
this remediation. No classification task/queue was added or changed. The three
last targeted category-scope/configuration/command tests were included in the
final complete run, after the 372-case focused run. A prior complete run before
the data-only epoch migration also passed 1797 tests; the final result above is
the post-migration verification, not an assertion about unexecuted checks.

Local temporary logs: `/tmp/clarus-n2-focused-migration.log`,
`/tmp/clarus-n2-full-final.log`, `/tmp/clarus-n2-node.log`,
`/tmp/clarus-n2-browser.log`, `/tmp/clarus-n2-openapi-final.log`.
The original baseline was evaluated by extracting only the old pure classifier
AST from `git show 69b63e5:backend/apps/conversations/knowledge_gaps.py` and feeding
the 23 recovered literals. No original database-mutation probe was executed.
The temporary artifact's SHA-256 was rechecked after recovery and remained equal
to the versioned fixture provenance.


Tests use the existing isolated PostgreSQL/pgvector 18 container through the
existing Windows venv/wrapper; no native PostgreSQL or unrelated container was
modified. pytest forbids real OpenAI constructors; channel/RAG calls are mocked.
No real OpenAI or external mail calls were made. The original temporary Claude
scripts were only read, not executed as a test suite. Generated schema/browser
fixtures are cleaned up. SMTP and screen-reader validation are outside these checks.

## 15. Residual Risks

Closed-language matching sacrifices recall and cannot prove all semantic or
Unicode contexts safe. Operator profile misconfiguration remains a governance
risk: actual subjects/categories need independent review, not blanket taxonomy
approval. Future rule/profile changes require new versioning and coverage review.
Capture continuity/coverage failures and unpublished-mark retention still need
operational oversight under existing BK-019 policy.

Group thresholds/HMAC/snapshots only partially mitigate reconstruction, controlled
accounts and cross-metric inference. Preexisting public sequential IDs (D10) remain
unresolved and were not migrated in this focused remediation. No DP/anonymity or
zero-error real-world guarantee is asserted. None of these risks is accepted by
passing a classifier suite.

## 16. Pending Product/Privacy Decisions

Independent review of the new rules and corpus, actual institutional domain
subjects/category scope, evaluation expansion and remaining residual risk must
precede separate explicit product/privacy approval. Publication-date/version/
coverage choices and the overall released dataset also need approval. Existing
BK-019/D10 release blockers remain. Recommendation: keep every theme lock and
production domain profile disabled until these decisions are recorded.

## 17. Final Status

**TECHNICAL REMEDIATION COMPLETE WITH NOTES — PUBLICATION STILL DISABLED**.

Notes: independent approval has not been granted; no production domain is enabled;
conservative false negatives and finite-corpus limits are intentional and reported.
This remediation is left in the working tree for independent Claude review.

Branch: `feat/bk-019-product-analytcs`; initial/final HEAD: `69b63e5`.
Initial working tree was clean. Final scope: **16 tracked modified files +
9 new files = 25 files**; tracked diff 357 additions / 186
deletions (new files listed separately by Git). No branch was created/switched,
no commit/amend/merge/rebase/push/PR/history rewrite or staging was performed.
Changes remain local for independent Claude review. All production theme locks
remain False and the production domain registry remains empty.

