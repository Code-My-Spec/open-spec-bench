#!/bin/sh
# Empties the walk database between journeys: every table but the migrations' own.
if [ -f "${WALK_SQLITE:-}" ]; then
  tables=$(sqlite3 -cmd ".timeout 10000" "$WALK_SQLITE" "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name <> 'schema_migrations';") || exit 1
  { echo "PRAGMA foreign_keys=OFF; BEGIN;"; for t in $tables; do echo "DELETE FROM \"$t\";"; done; echo "COMMIT;"; } | sqlite3 -cmd ".timeout 10000" "$WALK_SQLITE"
  exit $?
fi
PGPASSWORD="${PGPASSWORD:-postgres}" psql -q -h "${PGHOST:-localhost}" -U "${PGUSER:-postgres}" -d "$WALK_DB" -v ON_ERROR_STOP=1 -c "DO \$\$ DECLARE t text; BEGIN SELECT string_agg(quote_ident(tablename), ', ') INTO t FROM pg_tables WHERE schemaname='public' AND tablename <> 'schema_migrations'; IF t IS NOT NULL THEN EXECUTE 'TRUNCATE ' || t || ' CASCADE'; END IF; END \$\$;"
