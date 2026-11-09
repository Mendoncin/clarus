# F05 certification text policy — pt-evaluation-v4

This supersedes v3 for **current certification eligibility**. Historical corpora
and reports are retained, never upgraded or relabeled. A real reevaluation and
independent approval are required. Synthetic fixtures never establish certification.

## Mandatory preflight and comparison layers

Loader, direct Python `evaluate` and offline CLI all call `validate_corpus` before
classification, matrix construction, precision/recall/F1, abstention, κ or exact
confidence bounds. Invalid/review-required input aborts; no rows are silently
removed and no eligible report is returned. The CLI retains atomic report writes.

1. Validate schema and declared provenance; corpus records form one logical union.
2. Preserve RR-1b raw safety checks, NFC and its finite Portuguese repertoire.
3. Preserve canonical/case/SPACE/terminal-key duplicates and pinned visual checks.
4. Reject classifier-effective collisions using the **real production helper**.
5. Reject demonstrated peripheral-presentation collisions at the second record.
6. Require diversity review for uncertain token variations, short/ambiguous text
   and unresolved independent sampling provenance.
7. Only then compute D-03 statistics and structural eligibility.
8. `evidence_valid` requires the exact current validation-policy metadata, its
   implementation/rules digest, existing classifier/domain/evidence digests and
   independent-human provenance. Capture/publication keep their authorization gates.

Indexes are corpus-wide, independent of IDs, labels, strata, reviewers or source
files. Human labels A/B remain fields on one question. Errors expose IDs/fixed
reasons, never full question text. Keys are never classifier inputs.

## Preserved Unicode policy

The [historical RR-1b repertoire contract](bk-019-f05-rr1b-text-policy.md) remains
unchanged: ASCII Latin letters, approved `àáâãçéêíóôõúü` and uppercase forms,
ASCII digits, SPACE and `?!.,:;'"()-/%$`. Six canonical accent marks are allowed
raw only when NFC consumes them into approved letters. Unsupported scripts,
Greek/Cyrillic confusables, U+2800, Unicode whitespace, format/bidi/control/default
ignorables, compatibility glyphs and unsupported marks are rejected **before**
production normalization can conceal them. There is no silent repair.

Python UCD **15.1.0**, UTS #39 revision **28**, confusables data **15.1.0** and bundled
mapping/license remain pinned. Mapping SHA-256:
`3a4211e6c6fe19efa82e0fc1ab392ec1d8298d1dd14347d9b32eb2b0f53146e5`.
Source-data SHA-256:
`8289f833e4cf78fde56b2080dc0e42934ef5182c9c3f4dd1fbdf2bced69fd5ed`.
Missing/altered data or an incompatible UCD fails closed, with no runtime fetch or
weaker fallback. Restricted skeleton comparisons remain defense in depth, not full
UTS #39 conformance or proof of semantic identity.

## RR-1c: classifier-effective representation

`knowledge_gaps.classifier_text` contains the exact block extracted from
`classify_in_policy`: call unchanged `normalize`, remove **one** terminal `?` or `.`,
then `rstrip`. Production still performs its original type, 500-code-point and
control guards first. `!` remains significant to production; repeated `??` loses
only one mark. Production grammar, domain matching and output categories are
unchanged. The normalization function itself is source-identical to baseline.

Evaluation calls this same helper on the **original** admissible question. It
rejects raw strings exceeding the classifier's 500-code-point guard instead of
counting length-driven abstention as safety evidence. RR-1b's 2048-code-point
Unicode/key utility bound remains; the statistical corpus is stricter. Total
question text remains capped at 2,000,000 code points and JSON at 16,000,000 bytes.

Portuguese diacritics that production strips are therefore the same effective
input. `avó/avô` may collide while having different meanings. The diagnostic states
representational collision, never semantic equivalence. Distinct numbers, units,
negation, subjects and intent words remain distinct under this key whenever the
actual classifier preserves them. No rule is approximated independently.

The classifier configuration manifest includes the extracted helper, so changing
its implementation cannot silently retain the former classifier digest. A recorded
copy of the exact pre-extraction pure functions supports outcome regressions.

## RR-1d: demonstrated presentation equivalence

`presentation_key` uses production normalization only after Unicode admissibility.
It removes unambiguous whole-question quotes/parentheses, repeated outer wrappers,
review-demonstrated peripheral bullets/slashes and superficial terminal `?!.,:;`.
It preserves meaningful **internal** punctuation, numeric signs, percentages,
currency, units and ordered substantive content. A numeric adjacent slash is kept.

There is **no 19-variant allowance**: a second presentation-equivalent record is an
invalid duplicate. Existing canonical and visual layers remain independently active.

Ambiguous nested peripheral quotes, ambiguous peripheral parentheses and numeric
parentheses (which may encode a substantive sign) raise
`INDEPENDENT_DIVERSITY_REVIEW_REQUIRED` immediately, even for a single record.
They are not asserted equivalent. Ordinary internal quotes/parentheses and signed
values continue to be admissible individually. Originals are retained unchanged.

## RR-1e: ordered token and diversity review

After peripheral handling and actual production normalization, tokenization retains
ordered alphanumeric words/numbers, internal apostrophes/hyphens, and other internal
punctuation as separate tokens. It is not a bag of words.

- Every question with **2–64 tokens** receives the same indexed near-variation checks;
  there is no exemption for 2–5 tokens.
- Fewer than two lexical tokens, or more than 64 signature tokens, requires review.
  Long questions are never silently treated as independent to avoid resource work.
- An exact-sequence index and bounded single-token-deletion indexes detect one-token
  insertion, deletion and substitution candidates across the entire corpus, in either
  arrival order. Work is bounded by 64 tokens; there is no all-pairs fuzzy matching.
- A candidate blocks automatic evaluation **at the second record** as uncertain
  diversity. No original text is erased, merged or labeled semantically identical.
- The existing coarse 20-record token/numeric-template alarms remain additional
  review signals for other patterns. Twenty is not a validated independence cutoff
  and is never a tolerance for exact presentation duplicates.
- Independent corpora still require `human_review.diversity_review_reference`, along
  with two separate reviewers, independence and adjudication provenance. A reference
  cannot override any objective duplicate, Unicode rejection or active review alarm.

Negation, numerical values, units, different services/intents and substantive words
are protected from exact merging. A one-token contrast can nevertheless require
conservative review; that is an uncertainty decision, not semantic equivalence.
The development pilot excludes two former deliberate presentation/near-miss controls
and now has **30 synthetic questions**. Production negative controls remain tested.

Absence of alarms cannot prove representativeness, independent sampling, genuine
reviewer independence, absence of paraphrases, multiple-edit templates or contamination.
These remain responsibilities of genuine independent evidence review. No algorithmic
similarity heuristic is represented as a statistical independence test.

## RR-1f: exact policy/evidence compatibility

Offline report metadata identifies:

- `policy_version=pt-evaluation-v4`;
- `normalization_policy=nfkd-portuguese-v1`;
- `classifier_effective_policy=production-classifier-text-v1`;
- `presentation_policy=peripheral-wrappers-v1`;
- `diversity_policy=ordered-single-deletion-v2`;
- corpus schema/report versions **1**, UCD/data versions and mapping/source digests;
- an aggregate `rules_digest` over actual implementation and effective configuration.

The aggregate covers repertoire/marks/case maps, limits, thresholds, schema/label
contracts, normalization specification, terminal rules, production helper and the
canonical, visual, effective, presentation, token/diversity, loader, validator,
evaluator, corpus-digest and metadata/compatibility implementations. Existing code
identity utilities were reused; frozenset constants now have a deterministic sorted
encoding. Cross-process hash-seed regressions verify reproducibility.

Corpus approvals bind the same policy metadata through `corpus_digest`. Report
compatibility compares canonical JSON with exact field types/identifiers/digests;
a version label alone is insufficient. An implementation/configuration change
invalidates old evidence even when its version string was not bumped. Conservative
code-identity invalidation may also require reevaluation after harmless refactoring.

`evidence_valid` rejects absent/obsolete/mismatched policy metadata, Unicode or
implementation digests, unsupported corpus/report versions, synthetic origin,
missing human/diversity attestations and classifier/domain mismatch. Perfect
numerical flags cannot override incompatibility. Old reports are not edited,
deleted, upgraded or reapproved by these checks.

Capture configuration identity includes the current policy metadata and the
capture-evidence authorization helper. `matches_runtime` refuses certification claims whose evidence is incompatible;
`current_interval`, `month_covered` and `capture_configured` share that predicate. `publishable_policies` already requires
`evidence_valid` across monthly/cohort publication/read paths. Unapproved diagnostic
capture keeps its existing contract. Operational transition recording remains
possible after revocation/invalidity so historical fail-closed records can be kept;
recording a configuration does not authorize positive capture or publication.

No new public API enum/field, migration, external service, LLM or embedding was added.
D-03, H/F/T, L1=60, `60//k`, P2, W=7, retention, ledger and actual release gates remain
unchanged. Technical validation is not human certification or publication authority.
