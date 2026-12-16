#!/bin/bash
# The judge's walk for an app that must not hold the spec (the brief leg). Written into the run's walks/ folder by
# scripts/evalrun.py judge, outside the app. The app is already running at $BASE_URL; $RESET_CMD empties its
# database between journeys. Runs the judge suite from its own repo ($SPEC_DIR); arguments go to Playwright.
set -u
[ -n "${SPEC_DIR:-}" ] && [ -n "${BASE_URL:-}" ] && [ -n "${RESET_CMD:-}" ] || { echo "SPEC_DIR, BASE_URL and RESET_CMD are required" >&2; exit 2; }
cd "$SPEC_DIR"
[ -d node_modules ] || { echo "the judge suite has no node_modules: run npm ci in it once" >&2; exit 2; }
export BASE_URL RESET_CMD
npx playwright test "$@"
