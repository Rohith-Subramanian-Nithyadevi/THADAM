#!/bin/sh
# Runs once, when the database volume is first created (postgres image init hook).
# Creates the two non-superuser roles from docs/DATABASE_DESIGN.md §11:
#   thadam_owner - owns the database; used only by migrations (F01)
#   thadam_app   - runtime role for api and worker; can connect, nothing more until F01 grants table rights
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v owner_pw="$THADAM_OWNER_DB_PASSWORD" -v app_pw="$THADAM_APP_DB_PASSWORD" <<'SQL'
CREATE ROLE thadam_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'owner_pw';
CREATE ROLE thadam_app   LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'app_pw';
CREATE DATABASE thadam OWNER thadam_owner ENCODING 'UTF8' TEMPLATE template0;
REVOKE ALL ON DATABASE thadam FROM PUBLIC;
GRANT CONNECT ON DATABASE thadam TO thadam_app;
SQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname thadam <<'SQL'
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
SQL
