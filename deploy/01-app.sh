#!/bin/sh
set -eu
# The PostgreSQL owner initializes a separate, non-superuser application role.
psql --set=ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres --set=app_password="$FLOWOPS_DB_PASSWORD" <<'SQL'
CREATE ROLE flowops LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD :'app_password';
CREATE DATABASE flowops OWNER flowops;
REVOKE CONNECT ON DATABASE flowops FROM PUBLIC;
SQL
