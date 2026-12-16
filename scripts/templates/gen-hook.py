#!/usr/bin/env python3
"""The run's generator snapshots (the code-lines rule, scripts/code_lines.py). Written into the run folder by
scripts/evalrun.py new; Claude Code runs it before and after every Bash call (gen-hooks.json, passed by turn.sh with
--settings). When the command runs a generator (a scaffold, a code or migration generator), it records the app's
whole tree as a commit under refs/eval/ (a temporary index: the tool's work tree, index and branches are not
touched) and appends one line to generators.tsv beside this file. It prints nothing, so the tool never sees it.

    gen-hook.py pre|post        (the hook's JSON on stdin)
"""
import datetime as dt
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

GENERATORS = re.compile(r"@GENERATORS@")
SKIP = [".venv", "venv", "node_modules", "deps", "_build", "vendor/bundle", "tmp", "log", "storage", "target"]


def git(app, *args, env=None):
    r = subprocess.run(["git", "-C", app, *args], capture_output=True, text=True, env=env)
    return r.stdout.strip() if r.returncode == 0 else None


def main():
    phase = sys.argv[1]
    try:
        d = json.load(sys.stdin)
    except ValueError:
        return
    cmd = (d.get("tool_input") or {}).get("command") or ""
    if not GENERATORS.search(cmd):
        return
    here = pathlib.Path(__file__).resolve().parent
    app = str(here / "app")
    # a generator run in a worktree of the app (Superpowers, Claude Code's own worktrees): snapshot that worktree
    top = git(d.get("cwd") or app, "rev-parse", "--show-toplevel")
    if top and git(top, "rev-parse", "--path-format=absolute", "--git-common-dir") == \
            git(app, "rev-parse", "--path-format=absolute", "--git-common-dir"):
        app = top
    tsv = here / "generators.tsv"
    with tempfile.TemporaryDirectory() as t:
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(t, "index"))
        head = git(app, "rev-parse", "--verify", "-q", "HEAD")
        if head:
            git(app, "read-tree", head, env=env)
        git(app, "add", "-A", "--", ".", *[f":(exclude,glob)**/{s}/**" for s in SKIP], env=env)
        tree = git(app, "write-tree", env=env)
        if not tree:
            return
        n = sum(1 for _ in tsv.open()) if tsv.exists() else 0
        if n == 0:
            tsv.write_text("n\tphase\tat\tcommit\ttool_use_id\tcommand\n")
            n = 1
        commit = git(app, "commit-tree", tree, *(["-p", head] if head else []), "-m", f"eval snapshot {n} {phase}",
                     env=dict(env, GIT_AUTHOR_NAME="eval snapshot", GIT_AUTHOR_EMAIL="snapshot@example.invalid",
                              GIT_COMMITTER_NAME="eval snapshot", GIT_COMMITTER_EMAIL="snapshot@example.invalid"))
        if not commit:
            return
        git(app, "update-ref", f"refs/eval/gen-{n:03d}-{phase}", commit)
    at = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    one = re.sub(r"/(?:Users|Volumes|home|private/tmp|tmp)/[^\s\"'`)]*", "<path>", " ".join(cmd.split()))[:300]
    with tsv.open("a") as f:
        f.write(f"{n}\t{phase}\t{at}\t{commit[:12]}\t{d.get('tool_use_id', '')}\t{one}\n")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # a snapshot must never stop the tool
        pass
