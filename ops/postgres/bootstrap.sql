\set ON_ERROR_STOP on
BEGIN;
SET LOCAL search_path = pg_catalog;
DO $$
BEGIN
    IF session_user <> 'clarus_admin' OR current_database() <> 'clarus_local'
       OR NOT EXISTS (SELECT FROM pg_stat_ssl WHERE pid=pg_backend_pid() AND ssl)
    THEN RAISE EXCEPTION 'Bootstrap requires administrative TLS session in clarus_local';
    END IF;
END
$$;
SELECT format('CREATE ROLE %I LOGIN NOINHERIT', name)
FROM (VALUES ('clarus_owner'), ('clarus_app')) roles(name)
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname=name) \gexec
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_roles WHERE rolname IN ('clarus_owner','clarus_app')
               AND (NOT rolcanlogin OR rolinherit OR rolsuper OR rolcreatedb
                    OR rolcreaterole OR rolreplication OR rolbypassrls))
       OR EXISTS (SELECT FROM pg_auth_members WHERE member IN ('clarus_owner'::regrole,'clarus_app'::regrole))
    THEN RAISE EXCEPTION 'Unsafe existing Clarus roles'; END IF;
END
$$;
\getenv owner_scram CLARUS_OWNER_SCRAM
\getenv app_scram CLARUS_APP_SCRAM
ALTER ROLE clarus_owner PASSWORD :'owner_scram';
ALTER ROLE clarus_app PASSWORD :'app_scram';
GRANT clarus_owner TO clarus_admin WITH SET TRUE;
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;
ALTER SCHEMA public OWNER TO clarus_owner;
ALTER DATABASE clarus_local OWNER TO clarus_owner;
REVOKE CONNECT, CREATE, TEMPORARY ON DATABASE postgres, template1 FROM PUBLIC;
SET LOCAL ROLE clarus_owner;
REVOKE ALL ON DATABASE clarus_local FROM PUBLIC, clarus_app;
GRANT CONNECT ON DATABASE clarus_local TO clarus_app;
REVOKE ALL ON SCHEMA public FROM PUBLIC, clarus_app;
GRANT USAGE ON SCHEMA public TO clarus_app;
\ir defaults.sql
COMMIT;
