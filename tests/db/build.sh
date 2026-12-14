#!/usr/bin/env bash
# Builds a local copy of the CRM database with mock data (10,000 leads) for testing access rules.
# Needs PostgreSQL 16 running locally (e.g. `pg_ctlcluster 16 main start`) and psycopg2 for the tests.
# Usage: bash tests/db/build.sh && sudo -u postgres python3 tests/db/rls_tests.py /tmp/results.json
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
R="$HERE/../../supabase/migrations"
sudo -u postgres psql -qc "drop database if exists crm" -c "create database crm" >/dev/null
P="sudo -u postgres psql -q -v ON_ERROR_STOP=1 -d crm"
$P -f "$HERE/stubs.sql" >/dev/null
# 0005 is skipped: 0006 contains its fix.
for m in 0001_foundation_and_leads 0002_function_permissions 0003_customers_projects 0004_quotations_money \
         0006_dashboard_reports_tasks 0007_fix_insert_visibility 0008_fix_top_five; do
  echo "apply $m"; $P -f "$R/$m.sql" >/dev/null
done
$P -f "$HERE/seed.sql" >/dev/null
$P -f "$HERE/seed2.sql" >/dev/null
echo BUILT
