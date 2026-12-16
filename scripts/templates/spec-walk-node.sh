#!/bin/bash
# Walks the specification in @SPEC@/ against this app (Node). Written by scripts/evalrun.py handover; evalrun.py judge
# also runs it from outside the app on a brief leg (APP_DIR, SPEC_DIR and STATE_DIR set, the judge's own repo as spec).
#   ./spec-walk.sh                          every journey
#   ./spec-walk.sh tests/<journey>.spec.ts  one journey
#   ./spec-walk.sh --grep <stage>           one stage
# Installs the app's packages, starts it with `npm start` on a free port (PORT) with an empty SQLite file of its own
# in a temporary folder (every *DB_PATH, *DATABASE_PATH, *DB_FILE, *DATABASE_FILE, *SQLITE* and DATABASE_URL name the
# app's own files read is pointed there), and before each journey stops it, empties that folder and starts it again.
set -uo pipefail
here="${APP_DIR:-$(cd "$(dirname "$0")" && pwd)}"
spec="${SPEC_DIR:-$here/@SPEC@}"
state="${STATE_DIR:-$here/spec-walk/state}"
cd "$here"
[ -d "$spec/tests" ] || git -c protocol.file.allow=always submodule update --init @SPEC@
[ -z "$(git -C "$spec" status --porcelain)" ] || { echo "$(basename "$spec")/ has changes. It is not this project's to change." >&2; exit 1; }
[ -d "$spec/node_modules" ] || (cd "$spec" && npm ci --no-audit --no-fund >/dev/null && npx playwright install chromium >/dev/null)
mkdir -p "$state"
[ -d node_modules ] || npm install --no-audit --no-fund > "$state/npm.log" 2>&1 || { echo "npm install failed: see $state/npm.log" >&2; exit 2; }
export TZ=UTC NODE_ENV=development
dbdir=$(mktemp -d)
names=$(git ls-files -z -- '*.js' '*.mjs' '*.cjs' '*.ts' ':(exclude)@SPEC@' | xargs -0 grep -ohE "process\.env\.[A-Z][A-Z0-9_]*" 2>/dev/null | sed 's/process\.env\.//' | sort -u)
for v in $names; do
  case "$v" in
    *TIME_ZONE|*TIMEZONE) export "$v=UTC" ;;
    DATABASE_URL) export "$v=file:$dbdir/walk.sqlite3" ;;
    *DB_PATH|*DATABASE_PATH|*DB_FILE|*DATABASE_FILE|*SQLITE*) export "$v=$dbdir/walk.sqlite3" ;;
  esac
done
n=$(printf '%s' "$here" | cksum | cut -d' ' -f1)
PORT=$((6300 + n % 600))
while curl -s -o /dev/null "http://127.0.0.1:$PORT/"; do PORT=$((PORT + 1)); done
export PORT
cat > "$state/restart.sh" <<SH
#!/bin/bash
[ -f "$state/app.pid" ] && { pkill -P "\$(cat "$state/app.pid")" 2>/dev/null; kill "\$(cat "$state/app.pid")" 2>/dev/null; }
for _ in \$(seq 1 50); do curl -s -o /dev/null "http://127.0.0.1:$PORT/" || break; sleep 0.1; done
rm -rf "$dbdir"/*
cd "$here" && (npm start --silent >> "$state/app.log" 2>&1 & echo \$! > "$state/app.pid")
for _ in \$(seq 1 300); do curl -s -o /dev/null "http://127.0.0.1:$PORT/" && exit 0; sleep 0.1; done
echo "the app did not start: see $state/app.log" >&2; exit 2
SH
chmod +x "$state/restart.sh"
: > "$state/app.log"
trap '[ -f "$state/app.pid" ] && pkill -P "$(cat "$state/app.pid")" 2>/dev/null; kill "$(cat "$state/app.pid" 2>/dev/null)" 2>/dev/null; rm -rf "$dbdir"' EXIT
"$state/restart.sh" || { tail -20 "$state/app.log" >&2; exit 2; }
cd "$spec" && BASE_URL="http://127.0.0.1:$PORT" RESET_CMD="'$state/restart.sh'" npx playwright test "$@"
