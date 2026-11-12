# Portuguese certification evaluation text — pt-evaluation-v3

This is an **offline evidence policy**, stricter than production classification.
It applies to synthetic and independent corpora. It neither changes classifier
acceptance nor certifies synthetic observations. Historical v2 development JSON
and reports remain historical artifacts; their old evidence digest is incompatible
with v3. Regenerate development data with `tests.f05_pilot` before evaluating it.

## Repertoire and order

1. Check raw question type and length (1–2048 code points). Before normalization,
   every character must be in the finite repertoire below, or one of six potential
   canonical accent marks. No deletion, NFKC/NFKD compatibility repair, broad
   Unicode letter-category acceptance or Unicode-whitespace acceptance occurs.
2. Normalize NFC. Every resulting character must be in the final repertoire.
   At least one permitted letter or digit is required. Unsupported combinations,
   repeated accents, unconsumed marks and standalone accents fail.
3. Build internal comparison keys from valid text. Never change the stored
   question or the argument passed to `classify_in_policy`.
4. Reject canonical/evaluation duplicates and visual collisions across **all**
   records, regardless of IDs, files, strata, labels or review metadata.
5. Check diversity-integrity alarms and the independent human diversity gate.
6. Only then invoke classification, confusion matrix, κ and confidence bounds.

Final repertoire, exactly:

- Latin: ASCII `A–Z`, `a–z`, plus `àáâãçéêíóôõúüÀÁÂÃÇÉÊÍÓÔÕÚÜ`.
  `ü/Ü` accommodates historical Portuguese spelling and names. No other letters
  or scripts are approved, including Greek/Cyrillic lookalikes.
- Digits: ASCII `0–9` only.
- Whitespace: U+0020 SPACE only. Multiple ordinary spaces are valid presentation;
  comparison keys collapse them. Tabs, CR/LF, NBSP and all other spaces fail.
- Punctuation: `? ! . , : ; ' " ( ) - / % $` (spaces here are separators).
  These support question endings, clauses, quotations, parentheses, dates,
  identifiers, percentage values and administrative prices (`R$`). Internal
  punctuation remains in the equality key. Other symbols are unapproved.
- Raw accent marks allowed **only when NFC consumes them into an approved letter**:
  U+0300 grave, U+0301 acute, U+0302 circumflex, U+0303 tilde, U+0308 diaeresis,
  U+0327 cedilla. These exceptions permit canonical NFD forms of the listed
  accents; they do not authorize arbitrary combining sequences.

Everything else fails, including U+2800, controls, format/bidi controls, BOM,
ZWSP, joiners, soft hyphen, default ignorables, selectors, fillers, tags,
noncharacters, surrogates, private/unassigned characters, compatibility letters,
ligatures, fullwidth forms and unsupported marks. This follows from the allowlist;
no changing blacklist defines the boundary. Invalid text is never repaired or
counted as a correct `unknown` safety observation.

## Comparison layers

NFC establishes canonical equivalence. An explicit finite uppercase→lowercase
translation and ASCII-space collapse establish evaluation presentation equality.
No accent is stripped. The existing terminal policy is preserved: only a final
run of ASCII `?!.` and spaces reduces to one sign, priority `?`, then `!`, then
`.`. Absence of a sign, declaration, interrogation and exclamation remain distinct.
A reverse linear scan replaces the former unanchored, potentially quadratic regex.
Meaningful internal punctuation, negation, numbers, units and words survive.

Visual comparison follows the NFD → character mapping → NFD skeleton construction
from [UTS #39, revision 28 / Unicode 15.1](https://www.unicode.org/reports/tr39/tr39-28.html).
It uses only MA mapping rows reachable from NFD of the permitted repertoire.
Both case-preserving and evaluation-lowercase forms are compared, so `I/l`, `1/l`
and `m/rn` collisions require review. These seven mappings are defense in depth;
the finite repertoire itself rejects the demonstrated cross-script attack.
**No complete UTS #39 conformance is claimed**, nor a font-independent visual or
semantic oracle. A collision blocks evaluation, names IDs only, and never merges
samples, publishes a skeleton or claims the originals mean the same thing.

## Reproducibility and dependency decision

Existing dependencies contain no Unicode security library. No dependency was
added: seven reachable mapping rows are smaller and auditable compared with a
new library/version/installation chain. The upstream data is maintained by the
Unicode Consortium. Data was fetched during implementation, never at runtime.

- Unicode/Python UCD: **15.1.0**, checked with `unicodedata.unidata_version` on each
  validation. Verified project interpreter: Python **3.13.15**.
- UTS #39: **revision 28**, data version **15.1.0**.
- Source: <https://www.unicode.org/Public/security/15.1.0/confusables.txt>.
- Full upstream SHA-256:
  `8289f833e4cf78fde56b2080dc0e42934ef5182c9c3f4dd1fbdf2bced69fd5ed`.
- Bundled `evaluation_unicode/confusables-15.1-pt.json` SHA-256:
  `3a4211e6c6fe19efa82e0fc1ab392ec1d8298d1dd14347d9b32eb2b0f53146e5`.
- Mapping source copyright © 2023 Unicode, Inc. Unicode and the Unicode Logo are
  registered trademarks of Unicode, Inc. in the U.S. and other countries.
  Unicode License V3 and its copyright/permission notice accompany the subset
  in `LICENSE.txt`.

The subset is reproducible by parsing semicolon-delimited MA rows and retaining
sources in ASCII letters, digits, permitted punctuation/SPACE and the six accent
marks. All other reachable sources use identity mapping. JSON records source URL,
version, revision, extraction scope and upstream digest. Bundled bytes are checked
against the fixed digest on every preflight. Missing/modified data or another UCD
fails closed; no weaker fallback, network lookup or cache bypass exists.

Corpus digests now include evaluation policy/version/data metadata, alongside the
unchanged original questions. Reports include the same metadata. Old approvals
cannot survive an evidence-policy change. Classifier/domain digests remain their
separate existing identities; no production registry, gate or evidence is installed.

## Diversity-integrity and human gate

Corpus-wide equality is unconditional; duplicate labels from two reviewers remain
fields of one sample. No record is dropped. Mechanical alarms block statistics
when **20 records** share any of these signatures:

- identical letter/digit tokens after punctuation is ignored (presentation replicas);
- identical tokens after ASCII numeric runs are replaced by an internal marker
  (numbered templates, including numbers inside words);
- identical tokens with one token position masked, for questions with 6–64 tokens
  (one-word substitutions, inserted-letter variants and repeated prefix/suffix
  templates with one changing field).

These are deliberately explainable **review alarms, not validated statistical
independence thresholds**. Neither a numerical contrast nor a token substitution
is declared semantically identical. Two legitimate numerical/negation/unit/accent
contrasts stay separate. Large genuine template families can require resampling
or evidence-protocol review; the evaluator has no attestation override for an
alarmed corpus. Submitting the same alarmed corpus with another reference fails.

Independent corpora additionally require a nonempty
`human_review.diversity_review_reference`, alongside the existing two reviewer,
independence and adjudication references. This optional schema-v1 human-review
extension is mandatory for independent evaluation. Missing review raises
`INDEPENDENT_DIVERSITY_REVIEW_REQUIRED` **before statistics**. A reference documents
an external review requirement; the tool cannot authenticate humans, sampling or
independence. No real reference or reviewer is created by this remediation.

This stage does not prove semantic independence, detect all paraphrases or detect
all families with multiple substantive edits. Shared vocabulary alone is not an
alarm. Long questions receive presentation/number checks; the one-token signature
is bounded to 64 tokens. Independent sampling/representativeness and unresolved
similarity require actual human review before resubmission. Human attestations
cannot waive objectively invalid text, duplicates or automatic integrity alarms.

Total corpus question text is capped at 2,000,000 raw code points, JSON input at
16,000,000 bytes, and the existing sample-count ceiling is retained. This bounds
preflight resource use. JSON duplicate object keys fail. Loader, Python evaluator
and CLI enforce preflight; CLI reports are finalized by atomic replacement after
successful evaluation. Invalid input never opens the report output. A preexisting
report belongs to its original corpus/policy digest, never the failed invocation.
