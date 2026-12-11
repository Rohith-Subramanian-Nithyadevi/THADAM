#!/bin/sh
# Creates the database roles and the database (docs/DATABASE_DESIGN.md §11). Safe to run again.
# Runs automatically once, when the database volume is first created (postgres image init hook),
# and from scripts/start.ps1 on every start, so an existing volume also gets roles added later.
#   thadam_owner    - owns the database; used only by migrations (the `migrate` service)
#   thadam_app      - runtime role for api and worker; only the rights each migration grants
#   thadam_readonly - no login; read-only group role for audit and government views
# Passwords of existing roles are never changed here.
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v owner_pw="$THADAM_OWNER_DB_PASSWORD" -v app_pw="$THADAM_APP_DB_PASSWORD" <<'SQL'
SELECT format('CREATE ROLE thadam_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', :'owner_pw')
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'thadam_owner') \gexec
SELECT format('CREATE ROLE thadam_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', :'app_pw')
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'thadam_app') \gexec
SELECT 'CREATE ROLE thadam_readonly NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE'
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'thadam_readonly') \gexec
SELECT 'CREATE DATABASE thadam OWNER thadam_owner ENCODING ''UTF8'' TEMPLATE template0'
 WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'thadam') \gexec
REVOKE ALL ON DATABASE thadam FROM PUBLIC;
GRANT CONNECT ON DATABASE thadam TO thadam_app;
SQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname thadam <<'SQL'
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
SQL
