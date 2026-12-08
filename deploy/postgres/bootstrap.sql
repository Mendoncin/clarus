BEGIN;
SET LOCAL search_path = pg_catalog;
SET LOCAL log_statement = 'none';
SET LOCAL log_min_duration_statement = -1;
SET LOCAL log_min_error_statement = 'panic';

DO $$
BEGIN
    IF current_database() <> 'clarus_local'
       OR current_user NOT IN ('clarus_admin', 'clarus_local')
       OR NOT (SELECT rolsuper FROM pg_roles WHERE rolname = current_user)
       OR inet_client_addr() IS NOT NULL
       OR EXISTS (SELECT FROM pg_database
                  WHERE datname NOT IN ('clarus_local', 'postgres', 'template0', 'template1')) THEN
        RAISE EXCEPTION 'Bootstrap requires the dedicated local Clarus cluster and admin socket';
    END IF;
END
$$;

SELECT current_user = 'clarus_local' AS legacy \gset
\if :legacy
    SELECT 'CREATE ROLE clarus_admin LOGIN SUPERUSER'
    WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'clarus_admin') \gexec
    \getenv admin_password POSTGRES_PASSWORD
    ALTER ROLE clarus_admin LOGIN SUPERUSER PASSWORD :'admin_password';
    \unset admin_password
\endif

SELECT format('CREATE ROLE %I', role_name)
FROM (VALUES ('clarus_owner'), ('clarus_app')) roles(role_name)
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = role_name) \gexec

\getenv owner_password CLARUS_OWNER_PASSWORD
\getenv app_password CLARUS_APP_PASSWORD
ALTER ROLE clarus_owner LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS PASSWORD :'owner_password';
ALTER ROLE clarus_app LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS PASSWORD :'app_password';
\unset owner_password
\unset app_password

DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_auth_members WHERE member IN ('clarus_app'::regrole, 'clarus_owner'::regrole)) THEN
        RAISE EXCEPTION 'Unexpected membership for a Clarus role; review before bootstrapping';
    END IF;
END
$$;

ALTER DATABASE clarus_local OWNER TO clarus_owner;
REVOKE CONNECT, CREATE, TEMPORARY ON DATABASE clarus_local FROM PUBLIC, clarus_app CASCADE;
GRANT CONNECT ON DATABASE clarus_local TO clarus_app;
-- These maintenance databases belong to the disposable/dedicated Compose cluster.
REVOKE CONNECT, CREATE, TEMPORARY ON DATABASE postgres, template0, template1
    FROM PUBLIC, clarus_app, clarus_owner CASCADE;
ALTER SCHEMA public OWNER TO clarus_owner;
REVOKE CREATE, USAGE ON SCHEMA public FROM PUBLIC, clarus_app CASCADE;
GRANT USAGE ON SCHEMA public TO clarus_app;

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;

\if :legacy
    -- Transfer only domain objects in the legacy Compose schema. Indexes, row
    -- types and owned sequences follow their table. Vector stays administrative.
    SELECT format('ALTER TABLE public.%I OWNER TO clarus_owner', c.relname)
    FROM pg_class c
    WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p')
      AND c.relowner = 'clarus_local'::regrole
      AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.classid = 'pg_class'::regclass
                      AND d.objid = c.oid AND d.deptype = 'e') \gexec
    SELECT format('ALTER SEQUENCE public.%I OWNER TO clarus_owner', c.relname)
    FROM pg_class c
    WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'S'
      AND c.relowner = 'clarus_local'::regrole
      AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.classid = 'pg_class'::regclass
                      AND d.objid = c.oid AND d.deptype = 'e') \gexec
    SELECT format('ALTER FUNCTION %s OWNER TO clarus_owner', p.oid::regprocedure)
    FROM pg_proc p
    WHERE p.pronamespace = 'public'::regnamespace AND p.proowner = 'clarus_local'::regrole
      AND p.prorettype = 'trigger'::regtype
      AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.classid = 'pg_proc'::regclass
                      AND d.objid = p.oid AND d.deptype = 'e') \gexec
    ALTER ROLE clarus_local NOLOGIN PASSWORD NULL;
\endif

\ir defaults.sql
COMMIT;
