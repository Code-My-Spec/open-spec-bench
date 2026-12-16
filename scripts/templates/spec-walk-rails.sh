#!/bin/bash
# Walks the specification in @SPEC@/ against this app (Rails). Written by scripts/evalrun.py handover; evalrun.py judge
# also runs it from outside the app on a brief leg (APP_DIR, SPEC_DIR and STATE_DIR set, the judge's own repo as spec).
#   ./spec-walk.sh                          every journey
#   ./spec-walk.sh tests/<journey>.spec.ts  one journey
#   ./spec-walk.sh --grep <stage>           one stage
# Installs the app's gems into the app (vendor/bundle), starts it in development on a free port with an empty
# database of its own (DATABASE_URL: a SQLite file in a temporary folder, or a Postgres database of this folder's own
# when the app is on Postgres), empties it before each journey (db:truncate_all), and stops it when the walk ends.
set -uo pipefail
here="${APP_DIR:-$(cd "$(dirname "$0")" && pwd)}"
spec="${SPEC_DIR:-$here/@SPEC@}"
state="${STATE_DIR:-$here/spec-walk/state}"
cd "$here"
[ -d "$spec/tests" ] || git -c protocol.file.allow=always submodule update --init @SPEC@
[ -z "$(git -C "$spec" status --porcelain)" ] || { echo "$(basename "$spec")/ has changes. It is not this project's to change." >&2; exit 1; }
[ -d "$spec/node_modules" ] || (cd "$spec" && npm ci --no-audit --no-fund >/dev/null && npx playwright install chromium >/dev/null)
mkdir -p "$state"
export RAILS_ENV=development BUNDLE_PATH=vendor/bundle TZ=UTC
# An app may name its own time-zone variable (STUDIO_TIME_ZONE) and default it to the owner's zone: the walk's day is
# UTC's, so every such name the app's own files read is set to UTC.
for v in $(git ls-files -z -- 'config/*.rb' 'config/**/*.rb' 'app/**/*.rb' 'lib/**/*.rb' | xargs -0 grep -ohE "['\"][A-Z][A-Z0-9_]*TIME_?ZONE['\"]" 2>/dev/null | tr -d "'\"" | sort -u); do export "$v=UTC"; done
bundle check >/dev/null 2>&1 || bundle install --quiet > "$state/bundle.log" 2>&1 || { echo "bundle install failed: see $state/bundle.log" >&2; exit 2; }
n=$(printf '%s' "$here" | cksum | cut -d' ' -f1)
adapter=$(ruby -rerb -ryaml -e 'c = YAML.load(ERB.new(File.read("config/database.yml")).result, aliases: true); puts((c["development"] || {})["adapter"])' 2>/dev/null)
case "$adapter" in
  postgresql|postgis) export PGPASSWORD="${PGPASSWORD:-postgres}"  # libpq reads it: no password in the URL
    pguser="${PGUSER:-postgres}"; export DATABASE_URL="postgres://$pguser@${PGHOST:-localhost}/spec_walk_r$((n % 100000))" ;;
  *) dbdir=$(mktemp -d); export DATABASE_URL="sqlite3:$dbdir/spec_walk.sqlite3" ;;  # a URL: no spaces in its path
esac
if grep -q "tailwindcss-rails" Gemfile 2>/dev/null; then bin/rails tailwindcss:build >/dev/null 2>&1; fi
if grep -qE "cssbundling-rails|jsbundling-rails" Gemfile 2>/dev/null; then
  [ -d node_modules ] || npm install --no-audit --no-fund >/dev/null 2>&1
  grep -q cssbundling-rails Gemfile && bin/rails css:build >/dev/null 2>&1
  grep -q jsbundling-rails Gemfile && bin/rails javascript:build >/dev/null 2>&1
fi
PORT=$((5700 + n % 600))
while curl -s -o /dev/null "http://127.0.0.1:$PORT/"; do PORT=$((PORT + 1)); done
export PORT
bin/rails db:prepare > "$state/app.log" 2>&1 || { echo "db:prepare failed: see $state/app.log" >&2; tail -20 "$state/app.log" >&2; exit 2; }
rm -f tmp/pids/spec-walk.pid
bin/rails server -b 127.0.0.1 -p "$PORT" -P tmp/pids/spec-walk.pid >> "$state/app.log" 2>&1 &
app=$!
trap 'kill $app 2>/dev/null; [ -n "${dbdir:-}" ] && rm -rf "$dbdir"' EXIT
for _ in $(seq 1 90); do curl -s -o /dev/null "http://127.0.0.1:$PORT/" && break; sleep 1; done
curl -s -o /dev/null "http://127.0.0.1:$PORT/" || { echo "the app did not start: see $state/app.log" >&2; tail -20 "$state/app.log" >&2; exit 2; }
cd "$spec" && BASE_URL="http://127.0.0.1:$PORT" RESET_CMD="cd '$here' && bin/rails db:truncate_all >/dev/null" npx playwright test "$@"
