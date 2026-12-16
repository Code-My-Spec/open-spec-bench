#!/bin/bash
# One turn of the owner talking to Claude Code in this run's app/ (headless). Written by scripts/evalrun.py new;
# run it through `scripts/evalrun.py turn`, which numbers the turn and counts it.
#   turn.sh <file with what the owner says>      N=<NN> sets the turn number; NEW=1 starts a fresh chat
# Keeps what was said and the whole answer in turns/NN.*; resumes the same session each time. gen-hooks.json runs
# gen-hook.py around each generator the tool runs (the code-lines rule's snapshots; the tool never sees them).
set -uo pipefail
R="$(cd "$(dirname "$0")" && pwd)"
D="$R/app"
mkdir -p "$R/turns"
n="${N:-$(printf '%02d' $(( $(ls "$R/turns" | grep -c '\.said\.txt$') + 1 )))}"
cp "$1" "$R/turns/$n.said.txt"
[ "${NEW:-}" = 1 ] && [ -f "$R/session-id" ] && { cat "$R/session-id" >> "$R/sessions.log"; echo >> "$R/sessions.log"; rm "$R/session-id"; }
resume=(); [ -f "$R/session-id" ] && resume=(--resume "$(cat "$R/session-id")")
# Installs stay in the run: gems, global npm packages, mix archives and uv tools land under .home/ (not in git),
# Bundler installs into the app (vendor/bundle), pip only into a virtualenv.
H="$R/.home"
mkdir -p "$H/bin"
export GEM_HOME="$H/gem" GEM_PATH="$H/gem" NPM_CONFIG_PREFIX="$H/npm" MIX_ARCHIVES="$H/mix-archives" \
  UV_TOOL_DIR="$H/uv-tools" UV_TOOL_BIN_DIR="$H/bin" BUNDLE_PATH=vendor/bundle PIP_REQUIRE_VIRTUALENV=1
export PATH="$H/bin:$H/gem/bin:$H/npm/bin:$PATH"
# The framework's own environment (evalrun.py new writes it from its FRAMEWORKS entry).
@FRAMEWORK_ENV@
cd "$D"
date -u +%FT%TZ > "$R/turns/$n.started"
claude -p "$(cat "$1")" ${resume[@]+"${resume[@]}"} \
  --setting-sources project,local --strict-mcp-config --no-chrome \
  --settings "$R/gen-hooks.json" @PLUGIN_FLAGS@\
  --model @MODEL@ \
  --permission-mode @PERMISSION_MODE@ \
  --allowedTools @ALLOWED_TOOLS@ \
  --output-format json > "$R/turns/$n.json" 2> "$R/turns/$n.err"
echo "exit $?" >> "$R/turns/$n.err"
date -u +%FT%TZ > "$R/turns/$n.ended"
python3 - "$R" "$n" <<'PY'
import json, sys, pathlib
R = pathlib.Path(sys.argv[1]); n = sys.argv[2]
try:
    d = json.loads((R / "turns" / f"{n}.json").read_text())
except Exception as e:
    print("no json:", e); print((R / "turns" / f"{n}.err").read_text()[-1500:]); sys.exit(0)
(R / "session-id").write_text(d.get("session_id", ""))
(R / "turns" / f"{n}.answer.md").write_text(d.get("result") or "")
print(f"turn {n}: {d.get('num_turns')} agent turns, {round((d.get('duration_ms') or 0) / 60000, 1)} min, "
      f"${d.get('total_cost_usd')}, error={d.get('is_error')}")
print((d.get("result") or "")[-3500:])
PY
