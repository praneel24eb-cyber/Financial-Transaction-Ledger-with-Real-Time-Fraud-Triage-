#!/bin/sh
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --set=runtime_password="$LEDGER_APP_PASSWORD" <<'SQL'
SELECT format('CREATE ROLE ledger_app_role LOGIN PASSWORD %L', :'runtime_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='ledger_app_role')
\gexec
\i /ledger-permissions.sql
SQL
