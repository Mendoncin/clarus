# Pre-implementation compliance review — approved D1–D8

The product owner's latest task explicitly approves D1–D8 and supersedes D-03's
blocking statistics for G. This matrix was recorded before behavior changes.
Source baseline is preserved in `bk-019-f05-alignment-initial-worktree.json`.

| Decision / boundary | Current source / test evidence | Initial status | Exact gap / minimal correction | Regression |
|---|---|---|---|---|
| D1 complete effective G | `knowledge_gap_census.enumerate_grammar`, `_validate_census`; existing T-C01–C04 | Implemented | Preserve shared production generator, coverage and finite denominator; activate approved protocol identity only | Existing coverage and adversarial tests |
| D2 zero discrepancies | `evaluate_evidence` computes errors but always says `BLOCKED_PRODUCT_DECISIONS_D1_D8` | Partial | Compute explicit PASS/FAIL from complete nonempty G and zero adjudicated errors; κ descriptive | Zero/one-error, undefined κ, forged result |
| D3 context-free assumption | Classifier uses question/policy only; proposal docs defer D3 | Partial | Record approved assumption and limits in protocol/report; preserve classifier byte-for-byte | Existing shared-path tests; assumption assertions |
| D4 nonblocking utility | `evaluate_utility` reports recall/groups but says D4 pending | Partial | Mark descriptive nonblocking utility and external utility review required before production; no convenience-sample population bounds | Utility failure/absence cannot change G result |
| D5 human / institutional approval | `evidence_valid` unconditionally False; declaration/approval fields separated | Partial | Recompute policy-bound evidence and census decision; keep actual authorization false without trusted external human/governance verification | Recompute spy, missing/forged attestation, valid technical census remains uncertified |
| D6 adversarial suite | Separate evaluator and zero certification contribution; original RR-1 suites intact | Implemented | Preserve; remove obsolete pending-contract wording | Existing T-B/T-C06 and RR-1 controls |
| D7 subsets | Enumerator/runtime accept nonempty authorized subsets; test all/one | Implemented, coverage partial | Preserve implementation; add several/empty/unauthorized scope and institution bindings; retain global five-category vector | All/one/several/zero category tests |
| D8 utility revision protocol | Structural contract documents reserved proposed fields only; raw utility list has no reserve/history | Missing executable enforcement | Add small immutable registration + sequential revision artifact; fixed same-stratum reserve, reasons, retained originals, attempts/previous digests, changed approval binding | T-E01–E05, tampered history, missing provenance/reason, reserve exhaustion, old binding |
| Authorization booleans | Nine-field stub rejected; real authorization False | Secure but incomplete | Preserve rejection while replacing constant predicate with recomputation plus explicit unverified external authorization status | T-F01–F05 / T-G01–G04 |
| Version/history compatibility | Strict proposal v2; historical v1/proposal unsupported for authorization | Implemented | New approved protocol identifier rejects proposal evidence; preserve historical files | Historical bytes unchanged, proposal rejection |
| CLI/direct API | Direct v2 functions exist; CLI only accepts legacy v1 | Partial | Add schema dispatch to existing internal CLI, resolving current policy from trusted registry; no new public API or registration | CLI/direct result parity; legacy diagnostics unchanged |
| D-03 transition | Legacy arithmetic and non-authorizing success fields retained; docs still say replacement pending | Partial | Retain diagnostic math/tests, explicitly mark historical thresholds nonblocking for G, update current docs without rewriting audit artifacts | Legacy success never grammar authorization |
| Production/privacy | Gates False, registry empty, privacy/retention runtime unchanged | Implemented | Preserve; no migration, new domain or production action | Full existing F01–F05 / PostgreSQL / Node / Chrome regressions |

Software cannot prove reviewer identity/independence, representativeness, real-world
context or the actual pre-prediction timing of preregistration. These remain
external requirements, not pending product decisions. No approval records will be
invented. A digest or commit alone does not authenticate human authorization.
