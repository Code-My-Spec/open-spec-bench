#!/usr/bin/env python3
"""The code-lines rule: hand-written lines a leg added, split into app code and tests. One rule for every stack.
Standard library only; read-only on the app (its objects are borrowed through a temporary repository).

    python3 scripts/code_lines.py <app> <from> <to> --stack S [--events generators.tsv] [--since T --until T]
                                  [--scaffold DIR [--scaffold-at PREFIX]] [--json]

The rule (evals/operator-protocol.md, "Code lines"):

1. Counted files: a file in the leg's end tree with a code extension (CODE_EXT), outside the skipped folders
   (SKIP_DIRS: dependencies, build output, vendored code, the framework's own install, the judge), not a lock,
   minified or map file, and not one of the stack's generated files (STACK_SKIP: migration snapshots and the like).
   Submodules (the judge's spec/) are never counted.
2. Tests: a counted file under a test folder or named as a test (TEST_RE); every other counted file is app code.
3. Added lines: the lines of a counted file at the leg's end that were not there at the leg's start, by `git blame`
   over a chain of trees: start, then for each generator the tool ran (a scaffold, a code or migration generator)
   the tree just before it and just after it, then the end. A line first seen just after a generator is
   generated and not counted; a line first seen anywhere else is hand-written. Blank lines count, as in a diff.
4. The generator trees come from the run's own snapshot hook (generators.tsv, written while the tool works:
   scripts/templates/gen-hook.py). Each command is read whole from the run's sessions: a snapshot whose command runs
   no generator outside its here-documents is dropped. Only files the command created count as generated: a file
   that existed before it, a file the command wrote itself (a redirection or tee), and, for a command whose
   generators write migrations only (makemigrations, ash.codegen, ...), any file outside a migrations folder,
   stay hand-written. For a run made before the hook, --scaffold DIR puts a fresh scaffold made by the
   stack's own generator, at the versions the app used, in as one generator just after the start.

Removed lines and files changed are `git diff --numstat <from> <to>` over the counted files.
"""
import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

RULE = "code-lines-1"
CODE_EXT = {".py", ".rb", ".ex", ".exs", ".heex", ".eex", ".leex", ".erb", ".haml", ".slim", ".html", ".htm",
            ".css", ".scss", ".sass", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".vue", ".svelte", ".rs",
            ".go", ".java", ".kt", ".php", ".sql", ".sh"}
# Any path segment: dependencies, build output, vendored code, caches, the frameworks' installs, the judge.
SKIP_DIRS = {".git", ".venv", "venv", "env", "node_modules", "deps", "_build", "vendor", "tmp", "log", "storage",
             "coverage", "dist", "build", "target", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
             "test-results", "playwright-report", "public", "static_root", "staticfiles", ".elixir_ls",
             ".specify", ".claude", ".agents", "_bmad", "_bmad-output", ".bmad-core", "openspec", "specs",
             "spec-walk", ".worktrees", "worktrees"}
SKIP_FILE = re.compile(r"(\.lock|-lock\.json|-lock\.ya?ml|\.min\.(js|css)|\.map)$|(^|/)spec-walk\.sh$")
# Per stack, files its own tools generate (beyond what the snapshot hook sees). Patterns on the repo path.
STACK_SKIP = {
    "django": [r"(^|/)migrations/[^/]+\.py$"],                       # makemigrations
    "ash": [r"(^|/)priv/resource_snapshots/", r"(^|/)priv/repo/migrations/"],   # ash.codegen
    "phoenix": [r"(^|/)priv/static/"],
    "rails": [r"(^|/)db/(\w+_)?schema\.rb$", r"(^|/)db/structure\.sql$", r"(^|/)bin/"],  # schema dumps, binstubs
    "dioxus": [],
}
TEST_RE = re.compile(r"(^|/)(tests?|spec|__tests__|e2e)/|(^|/)(test_[^/]+\.py|[^/]+_test\.(py|exs|rb|go)|tests\.py|"
                     r"[^/]+_spec\.rb|[^/]+\.(test|spec)\.[jt]sx?)$")
# Commands that write generated code; the snapshot hook takes a tree before and after each.
GENERATORS = (r"django-admin\s+start(project|app)|manage\.py\s+(startapp|makemigrations)|"
              r"mix\s+(phx\.new|phx\.gen\.|igniter\.new|igniter\.install|ash\.codegen|ash\.gen\.|ash_[a-z_]+\.(install|gen)|"
              r"ecto\.gen\.|new\s)|"
              r"\brails\s+(new|g|generate|destroy)\s|bin/rails\s+(g|generate|destroy)\s|"
              r"cargo\s+(new|init)\b|dx\s+new\b|create-[a-z]+-app|npm\s+(create|init)\s|npx\s+create-|"
              r"uv\s+init\b|poetry\s+new\b|bundle\s+init\b|flask\s+--app\s+\S+\s+db\s+(init|migrate)|alembic\s+revision")


MIGRATIONS_ONLY = "\0migrations-only"  # a marker in an event's targets
HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1[^\n]*\n.*?\n[ \t]*\2[ \t]*(?=\n|$)", re.S)
REDIRECT = re.compile(r"(?<![<0-9&>])>{1,2}\s*(['\"]?)([^\s;&|<>()'\"]+)\1|\btee\s+(?:-a\s+)?(['\"]?)([^\s;&|<>()'\"]+)\3")


def strip_heredocs(cmd):
    """The command without the bodies of its here-documents (a file's text is not a command)."""
    return HEREDOC.sub(lambda m: m.group(0).split("\n", 1)[0], cmd)


def is_generator(cmd):
    return bool(re.search(GENERATORS, strip_heredocs(cmd)))


def written(cmd):
    """The files a command writes itself, by redirection or tee: what a generator in the same command did not."""
    out = []
    for m in REDIRECT.finditer(strip_heredocs(cmd)):
        t = m.group(2) or m.group(4)
        if not t or t.startswith(("/dev/", "&")):
            continue
        t = re.sub(r"^(?:\$\{?\w+\}?/)+", "", t)
        t = t.split("/app/")[-1] if "/app/" in t else t
        out.append(t[2:] if t.startswith("./") else t)
    return out


MIGRATION_GENERATORS = re.compile(r"manage\.py\s+makemigrations|mix\s+(ash\.codegen|ecto\.gen\.migration)|"
                                  r"rails\s+(g|generate)\s+migration|alembic\s+revision|flask\s+--app\s+\S+\s+db\s+migrate")
MIGRATION_PATH = re.compile(r"(^|/)(migrations?|migrate|resource_snapshots)/")


def migrations_only(cmd):
    """True when every generator the command runs writes migrations only (makemigrations, ash.codegen, ...)."""
    bare = strip_heredocs(cmd)
    return bool(MIGRATION_GENERATORS.search(bare)) and not re.search(GENERATORS, MIGRATION_GENERATORS.sub(" ", bare))


def _written_by_command(path, targets):
    return any(path == t or path.endswith("/" + t) for t in targets)


def commands_from_sessions(folder):
    """{tool_use_id: command} for every Bash call in the session files under folder (subagents' too)."""
    out = {}
    for f in pathlib.Path(folder).rglob("*.jsonl"):
        for line in f.open(errors="replace"):
            if '"tool_use"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            content = (d.get("message") or {}).get("content")
            for c in content if isinstance(content, list) else []:
                if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") == "Bash":
                    out[c.get("id")] = (c.get("input") or {}).get("command") or ""
    return out


def run(args, cwd=None, env=None, inp=None):
    r = subprocess.run(args, cwd=cwd, env=env, input=inp, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"{' '.join(map(str, args[:4]))}...: {r.stderr.strip()[:400]}")
    return r.stdout


def kind(path, stack):
    """'app', 'tests' or None (not counted) for a repo path."""
    p = pathlib.PurePosixPath(path)
    if p.suffix.lower() not in CODE_EXT or SKIP_FILE.search(path):
        return None
    if any(seg in SKIP_DIRS for seg in p.parts[:-1]):
        return None
    if any(re.search(x, path) for x in STACK_SKIP.get(stack, [])):
        return None
    return "tests" if TEST_RE.search(path) else "app"


class Chain:
    """A throwaway bare repository borrowing the app's objects, where the chain of trees is committed."""

    def __init__(self, app):
        self.app = pathlib.Path(app)
        common = run(["git", "-C", str(app), "rev-parse", "--path-format=absolute", "--git-common-dir"]).strip()
        self.dir = tempfile.mkdtemp(prefix="code-lines-")
        run(["git", "init", "-q", "--bare", self.dir])
        (pathlib.Path(self.dir) / "objects" / "info" / "alternates").write_text(str(pathlib.Path(common) / "objects") + "\n")
        self.env = dict(os.environ, GIT_AUTHOR_NAME="chain", GIT_AUTHOR_EMAIL="chain@example.invalid",
                        GIT_COMMITTER_NAME="chain", GIT_COMMITTER_EMAIL="chain@example.invalid",
                        GIT_AUTHOR_DATE="2000-01-01T00:00:00Z", GIT_COMMITTER_DATE="2000-01-01T00:00:00Z")

    def git(self, *args, env=None, inp=None):
        return run(["git", "--git-dir", self.dir, *args], env=env or self.env, inp=inp)

    def tree(self, rev):
        """The tree of a commit named in the app (a tag, a branch or a sha): names are read there, read-only."""
        return run(["git", "-C", str(self.app), "rev-parse", f"{rev}^{{tree}}"]).strip()

    def commit(self, tree, parent, msg):
        return self.git("commit-tree", tree, *(["-p", parent] if parent else []), "-m", msg).strip()

    def generated_only(self, pre, post, targets):
        """pre with the files the generator created: post's new files, less those the command wrote itself (targets)
        and, for a command whose generators write migrations only, less any file outside a migrations folder. A
        file that existed before the command stays as it was: edits to it are the tool's, not the generator's."""
        env = dict(self.env, GIT_INDEX_FILE=str(pathlib.Path(self.dir) / "gen.index"))
        self.git("read-tree", pre, env=env)
        for line in self.git("diff-tree", "-r", "--no-renames", pre, post).splitlines():
            meta, path = line.split("\t", 1)
            _om, nm, _os, ns, st = meta.lstrip(":").split()
            if st != "A" or _written_by_command(path, targets):
                continue
            if MIGRATIONS_ONLY in targets and not MIGRATION_PATH.search(path):
                continue
            self.git("update-index", "--add", "--cacheinfo", f"{nm},{ns},{path}", env=env)
        return self.git("write-tree", env=env).strip()

    def overlay(self, base_tree, folder, prefix=""):
        """base_tree with every file of folder (a fresh scaffold) written over it at prefix."""
        idx = pathlib.Path(self.dir) / "overlay.index"
        env = dict(self.env, GIT_INDEX_FILE=str(idx))
        self.git("read-tree", base_tree, env=env)
        folder = pathlib.Path(folder)
        for f in sorted(folder.rglob("*")):
            if f.is_file() and not f.is_symlink() and ".git" not in f.relative_to(folder).parts:
                sha = self.git("hash-object", "-w", str(f), env=env).strip()
                rel = str(pathlib.PurePosixPath(prefix) / f.relative_to(folder).as_posix()) if prefix else \
                    f.relative_to(folder).as_posix()
                mode = "100755" if os.access(f, os.X_OK) else "100644"
                self.git("update-index", "--add", "--cacheinfo", f"{mode},{sha},{rel}", env=env)
        return self.git("write-tree", env=env).strip()


def events_from(tsv, since=None, until=None, commands=None):
    """[(pre_commit, post_commit, files the command wrote itself)] from a run's generators.tsv, paired by
    tool_use_id, in order, inside the window (UTC ISO strings compare as text). With commands ({tool_use_id: full
    command}, from the sessions), a snapshot whose command runs no generator once its here-documents are set aside
    is dropped, and the files the command wrote itself are named."""
    pre, out = {}, []
    if not tsv or not pathlib.Path(tsv).exists():
        return out
    for line in pathlib.Path(tsv).read_text().splitlines():
        parts = line.split("\t")
        if len(parts) < 6 or parts[0] == "n":
            continue
        _n, phase, ts, commit, tid, cmd = parts[:6]
        if (since and ts < since) or (until and ts > until):
            continue
        if phase == "pre":
            pre[tid] = commit
        elif phase == "post" and tid in pre:
            full = (commands or {}).get(tid)
            if full is not None and not is_generator(full):
                pre.pop(tid)
                continue
            keep = written(full) if full is not None else []
            if full is not None and migrations_only(full):
                keep = keep + [MIGRATIONS_ONLY]
            out.append((pre.pop(tid), commit, keep))
    return out


def count(app, frm, to, stack, events=(), scaffold=None, scaffold_at=""):
    """{app, tests, generated, removed, files_changed, generators, rule} for the leg frm..to of app."""
    c = Chain(app)
    try:
        base_tree = c.tree(frm)
        head = c.commit(base_tree, None, "start")
        gen = set()
        evs = [(c.tree(p), c.tree(q), list(t)) for p, q, t in events]
        if scaffold:
            evs.insert(0, (base_tree, c.overlay(base_tree, scaffold, scaffold_at), []))
        for k, (pre, post, targets) in enumerate(evs):
            head = c.commit(pre, head, f"before generator {k}")
            head = c.commit(c.generated_only(pre, post, targets), head, f"generator {k}")
            gen.add(head)
            head = c.commit(post, head, f"the rest of generator {k}'s command")
        final_tree = c.tree(to)
        final = c.commit(final_tree, head, "end")
        root = c.git("rev-list", "--max-parents=0", final).strip()
        out = {"app": 0, "tests": 0, "generated": 0}
        listing = c.git("ls-tree", "-r", "-z", final_tree)
        for ent in filter(None, listing.split("\0")):
            meta, path = ent.split("\t", 1)
            mode, typ, _sha = meta.split()
            if typ != "blob" or mode == "120000":
                continue
            k = kind(path, stack)
            if not k:
                continue
            blame = c.git("blame", "--line-porcelain", final, "--", path)
            for line in blame.splitlines():
                m = re.match(r"^([0-9a-f]{40}) \d+ \d+", line)
                if not m or m.group(1) == root:
                    continue
                if m.group(1) in gen:
                    out["generated"] += 1
                else:
                    out[k] += 1
        removed, changed = 0, 0
        num = c.git("diff", "--numstat", "--no-renames", base_tree, final_tree)
        for line in num.splitlines():
            a, d, path = line.split("\t", 2)
            if kind(path, stack) and a != "-":
                removed += int(d)
                changed += 1
        out.update(removed=removed, files_changed=changed, generators=len(evs), rule=RULE)
        return out
    finally:
        shutil.rmtree(c.dir, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("app")
    ap.add_argument("frm", metavar="from")
    ap.add_argument("to")
    ap.add_argument("--stack", required=True)
    ap.add_argument("--events", help="the run's generators.tsv")
    ap.add_argument("--sessions", help="the run's session files (transcripts/sessions), to read each command whole")
    ap.add_argument("--since")
    ap.add_argument("--until")
    ap.add_argument("--scaffold", help="a fresh scaffold folder, put in as one generator just after the start")
    ap.add_argument("--scaffold-at", default="", help="where the scaffold sits in the repo (default its root)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    res = count(a.app, a.frm, a.to, a.stack, events_from(a.events, a.since, a.until,
                                                                  commands_from_sessions(a.sessions) if a.sessions else None), a.scaffold, a.scaffold_at)
    if a.json:
        print(json.dumps(res))
    else:
        print(f"app {res['app']}, tests {res['tests']}, generated (not counted) {res['generated']}, "
              f"removed {res['removed']}, files changed {res['files_changed']}, generators {res['generators']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
