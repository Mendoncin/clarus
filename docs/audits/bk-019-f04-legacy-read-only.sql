-- DO NOT EXECUTE against production without explicit audit authorization.
-- Run BEFORE any F04 production migration/activation. Export only internal
-- release metadata and aggregates below; never Message content or payloads.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT current_database(), current_user, version();
SELECT rolname, rolsuper, rolreplication, rolcreaterole
FROM pg_roles WHERE rolname=current_user;
SELECT to_regclass('institutions_analyticsmonthlypublication') AS v1_snapshots,
       to_regclass('institutions_analyticsprivacyrelease') AS v1_ledger;
-- Stop and record schema availability if either relation above is absent.
SELECT legacy, count(*) AS releases, min(month) AS first_month, max(month) AS last_month
FROM institutions_analyticsprivacyrelease GROUP BY legacy;
SELECT definitions_version, count(*) AS snapshots, min(month), max(month)
FROM institutions_analyticsmonthlypublication GROUP BY definitions_version;
-- These parameters describe historical evidence. Never substitute settings.
SELECT institution_id, month, legacy, charge_ratio, profile_digest, profile
FROM institutions_analyticsprivacyrelease ORDER BY institution_id, month;
-- Snapshot without ledger = unmeasured historical disclosure, NOT zero cost.
SELECT p.institution_id, p.month, count(*) AS unmatched_snapshots
FROM institutions_analyticsmonthlypublication p
LEFT JOIN institutions_analyticsprivacyrelease r
  ON r.institution_id=p.institution_id AND r.month=p.month
WHERE r.id IS NULL GROUP BY p.institution_id,p.month;
-- Ledger without snapshot is a spent tombstone; never refund or delete it.
SELECT r.institution_id, r.month, r.legacy, r.charge_ratio
FROM institutions_analyticsprivacyrelease r
WHERE NOT EXISTS (SELECT 1 FROM institutions_analyticsmonthlypublication p
  WHERE p.institution_id=r.institution_id AND p.month=r.month);
SELECT c.relname, pg_get_userbyid(c.relowner) AS owner,
       pg_has_role(current_user,c.relowner,'USAGE') AS inherits_owner_privileges,
       has_table_privilege(current_user,c.oid,'TRIGGER') AS can_create_triggers,
       has_table_privilege(current_user,c.oid,'TRUNCATE') AS can_truncate
FROM pg_class c WHERE c.oid IN (
  'institutions_analyticsprivacyrelease'::regclass,
  'institutions_analyticsmonthlypublication'::regclass);
COMMIT;
-- Independent review must validate every known profile/charge with the matching
-- historical implementation. Legacy unknown remains unknown. V1 cover is
-- conservatively universal in F04; any v1 history blocks independent v2 draws.
-- No production data was inspected while preparing this procedure.
