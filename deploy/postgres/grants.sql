-- Run through psql as clarus_owner. Set verify_only to check without changing ACLs.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path = pg_catalog;

DO $$
BEGIN
    IF session_user <> 'clarus_owner' OR current_user <> 'clarus_owner'
       OR current_database() <> 'clarus_local' THEN
        RAISE EXCEPTION 'Grant policy requires a clarus_owner session in clarus_local';
    END IF;
    IF EXISTS (SELECT FROM pg_roles WHERE rolname IN ('clarus_owner', 'clarus_app')
               AND (NOT rolcanlogin OR rolinherit OR rolsuper OR rolcreatedb
                    OR rolcreaterole OR rolreplication OR rolbypassrls))
       OR EXISTS (SELECT FROM pg_auth_members
                  WHERE member IN ('clarus_app'::regrole, 'clarus_owner'::regrole)) THEN
        RAISE EXCEPTION 'Clarus role attributes or memberships have drifted';
    END IF;
    IF (SELECT datdba <> 'clarus_owner'::regrole FROM pg_database WHERE datname = current_database())
       OR (SELECT nspowner <> 'clarus_owner'::regrole FROM pg_namespace WHERE nspname = 'public')
       OR NOT EXISTS (SELECT FROM pg_extension WHERE extname = 'vector'
                      AND extnamespace = 'public'::regnamespace
                      AND (extowner = 'clarus_admin'::regrole OR extowner IN (
                          SELECT oid FROM pg_roles WHERE rolname = 'clarus_local' AND NOT rolcanlogin))) THEN
        RAISE EXCEPTION 'Database, schema or vector ownership drift';
    END IF;
    IF NOT has_database_privilege('clarus_app', current_database(), 'CONNECT')
       OR has_database_privilege('clarus_app', current_database(), 'CREATE,TEMPORARY,CONNECT WITH GRANT OPTION')
       OR EXISTS (SELECT FROM pg_database WHERE datallowconn AND datname <> current_database()
                  AND has_database_privilege('clarus_app', oid, 'CONNECT'))
       OR NOT has_schema_privilege('clarus_app', 'public', 'USAGE')
       OR has_schema_privilege('clarus_app', 'public', 'CREATE,USAGE WITH GRANT OPTION')
       OR EXISTS (SELECT FROM pg_namespace WHERE nspname NOT IN ('public', 'information_schema')
                  AND left(nspname, 3) <> 'pg_'
                  AND has_schema_privilege('clarus_app', oid, 'USAGE,CREATE'))
       OR has_parameter_privilege('clarus_app', 'session_replication_role', 'SET') THEN
        RAISE EXCEPTION 'Runtime database, schema or parameter privileges have drifted';
    END IF;
END
$$;

CREATE TEMP VIEW domain_relations AS
SELECT c.oid, c.relname, c.relkind, c.relowner
FROM pg_class c
WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S', 'i', 'I')
  AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.classid = 'pg_class'::regclass
                  AND d.objid = c.oid AND d.deptype = 'e');

CREATE TEMP VIEW domain_routines AS
SELECT p.oid, p.proowner, p.prorettype, p.prosecdef
FROM pg_proc p
WHERE p.pronamespace = 'public'::regnamespace
  AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.classid = 'pg_proc'::regclass
                  AND d.objid = p.oid AND d.deptype = 'e');

DO $$
DECLARE drift text;
BEGIN
    SELECT string_agg(object_name, ', ' ORDER BY object_name) INTO drift
    FROM (
        SELECT relname::text AS object_name FROM pg_temp.domain_relations WHERE relowner <> 'clarus_owner'::regrole
        UNION ALL
        SELECT oid::regprocedure::text FROM pg_temp.domain_routines WHERE proowner <> 'clarus_owner'::regrole
        UNION ALL
        -- Table row types and generated arrays follow their owning object.
        SELECT t.typname FROM pg_type t
        WHERE t.typnamespace = 'public'::regnamespace AND t.typrelid = 0 AND t.typelem = 0
          AND t.typowner <> 'clarus_owner'::regrole
          AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.classid = 'pg_type'::regclass
                          AND d.objid = t.oid AND d.deptype = 'e')
    ) unexpected;
    IF drift IS NOT NULL THEN
        RAISE EXCEPTION 'Domain ownership drift: %', drift;
    END IF;
END
$$;

-- The table allowlist is shared by the apply and verify paths.
CREATE TEMP TABLE table_policy (
    relname name PRIMARY KEY,
    privileges text[] NOT NULL,
    update_columns name[] NOT NULL DEFAULT '{}'
);
INSERT INTO pg_temp.table_policy (relname, privileges) VALUES
    ('accounts_user',                           '{SELECT,INSERT,UPDATE,DELETE}'),
    ('accounts_user_groups',                    '{SELECT,INSERT,DELETE}'),
    ('accounts_user_user_permissions',          '{SELECT,INSERT,DELETE}'),
    ('assistants_assistant',                    '{SELECT,INSERT,UPDATE,DELETE}'),
    ('auth_group',                              '{SELECT,INSERT,UPDATE,DELETE}'),
    ('auth_group_permissions',                  '{SELECT,INSERT,DELETE}'),
    ('auth_permission',                         '{SELECT}'),
    ('authtoken_token',                         '{SELECT,INSERT,DELETE}'),
    ('conversations_feedback',                  '{SELECT,INSERT,UPDATE}'),
    ('conversations_knowledgegapcaptureepoch',  '{SELECT}'),
    ('conversations_knowledgegapcoveragefailure','{SELECT,INSERT}'),
    ('conversations_knowledgegapmark',          '{SELECT,INSERT,DELETE}'),
    ('conversations_message',                   '{SELECT,INSERT}'),
    ('conversations_widgetsession',             '{SELECT,INSERT}'),
    ('django_admin_log',                        '{SELECT,INSERT,DELETE}'),
    ('django_content_type',                     '{SELECT}'),
    ('django_migrations',                       '{SELECT}'),
    ('django_session',                          '{SELECT,INSERT,UPDATE,DELETE}'),
    ('documents_chunk',                         '{SELECT,INSERT,DELETE}'),
    ('documents_document',                      '{SELECT,INSERT,UPDATE,DELETE}'),
    ('documents_documentfile',                  '{SELECT,INSERT,DELETE}'),
    ('documents_storagecleanup',                '{SELECT,INSERT,UPDATE,DELETE}'),
    ('institutions_analyticscohortrelease',     '{SELECT,INSERT}'),
    ('institutions_analyticsmonthlypublication','{SELECT}'),
    ('institutions_analyticsprivacyrelease',    '{SELECT}'),
    ('institutions_institution',                '{SELECT,INSERT,UPDATE}');
INSERT INTO pg_temp.table_policy VALUES
    ('conversations_conversation', '{SELECT,INSERT}', '{updated_at}'),
    ('conversations_knowledgegapcaptureinterval', '{SELECT,INSERT}', '{ended_at,certified,retention_checked_at}'),
    ('conversations_knowledgegapretentionscope', '{SELECT,INSERT}', '{deadline,prepared_at}'),
    ('institutions_analyticscohortsnapshot', '{SELECT,INSERT}', '{published_at}'),
    ('integrations_integration', '{SELECT,INSERT}', '{name,is_active,allowed_origins,updated_at}'),
    ('integrations_integrationcredential', '{SELECT,INSERT}', '{revoked_at}'),
    ('integrations_integrationsession', '{SELECT,INSERT}', '{revoked_at}');

-- SERIAL defaults call nextval as the inserter. IDENTITY needs no sequence ACL.
CREATE TEMP VIEW sequence_policy AS
SELECT s.oid, s.relname
FROM pg_temp.domain_relations s
JOIN pg_depend d ON d.classid = 'pg_class'::regclass AND d.objid = s.oid
                AND d.refclassid = 'pg_class'::regclass AND d.deptype = 'a'
JOIN pg_temp.domain_relations t ON t.oid = d.refobjid
JOIN pg_temp.table_policy p ON p.relname = t.relname AND 'INSERT' = ANY(p.privileges)
JOIN pg_attrdef a ON a.adrelid = t.oid AND a.adnum = d.refobjsubid
JOIN pg_depend def ON def.classid = 'pg_attrdef'::regclass AND def.objid = a.oid
                  AND def.refclassid = 'pg_class'::regclass AND def.refobjid = s.oid
WHERE s.relkind = 'S';

DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_temp.table_policy p WHERE NOT EXISTS (
        SELECT FROM pg_temp.domain_relations r WHERE r.relname = p.relname AND r.relkind IN ('r', 'p')
    )) THEN
        RAISE EXCEPTION 'A table from the grant policy is missing; apply migrations first';
    END IF;
END
$$;

CREATE FUNCTION pg_temp.check_domain_acl() RETURNS void LANGUAGE plpgsql AS $$
DECLARE drift text;
BEGIN
    SELECT string_agg(DISTINCT r.relname::text, ', ' ORDER BY r.relname::text) INTO drift
    FROM pg_temp.domain_relations r
    LEFT JOIN pg_temp.table_policy p USING (relname)
    CROSS JOIN unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER', 'MAINTAIN']) privilege
    WHERE CASE WHEN r.relkind IN ('r', 'p', 'v', 'm', 'f') THEN
        has_table_privilege('clarus_app', r.oid, privilege) <> coalesce(privilege = ANY(p.privileges), false)
        OR has_table_privilege('clarus_app', r.oid, privilege || ' WITH GRANT OPTION')
    ELSE false END;
    IF drift IS NOT NULL THEN
        RAISE EXCEPTION 'Table grant drift: %', drift;
    END IF;

    SELECT string_agg(DISTINCT r.relname::text, ', ' ORDER BY r.relname::text) INTO drift
    FROM pg_temp.domain_relations r
    JOIN pg_attribute a ON a.attrelid = r.oid AND a.attnum > 0 AND NOT a.attisdropped
    LEFT JOIN pg_temp.table_policy p USING (relname)
    CROSS JOIN unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'REFERENCES']) privilege
    WHERE CASE WHEN r.relkind IN ('r', 'p', 'v', 'm', 'f') THEN
        has_column_privilege('clarus_app', r.oid, a.attnum, privilege)
        <> coalesce(privilege = ANY(p.privileges) OR (privilege = 'UPDATE' AND a.attname = ANY(p.update_columns)), false)
        OR has_column_privilege('clarus_app', r.oid, a.attnum, privilege || ' WITH GRANT OPTION')
    ELSE false END;
    IF drift IS NOT NULL THEN
        RAISE EXCEPTION 'Column grant drift: %', drift;
    END IF;

    IF EXISTS (
        SELECT FROM pg_temp.domain_relations r LEFT JOIN pg_temp.sequence_policy p USING (oid)
        WHERE CASE WHEN r.relkind = 'S' THEN
            has_sequence_privilege('clarus_app', r.oid, 'USAGE') <> (p.oid IS NOT NULL)
            OR has_sequence_privilege('clarus_app', r.oid, 'SELECT,UPDATE,USAGE WITH GRANT OPTION')
        ELSE false END
    ) OR EXISTS (
        SELECT FROM pg_temp.domain_routines
        WHERE (prorettype = 'trigger'::regtype OR prosecdef)
          AND has_function_privilege('clarus_app', oid, 'EXECUTE')
    ) THEN
        RAISE EXCEPTION 'Domain sequence or protected routine grant drift';
    END IF;

    IF EXISTS (
        SELECT FROM (VALUES ('r'::"char"), ('S'::"char"), ('f'::"char")) kinds(kind)
        LEFT JOIN pg_default_acl a ON a.defaclobjtype = kind AND a.defaclrole = 'clarus_owner'::regrole
                                 AND a.defaclnamespace = 0
        CROSS JOIN LATERAL aclexplode(coalesce(a.defaclacl, acldefault(
            CASE WHEN kind = 'S' THEN 's'::"char" ELSE kind END, 'clarus_owner'::regrole))) acl
        WHERE acl.grantee IN (0, 'clarus_app'::regrole)
    ) OR EXISTS (
        SELECT FROM pg_default_acl a CROSS JOIN LATERAL aclexplode(a.defaclacl) acl
        WHERE a.defaclrole = 'clarus_owner'::regrole AND a.defaclnamespace = 'public'::regnamespace
          AND a.defaclobjtype IN ('r', 'S', 'f') AND acl.grantee IN (0, 'clarus_app'::regrole)
    ) THEN
        RAISE EXCEPTION 'Default privilege drift for clarus_owner';
    END IF;
END
$$;

\if :{?verify_only}
\else
    -- Same effective checks on both sides of reconciliation. An empty
    -- installation has no runtime ACL on any domain table or sequence.
    DO $$
    BEGIN
        PERFORM pg_temp.check_domain_acl();
        RAISE NOTICE 'Grant preflight consistent';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM LIKE 'Table grant drift:%'
           AND NOT EXISTS (
               SELECT FROM pg_class c JOIN pg_temp.domain_relations r ON r.oid=c.oid
               WHERE c.relacl IS NOT NULL
           ) AND NOT EXISTS (
            SELECT FROM pg_temp.domain_relations r
            WHERE CASE WHEN relkind = 'S' THEN has_sequence_privilege('clarus_app', oid, 'SELECT,UPDATE,USAGE')
                WHEN relkind IN ('r','p','m','v','f') THEN
                has_table_privilege('clarus_app', oid, 'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
                OR has_any_column_privilege('clarus_app', oid, 'SELECT,INSERT,UPDATE,REFERENCES')
                ELSE false END
        ) THEN
            RAISE NOTICE 'Initial grant application (pristine relation ACLs): %', SQLERRM;
        ELSE
            RAISE WARNING 'Grant drift before correction: %', SQLERRM;
        END IF;
    END
    $$;
    \ir defaults.sql

    SELECT format('REVOKE SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER, MAINTAIN ON TABLE public.%I FROM PUBLIC, clarus_app CASCADE', relname)
    FROM pg_temp.domain_relations WHERE relkind IN ('r', 'p', 'v', 'm', 'f') \gexec
    SELECT DISTINCT format('REVOKE SELECT (%1$I), INSERT (%1$I), UPDATE (%1$I), REFERENCES (%1$I) ON public.%2$I FROM PUBLIC, clarus_app CASCADE',
                           a.attname, r.relname)
    FROM pg_attribute a JOIN pg_temp.domain_relations r ON r.oid = a.attrelid
    CROSS JOIN LATERAL aclexplode(a.attacl) acl
    WHERE a.attnum > 0 AND NOT a.attisdropped AND acl.grantee IN (0, 'clarus_app'::regrole) \gexec

    SELECT format('GRANT %s ON TABLE public.%I TO clarus_app', array_to_string(privileges, ', '), relname)
    FROM pg_temp.table_policy \gexec
    SELECT format('GRANT UPDATE (%s) ON TABLE public.%I TO clarus_app', string_agg(quote_ident(col), ', '), relname)
    FROM pg_temp.table_policy CROSS JOIN LATERAL unnest(update_columns) col GROUP BY relname \gexec

    SELECT format('REVOKE SELECT, UPDATE, USAGE ON SEQUENCE public.%I FROM PUBLIC, clarus_app CASCADE', relname)
    FROM pg_temp.domain_relations WHERE relkind = 'S' \gexec
    SELECT format('GRANT USAGE ON SEQUENCE public.%I TO clarus_app', relname)
    FROM pg_temp.sequence_policy \gexec

    -- Existing trigger routines are never called directly by the application.
    SELECT format('REVOKE EXECUTE ON FUNCTION %s FROM PUBLIC, clarus_app CASCADE', oid::regprocedure)
    FROM pg_temp.domain_routines WHERE prorettype = 'trigger'::regtype \gexec
\endif

SELECT pg_temp.check_domain_acl();
COMMIT;
\echo PostgreSQL Clarus ownership and grants verified
