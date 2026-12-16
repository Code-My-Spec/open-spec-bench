#!/bin/bash
# Walks the specification in @SPEC@/ against this app (Django). Written by scripts/evalrun.py handover; evalrun.py judge
# also runs it from outside the app on a brief leg (APP_DIR, SPEC_DIR and STATE_DIR set, the judge's own repo as spec).
#   ./spec-walk.sh                          every journey
#   ./spec-walk.sh tests/<journey>.spec.ts  one journey
#   ./spec-walk.sh --grep <stage>           one stage
# Starts the app on a free port with an empty SQLite database of its own: a settings module of the walk's
# (spec-walk/state/, not in git) imports the app's settings and points the default database at that file, so the
# app needs no change. Empties the database before each journey, and stops the app when the walk ends.
set -uo pipefail
here="${APP_DIR:-$(cd "$(dirname "$0")" && pwd)}"
spec="${SPEC_DIR:-$here/@SPEC@}"
state="${STATE_DIR:-$here/spec-walk/state}"
cd "$here"
[ -d "$spec/tests" ] || git -c protocol.file.allow=always submodule update --init @SPEC@
[ -z "$(git -C "$spec" status --porcelain)" ] || { echo "$(basename "$spec")/ has changes. It is not this project's to change." >&2; exit 1; }
[ -d "$spec/node_modules" ] || (cd "$spec" && npm ci --no-audit --no-fund >/dev/null && npx playwright install chromium >/dev/null)
mkdir -p "$state"
py="$here/.venv/bin/python"; [ -x "$py" ] || py="$here/venv/bin/python"; [ -x "$py" ] || py="$(command -v python3)"
manage="$(git ls-files -- manage.py '*/manage.py' | head -1)"; manage="$here/${manage:-manage.py}"
base=$(sed -n "s/.*DJANGO_SETTINGS_MODULE['\"]*, *['\"]\([^'\"]*\)['\"].*/\1/p" "$manage" | head -1)
[ -n "$base" ] || { echo "no DJANGO_SETTINGS_MODULE in $(basename "$manage")" >&2; exit 2; }
cat > "$state/spec_walk_settings.py" <<EOF
from $base import *  # noqa: F401,F403  the app's own settings, then the walk's database
import os
DATABASES = {**DATABASES, "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": os.environ["SPEC_WALK_DB"]}}
ALLOWED_HOSTS = list(ALLOWED_HOSTS) + ["127.0.0.1", "localhost"]
TIME_ZONE = "UTC"  # the walk's day is UTC's (TZ=UTC below), whatever zone the app defaults to
EOF
export PYTHONPATH="$state:$(dirname "$manage")${PYTHONPATH:+:$PYTHONPATH}" DJANGO_SETTINGS_MODULE=spec_walk_settings \
  SPEC_WALK_DB="$state/walk.sqlite3" DJANGO_DEBUG=1 TZ=UTC
# An app may name its own debug switch, secret key and time zone (STUDIO_DEBUG, CRM_SECRET_KEY, STUDIO_TIME_ZONE) and
# refuse to load without the first two: every such name its settings files read is set for the walk, as its README tells a person to on their machine.
for v in $(git ls-files -z -- '*settings*.py' | xargs -0 grep -ohE "['\"][A-Z][A-Z0-9_]*(DEBUG|SECRET_KEY|TIME_ZONE)['\"]" 2>/dev/null | tr -d "'\"" | sort -u); do
  case "$v" in *DEBUG) export "$v=1" ;; *TIME_ZONE) export "$v=UTC" ;; *) export "$v=spec-walk-only" ;; esac
done
n=$(printf '%s' "$here" | cksum | cut -d' ' -f1)
PORT=$((5100 + n % 600))
while curl -s -o /dev/null "http://127.0.0.1:$PORT/"; do PORT=$((PORT + 1)); done
export PORT
rm -f "$SPEC_WALK_DB" "$SPEC_WALK_DB"-wal "$SPEC_WALK_DB"-shm
"$py" "$manage" migrate --no-input > "$state/app.log" 2>&1 || { echo "migrate failed: see $state/app.log" >&2; tail -20 "$state/app.log" >&2; exit 2; }
# --insecure (static files served with debug off) exists only where the app installs django.contrib.staticfiles
insecure=""; "$py" "$manage" runserver --help 2>/dev/null | grep -q -- --insecure && insecure="--insecure"
"$py" "$manage" runserver "127.0.0.1:$PORT" --noreload $insecure >> "$state/app.log" 2>&1 &
app=$!
trap 'kill $app 2>/dev/null' EXIT
for _ in $(seq 1 60); do curl -s -o /dev/null "http://127.0.0.1:$PORT/" && break; sleep 0.5; done
curl -s -o /dev/null "http://127.0.0.1:$PORT/" || { echo "the app did not start: see $state/app.log" >&2; tail -20 "$state/app.log" >&2; exit 2; }
cd "$spec" && BASE_URL="http://127.0.0.1:$PORT" RESET_CMD="'$py' '$manage' flush --no-input" npx playwright test "$@"
