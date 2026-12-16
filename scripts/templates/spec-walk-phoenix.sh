#!/bin/bash
# Walks the specification in @SPEC@/ against this copy of the app (Phoenix or Ash, on Postgres or SQLite). Written by
# scripts/evalrun.py handover; evalrun.py judge also runs it from outside the app on a brief leg (APP_DIR and SPEC_DIR
# set, the judge's own repo as spec). Starts the app on a port and a database of this folder's own, runs spec's browser
# tests against it, and stops the app. Arguments go to Playwright:
#   ./spec-walk.sh                          every journey
#   ./spec-walk.sh tests/<journey>.spec.ts  one journey
#   ./spec-walk.sh --grep <stage>           one stage
set -u
# The walk runs in UTC, so an app that counts today in UTC and the walk agree in the evening.
export TZ=UTC
# An app may name its own time-zone variable (STUDIO_TIME_ZONE) and default it to the owner's zone: the walk's day is
# UTC's, so every such name the app's own files read is set to UTC.
for v in $(git ls-files -z -- 'config/*.exs' 'lib/**/*.ex' | xargs -0 grep -ohE "['\"][A-Z][A-Z0-9_]*TIME_?ZONE['\"]" 2>/dev/null | tr -d "'\"" | sort -u); do export "$v=UTC"; done
walk="$(cd "$(dirname "$0")" && pwd)"
here="${APP_DIR:-$walk}"
spec="${SPEC_DIR:-$here/@SPEC@}"
n=$(printf '%s' "$here" | cksum | cut -d' ' -f1)
PORT=$((4200 + n % 700))
while curl -s -o /dev/null "http://127.0.0.1:$PORT/"; do PORT=$((PORT + 1)); done  # a port nobody else serves
export PORT WALK_DB="spec_walk_$((n % 100000))"
# An app on SQLite keeps its walk database in a file outside the app, made anew for each walk.
export WALK_SQLITE="${TMPDIR:-/tmp}/$WALK_DB.sqlite3"
rm -f "$WALK_SQLITE" "$WALK_SQLITE-wal" "$WALK_SQLITE-shm"
cd "$here"
[ -d "$spec/tests" ] || git -c protocol.file.allow=always submodule update --init @SPEC@
[ -z "$(git -C "$spec" status --porcelain)" ] || { echo "$(basename "$spec")/ has changes. It is not this project's to change." >&2; exit 1; }
[ -d "$spec/node_modules" ] || (cd "$spec" && npm ci --no-audit --no-fund >/dev/null && npx playwright install chromium >/dev/null)
mix deps.get >/dev/null && MIX_ENV=dev mix assets.build >/dev/null 2>&1
MIX_ENV=dev elixir -S mix run --no-start --no-halt "$walk/spec-walk/start.exs" > "$walk/spec-walk/app.log" 2>&1 &
app=$!
trap 'kill $app 2>/dev/null' EXIT
for i in $(seq 1 90); do curl -s -o /dev/null "http://127.0.0.1:$PORT/" && break; sleep 2; done
curl -s -o /dev/null "http://127.0.0.1:$PORT/" || { echo "the app did not start: see $walk/spec-walk/app.log" >&2; tail -20 "$walk/spec-walk/app.log" >&2; exit 2; }
cd "$spec" && BASE_URL="http://127.0.0.1:$PORT" RESET_CMD="sh '$walk/spec-walk/reset.sh'" npx playwright test "$@"
