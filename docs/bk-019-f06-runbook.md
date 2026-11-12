> **Supersessão F08 — estado atual:** a F07 (`bb50979`) retirou do código todas as rotas
> BK-016 v1 (`/api/integration/`), mantendo somente v2 com UUIDv4 público.
> Afirmações abaixo sobre IDs sequenciais expostos por v1, D10 aberto no código
> ou cutover ainda proposto registram o estado observado na F06; não descrevem
> o código atual. A remoção está coberta por `test_f07_operations.py` e pelas
> regressões F06. Não há produção nem ingresso real onde comprovar o cutover.
> A aprovação operacional continua pendente. Ver [F08](bk-019-f08-acceptance.md)
> e [runbook vigente F07](bk-019-f07-operations-runbook.md).

# BK-019-F06 — F07 operator prerequisites (not production execution)

> Historical F05/F06 record. Current operational procedures and the source-level
> v1 retirement are documented in the [F07 runbook](bk-019-f07-operations-runbook.md).
> Earlier statements that v1 remains routed describe the earlier revision.


F06 does not authorize deployment, publication, privacy-profile configuration or
release-gate activation. Nothing in this runbook has been executed in production.
D01–D09 are approved product decisions, not F08 residual-risk/release acceptance.

## D03 investigation and required evidence

Classification: **EXTERNAL_CONSUMER_STATUS_UNKNOWN**.

Read-only inspection found BK-016 models/routes/services, integration instructions,
credential issue/revoke timestamps, active status and session lifetime metadata.
The configured local development DB was verified as loopback before connecting,
using a read-only PostgreSQL transaction and a 3-second connection timeout. Counts:
Integration **0**, IntegrationCredential **0**, IntegrationSession **0**. No secrets,
hashes, tokens, identities, Message contents or private session metadata were read
or exported. Empty lifecycle tables imply no local issued credentials or sessions,
not no production dependency. Test/demo fixture integrations are synthetic evidence.

There are no accessible operational deployment manifests, authoritative production
consumer registers, gateway traffic aggregates, client ID storage inventories or
owner attestations in the repository. Source references/integration documentation
prove implementation and instructions exist, not use. No production connection
was attempted. No operational credential was issued, rotated or revoked.

An authorized operator must provide a dated, non-sensitive evidence summary:

1. Identify each deployed environment and accountable operator/institution contact.
   Distinguish demo/test configuration from institution-operated integrations.
2. With already approved access, obtain aggregate registered/active Integration
   counts and issued/active/revoked credential counts and lifecycle ranges.
   Do not disclose key material, hashes, tokens, external identities or content.
3. Obtain aggregate session issuance/expiry/revocation ranges. Session creation
   alone does not prove real message traffic or an active consumer dependency.
4. Examine existing route/status/time-bucket monitoring aggregates, without request
   bodies/headers/tokens, to confirm actual external traffic and last use.
5. Ask the accountable consumer owner whether clients store integer Conversation
   and Message IDs, maintain old URLs, replay history or depend on current schemas.
   Record contract/version, migration contact and rollout constraints.
6. Classify evidence explicitly: implementation / configured / credential issued /
   session created / real traffic / active dependency. A zero count in a development
   DB does not satisfy the production inventory.
7. If authoritative evidence establishes no consumers, approve direct UUID cutover
   and remove/disable legacy integer routes before affected production release.
   If active dependencies exist, approve v2 migration, responsible operator and an
   **actual sunset date** before rollout. Owner/date are currently **pending**.
   If status stays unknown, affected cutover and full D10 closure remain blocked.

Do not onboard new consumers to legacy v1. No unbounded legacy path may be described
as D10 remediation. v2 and v1 share sessions/services; a session is not tied to a
contract version. F06 preserves current compatibility pending the operational choice.

## Database expand / backfill / contract

Current predecessor: conversations `0014_immutable_mark_category`.

- `0015_public_uuid_expand` atomically adds nullable unique UUID columns and then
  installs Python `uuid.uuid4` and PostgreSQL `gen_random_uuid()` defaults. Existing
  rows remain null at this stage; old application INSERTs omitting the new columns
  obtain fresh UUIDv4 from the DB after commit. The unique constraint is present
  before backfill/concurrent writes. No shared migration-time default is used.
- `0016_public_uuid_backfill` commits batches of at most 1,000 rows using a fresh
  `gen_random_uuid()` per selected row, conditional on `public_id IS NULL` and row
  locks. Assigned UUIDs are never replaced. A collision raises the authoritative
  uniqueness violation; no overwrite/retry/fallback to a PK occurs. Interrupted
  batches roll back; earlier committed batches survive. Re-running resumes nulls.
- `0017_public_uuid_contract` atomically applies non-null, validates UUIDv4 checks
  against existing data, and installs DB immutability guards. A failed final step
  rolls back this migration and must be investigated before application cutover.
  Constraint/index and NOT NULL locking/capacity must be planned by the DBA.

PK/FK values, Widget/Integration sessions, Feedback, histories, snapshots, derived
marks, retention scopes and privacy ledger are not rewritten. No protected metric
is recomputed, release redrawn, reservation removed or budget reset/refunded.
Application code must not switch to public UUID reads before all rows are backfilled
and the final schema is verified. Transitional nulls are not an approved public
contract. Fence cutover on successful migration; monitor writer errors without
logging private content or public/internal identifier mappings.

Preflight a production-sized clone, DB backups/recovery, lock timeouts, disk/index
capacity, default/function availability, deployment credentials and writer inventory.
Old writers that explicitly insert NULL (rather than omitting the field) must be
stopped/upgraded before final non-null enforcement. DB constraints fail closed.
Production backfill execution, lock/performance approval and DB-role governance
belong to F07. F06 exercised disposable PostgreSQL 18.6 / pgvector 0.8.7 only.

Postflight verify distinct UUIDv4/non-null counts equal row counts, PK/FK and session
linkage, immutable historical public UUIDs and real application flows. Do not print
or export an identifier mapping. Verify no pending null rows or duplicate UUIDs.
Validate OpenAPI, tests and protected-ledger invariants before affected cutover.

## Coordinated API / client cutover

Chat uses existing routes and field name `id`, now UUIDv4; integer URLs no longer
resolve. Widget Message IDs change likewise; opaque session tokens are preserved.
BK-016 v2 is `/api/v2/integration/…`; unversioned `/api/integration/…` is legacy and
remains an **open D10 channel** until removal/disablement. Administrative Integration
configuration/credential routes retain their existing IDs. No PK-to-UUID resolver
or global conversion endpoint exists. Consumer migration cannot assume one.

Deploy versioned static entries and their complete `?v=f06` module dependency graph
with the completed backend migration/contract. Chat and Widget HTML are noncacheable.
Purge/expire prior static modules at the CDN/browser boundary, force a fresh page
load, and smoke test old valid Widget sessions, Chat UUID browser history and new
turn/Feedback operations. Stale integer clients must receive safe unavailability,
never an automatic integer-contract fallback. Keep private cached payloads private.
Cache coordination/monitoring/deployment scheduling belong to F07.

For legacy clients storing integers, define a controlled consumer-specific migration
plan with the authorized operator. Do not introduce a public resolver as a shortcut.
Do not silently destroy histories or claim the unknown consumer inventory is empty.

## Recovery / rollback

Returning to integer public IDs reopens D10. No automatic contract downgrade is
safe. Migration `0017` rejects reversal when Conversation/Message rows exist;
empty disposable schemas may be dismantled for test setup. Historical migration
regressions explicitly bypass this guard only in test schema-owner fixtures.
The F06 rollback regression does **not** bypass it. No application setting provides
a bypass. Production recovery needs a reviewed operational plan that preserves
assigned public UUIDs and avoids republishing integer identifiers. Prefer forward
repair. A backfill failure is not permission to remove UUIDs or reset Analytics.

## F08 unresolved privacy/release assessment

Conversation-level adjacency is not person-level contribution bounding; k
Conversations weaken the person-level interpretation. Exact Feedback comments,
timestamps and counts remain institution-authorized and outside DP. `last_login`
and approved secondary sequential IDs remain visible on authorized surfaces.
Legacy BK-016 still exposes global Conversation/Message sequences. These are
residual risks for independent F08 assessment, not accepted here. All sensitive
publication/capture gates and production profiles must remain as currently closed.
