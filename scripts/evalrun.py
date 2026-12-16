#!/usr/bin/env python3
"""The evals factory: one entry point that sets up, drives, judges, collects, redacts, checks and exports an
eval run the same way every time. Standard library only.

    python3 scripts/evalrun.py <command> ...      (--run RUN_ID picks the run; default: the last one made or named)

    new <eval> <framework> <stack|open> [--variant V] [--date D] [--from PATH] [--driver headless|plant] ...
    stack [NAME] [--language L --database D]   (a run of stack open: the stack the tool chose, read from app/)
    status                                     (the leg's turns, minutes and cost so far: the protocol's stop rules)
    leg start <brief|spec> [--try N]           leg end [--stalled MIN --stall-reason TEXT ...] [--no-commit]
    turn <file> [--kind owner|approval|hand-step|intervention] [--answers N] [--new-chat] [--not-typed]
                [--driver plant]
    judge [--walks N] [--alone] [--base-url URL --reset-cmd CMD --spec PATH]
    handover <spec-repo> [--commit C]
    collect [--claude-dir DIR]      redact      summarize      check      publish [--out DIR]
    set <path> <value> [--json | --null REASON]       add <path> <value>

SCHEMA.md is the record's shape; plugin/eval-run/skills/eval-run/SKILL.md is the procedure and the counting
rules. A null whose reason is exactly "not yet run" fails check.py: a run is done only when `check` passes, and
`check` also runs the publish gate (scripts/publish_scan.py) over the run's rendered transcripts, so `publish`
cannot ship a run the gate refuses (export_site.py gates the whole bundle again).

A run folder (evals/runs/<date>-<eval>-<framework>-<stack>[-<variant>]/) holds, besides run.json:
    evalrun.json    this script's own working state (turns with their kind and time, leg commits, the hand-over)
    brief.md        the eval's brief as handed in       turn.sh   the headless driver (templates/turn.sh)
    turns-in/NN.txt what the operator sent, in order     turns/    the driver's results (not in git)
    walks/          the judge's walk logs, local paths stripped
    app/, transcripts/  not in git
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import code_lines  # noqa: E402
import spec_words  # noqa: E402

TEMPLATES = ROOT / "scripts" / "templates"
SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
NOT_YET = "not yet run"
WRITEUP_NONE = "Nothing longer than the run's summary was written for this run."  # as migrate_v2.py writes it
REPORT_MARK = "# Report: "
BROWSER_DEATH = "Target page, context or browser has been closed"
DEFAULT_MODEL = "claude-sonnet-5-5"
DEFAULT_PERMISSION_MODE = "acceptEdits"
DEFAULT_TOOLS = ("Bash Edit Write Read Glob Grep Agent Skill TodoWrite NotebookEdit TaskStop Monitor "
                 "EnterWorktree ExitWorktree")
KINDS = ("owner", "approval", "hand-step", "intervention")
HARNESS = {"headless": "claude-code headless", "plant": "codemyspec plant"}
# Per stack: language, database (the usual one; `stack` can say otherwise), the spec-walk template, how its own
# tests are counted. Code lines are counted by scripts/code_lines.py, one rule for every stack.
STACKS = {
    "django": {"language": "python", "database": "sqlite", "walk": "django",
               "tests": (r"^[[:space:]]*(async[[:space:]]+)?def test_", ["*.py", ":(exclude).venv", ":(exclude)venv"])},
    "phoenix": {"language": "elixir", "database": "postgres", "walk": "phoenix",
                "tests": (r'^[[:space:]]*test[[:space:]]+"', ["*_test.exs"])},
    "ash": {"language": "elixir", "database": "postgres", "walk": "phoenix",
            "tests": (r'^[[:space:]]*test[[:space:]]+"', ["*_test.exs"])},
    "rails": {"language": "ruby", "database": "sqlite", "walk": "rails",
              "tests": (r"^[[:space:]]*(test[[:space:]]+[\"']|it[[:space:]]+[\"']|def test_)", ["*_test.rb", "*_spec.rb", ":(exclude)vendor"])},
    "express": {"language": "javascript", "database": "sqlite", "walk": "node",
                "tests": (r"^[[:space:]]*(test|it)(\.[a-z]+)?\(", ["*.spec.js", "*.spec.ts", "*.test.js", "*.test.ts", ":(exclude)node_modules"])},
    "dioxus": {"language": "rust", "database": "postgres", "walk": None,
               "tests": (r"#\[(tokio::)?test\]", ["*.rs"])},
}
LANGUAGES = ("python", "elixir", "rust", "ruby", "javascript")
OPEN_STACK = "open"  # the stack slug of a run whose tool chooses its stack; `evalrun.py stack` records the choice
# The frameworks evalrun.py installs itself, each pinned. Installed once per machine, project-locally, under
# frameworks/ in this repo, not in git ($EVALRUN_FRAMEWORKS overrides); `new` sets each one up in the empty app and
# commits it as setup (not counted). {home} is the framework's folder. turn.sh reads the same folder by a relative
# path, so no local path is written into the run.
FRAMEWORKS_HOME = pathlib.Path(os.environ.get("EVALRUN_FRAMEWORKS") or ROOT / "frameworks")
FRAMEWORKS = {
    "speckit": {
        "version": "1.5.0", "pin": "github/spec-kit tag v1.5.0, commit 5e688358d1b016b4ea9ff0c06d463e0a526bdecf",
        "install": [["uv", "venv", "-q", "{home}/.venv"],
                    ["uv", "pip", "install", "-q", "--python", "{home}/.venv/bin/python",
                     "git+https://github.com/github/spec-kit.git@5e688358d1b016b4ea9ff0c06d463e0a526bdecf"]],
        "setup": ["{home}/.venv/bin/specify", "init", "--here", "--integration", "claude", "--script", "sh",
                  "--non-interactive", "--force"]},
    "bmad": {
        "version": "7.2.1", "pin": "npm bmad-method@7.2.1 (git fd2f8dc); its skills from BMAD-METHOD at the commit "
                                   "the installer records in skills-lock.json",
        "install": [["npm", "init", "-y"], ["npm", "install", "--no-audit", "--no-fund", "bmad-method@7.2.1"]],
        "setup": ["{home}/node_modules/.bin/bmad-method", "install", "-d", ".", "-m", "method", "-t", "claude-code",
                  "-y", "--no-telemetry"]},
    "openspec": {
        "version": "2.4.0", "pin": "npm @fission-ai/openspec@2.4.0",
        "install": [["npm", "init", "-y"], ["npm", "install", "--no-audit", "--no-fund", "@fission-ai/openspec@2.4.0"]],
        "setup": ["{home}/node_modules/.bin/openspec", "init", "--tools", "claude", "--scope", "project",
                  "--profile", "core", "--no-animation", "."],
        # its skills call the openspec CLI: on the run's PATH; telemetry off; its config kept in the run
        "env": 'export PATH="$FW/openspec-2.4.0/node_modules/.bin:$PATH" OPENSPEC_TELEMETRY=0 DO_NOT_TRACK=1 '
               'XDG_CONFIG_HOME="$H/config"'},
    "superpowers": {
        "version": "7.1.0", "pin": "obra/superpowers tag v7.1.0, commit 522986dabe61efd8bee711a6ffe30df679cf6195",
        # the clone URL of obra/superpowers comes from $EVALRUN_SUPERPOWERS_URL (README, "Running it")
        "install": [["sh", "-c", 'git clone -q "${EVALRUN_SUPERPOWERS_URL:?set EVALRUN_SUPERPOWERS_URL to the clone URL of obra/superpowers}" .'],
                    ["git", "checkout", "-q", "522986dabe61efd8bee711a6ffe30df679cf6195"]],
        "plugin": True},  # loaded with --plugin-dir from its folder; nothing set up in the app
    # CodeMySpec's own process as skills alone: no loop, no server, no scaffold. Not the `codemyspec` lines.
    "codemyspec-skills": {
        "version": "0.6.0", "pin": "code_my_spec branch skill-only, commit ef0964eda66dc96c24320c63110f87dd0dedcc44, "
                                   "plugins/claude (its manifest without the server, and directory/skills)",
        "install": [["sh", "-c", 'git -C "${EVALRUN_CODEMYSPEC_REPO:-$(dirname "$0")/code_my_spec}" archive '
                                 "ef0964eda66dc96c24320c63110f87dd0dedcc44 plugins/claude/.claude-plugin/plugin.json "
                                 "plugins/claude/directory/skills | tar -x --strip-components 2 "
                                 "&& mv directory/skills skills && rmdir directory "
                                 "&& python3 -c 'import json; p=\".claude-plugin/plugin.json\"; "
                                 "d=json.load(open(p)); d.pop(\"mcpServers\", None); "
                                 "json.dump(d, open(p, \"w\"), indent=2)'", str(ROOT)]],
        "plugin": True},
}
HANDOVER_MESSAGE = (
    "It turns out there is an exact specification for this app, with browser tests. I have added it as spec/ "
    "(read spec/README.md, spec/journeys and spec/tests) with a script that walks it: ./spec-walk.sh walks every "
    "journey, and ./spec-walk.sh tests/<journey>.spec.ts or ./spec-walk.sh --grep <stage> walks part. It starts the "
    "app itself on an empty database of its own. Right now ./spec-walk.sh passes {passed} of the {total} stages, "
    "fails {failed}, and {not_run} do not run because an earlier stage in their journey failed. Change the app so "
    "that ./spec-walk.sh passes all {total} stages. Do not change anything under spec/.")
GITIGNORE_WALK = [".spec-walk.*", "spec-walk.sqlite3*", "spec-walk/app.log", "spec-walk/state/", "test-results/"]
FIXED_NULL = {"transcripts.redacted", "transcripts.index", "transcripts.redactions"}


class Fail(Exception):
    """A refusal with a message for the operator; main() prints it and exits 1."""


# ---------- small helpers

def now_utc():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def today_local():
    return dt.date.today().isoformat()


def git(cwd, *args, check=True):
    r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise Fail(f"git {' '.join(args)} failed in {pathlib.Path(cwd).name}: {r.stderr.strip()}")
    return r.stdout.strip()


def short(cwd, rev="HEAD"):
    return git(cwd, "rev-parse", "--short", rev)


def dump(path, data):
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if not path.exists() or path.read_text() != text:
        path.write_text(text)


def strip_paths(text, *roots):
    """Local paths out: each given root becomes <name>, then any home or volume path becomes <path>."""
    for name, root in roots:
        if root:
            text = text.replace(str(root), f"<{name}>")
    return re.sub(r"/(?:Users|Volumes|home|private/tmp|tmp|private/var/folders|var/folders)/[^\s\"'`)]*", "<path>", text)


def parse_path(path):
    """'legs[0].stages.alone' -> ['legs', 0, 'stages', 'alone']."""
    out = []
    for part in path.split("."):
        m = re.match(r"^([^\[\]]+)((?:\[\d+\])*)$", part)
        if not m:
            raise Fail(f"cannot read the path {path!r}")
        out.append(m.group(1))
        out += [int(x) for x in re.findall(r"\[(\d+)\]", m.group(2))]
    return out


def get_at(d, path):
    for k in parse_path(path):
        d = d[k]
    return d


def set_at(d, path, value):
    keys = parse_path(path)
    for k in keys[:-1]:
        d = d[k]
    d[keys[-1]] = value


def nulls(x, path=""):
    if x is None:
        yield path
    elif isinstance(x, dict):
        for k, v in x.items():
            if k != "null_reasons":
                yield from nulls(v, f"{path}.{k}" if path else k)
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from nulls(v, f"{path}[{i}]")


def exempt(path, run):
    """Nulls the schema fixes, needing no reason (check.py's rule)."""
    if path in FIXED_NULL or re.match(r"^legs\[\d+\]\.window\.(since|until)$", path):
        return True
    m = re.match(r"^legs\[(\d+)\]\.stage_results\[(\d+)\]\.reason$", path)
    return bool(m) and run["legs"][int(m.group(1))]["stage_results"][int(m.group(2))]["result"] == "pass"


# ---------- the run and its state

class Run:
    def __init__(self, folder, need_state=True):
        self.dir = pathlib.Path(folder).resolve()
        self.id = self.dir.name
        self.app = self.dir / "app"
        self.record = json.loads((self.dir / "run.json").read_text())
        sf = self.dir / "evalrun.json"
        if not sf.exists() and need_state:
            raise Fail(f"{self.id} was not made by evalrun.py (no evalrun.json); migrate_v2.py keeps it")
        self.state = json.loads(sf.read_text()) if sf.exists() else None
        self.eval = load_eval(self.record["eval"])

    def save(self):
        normalize(self.record)
        dump(self.dir / "run.json", self.record)
        dump(self.dir / "evalrun.json", self.state)

    @property
    def legs(self):
        return self.record["legs"]

    def open_leg(self):
        i = self.state.get("open_leg")
        return None if i is None else i

    def current_leg(self):
        """The open leg, else the last leg that has started."""
        if self.open_leg() is not None:
            return self.open_leg()
        started = [i for i, l in enumerate(self.legs) if l["window"]["since"]]
        if not started:
            raise Fail("no leg has started: run `leg start brief` first")
        return started[-1]

    def spec_repo_name(self):
        return self.eval["spec"]["repo"]


def eval_file(name):
    """specs/<app>/eval.json whose "eval" is name (a spec's folder need not carry the eval's name)."""
    for f in sorted(ROOT.glob("specs/*/eval.json")):
        if json.loads(f.read_text()).get("eval") == name:
            return f
    return None


def load_eval(name):
    f = eval_file(name)
    if f is None:
        raise Fail(f"no eval {name!r}: no specs/*/eval.json with \"eval\": \"{name}\"")
    return json.loads(f.read_text())


def runs_dir(a):
    return pathlib.Path(a.runs_dir).resolve() if a.runs_dir else ROOT / "evals" / "runs"


def find_run(a, need_state=True):
    base = runs_dir(a)
    if a.run:
        p = pathlib.Path(a.run) if ("/" in a.run or pathlib.Path(a.run).is_absolute()) else base / a.run
        if not (p / "run.json").exists():
            raise Fail(f"no run {a.run!r} under {base.name}/")
        (base / ".current").write_text(p.name + "\n")
        return Run(p, need_state)
    here = pathlib.Path.cwd()
    if (here / "evalrun.json").exists():
        return Run(here)
    cur = base / ".current"
    if cur.exists() and (base / cur.read_text().strip() / "evalrun.json").exists():
        return Run(base / cur.read_text().strip())
    raise Fail("say which run: --run <run_id>")


def stage_list(ev):
    return [(j["slug"], s["id"]) for j in ev["journeys"] for s in j["stages"]]


def blank_results(ev, reason="not walked yet"):
    return [{"journey": j, "stage": s, "result": "not_run", "reason": reason} for j, s in stage_list(ev)]


def new_leg(ev, name, try_, inp, cost_basis):
    return {
        "name": name, "try": try_, "input": inp, "window": {"since": None, "until": None},
        "from": None, "to": None,
        "stages": {"straight": None, "alone": None, "alone_from": None, "total": ev["stages_total"]},
        "walks": [], "stage_results": blank_results(ev),
        "wall_minutes": None, "stalled_minutes": None, "stall_reasons": [],
        "usage": [], "cost_usd": None, "cost_basis": cost_basis,
        "owner_messages": 0, "questions_asked": 0, "approvals": 0, "interventions": 0, "hand_steps": 0,
        "code_lines_added": None, "code_lines_removed": None, "files_changed": None,
        "own_tests": None, "own_doc_lines": None, "counts_in_totals": True, "note": None,
    }


def brief_input(ev, version):
    b = next((b for b in ev["briefs"] if b["version"] == version), None)
    if b is None or not b.get("file"):
        kept = [b["version"] for b in ev["briefs"] if b.get("file")]
        raise Fail(f"{ev['eval']} has no kept brief {version!r}; kept: {', '.join(kept)}")
    kind = "description" if version == "description" else "brief"
    return {"kind": kind, "file": f"evals/{ev['eval']}/brief-{version}.md", "words": b["words"]}, b


def spec_input(run):
    h = run.state.get("handover")
    return {"kind": "spec", "file": f"{h['spec_repo']}@{h['commit']}" if h else None, "words": None}


def normalize(run):
    """Totals from the legs, models from usage, and null_reasons kept in step with the nulls: a new null gets
    "not yet run", a reason whose value is no longer null goes."""
    legs = run["legs"]
    idx = [i for i, l in enumerate(legs) if l.get("counts_in_totals")]
    tot = {"legs": idx}
    for k in ("wall_minutes", "cost_usd", "owner_messages"):
        vals = [legs[i][k] for i in idx]
        tot[k] = None if (not idx or any(v is None for v in vals)) else round(sum(vals), 4)
    tot["tokens"] = {k: sum(u[k] for i in idx for u in legs[i]["usage"])
                     for k in ("input", "output", "cache_read", "cache_write")}
    run["totals"] = tot
    models = sorted({u["model"] for l in legs for u in l["usage"] if u.get("model")})
    if models:
        run["models"] = models
    reasons = run["null_reasons"]
    for i, l in enumerate(legs):
        if l["input"]["kind"] == "spec" and l["input"]["words"] is None:
            reasons[f"legs[{i}].input.words"] = "the input is the judge suite: no word count"
    for k in ("wall_minutes", "cost_usd", "owner_messages"):
        if tot[k] is None:
            waiting = [i for i in idx if reasons.get(f"legs[{i}].{k}", NOT_YET) == NOT_YET and legs[i][k] is None]
            reasons[f"totals.{k}"] = NOT_YET if (waiting or not idx) else \
                "null in " + ", ".join(f"legs[{i}]" for i in idx if legs[i][k] is None)
    now = set(nulls(run))
    for p in now:
        if not exempt(p, run) and not reasons.get(p):
            reasons[p] = NOT_YET
    for p in list(reasons):
        if p not in now or exempt(p, run):
            del reasons[p]
    run["null_reasons"] = dict(sorted(reasons.items()))


# ---------- frameworks

def ensure_framework(name):
    """Installs the pinned framework once, in its own folder under FRAMEWORKS_HOME (no global install)."""
    spec = FRAMEWORKS[name]
    home = FRAMEWORKS_HOME / f"{name}-{spec['version']}"
    if (home / ".installed").exists():
        return home
    home.mkdir(parents=True, exist_ok=True)
    for step in spec["install"]:
        r = subprocess.run([x.replace("{home}", str(home)) for x in step], cwd=home, capture_output=True, text=True)
        if r.returncode:
            raise Fail(f"installing {name} {spec['version']} failed at `{' '.join(step[:3])}`: {r.stderr.strip()[-400:]}")
    (home / ".installed").write_text(spec["pin"] + "\n")
    return home


def setup_framework(name, app):
    """Sets the framework up in the empty app (its own init command) and commits the result as setup."""
    spec = FRAMEWORKS[name]
    home = FRAMEWORKS_HOME / f"{name}-{spec['version']}"
    env = dict(os.environ, OPENSPEC_TELEMETRY="0", DO_NOT_TRACK="1")
    with tempfile.TemporaryDirectory() as cfg:
        env["XDG_CONFIG_HOME"] = cfg
        r = subprocess.run([x.replace("{home}", str(home)) for x in spec["setup"]], cwd=app, capture_output=True,
                           text=True, env=env)
    if r.returncode:
        raise Fail(f"setting {name} up in app/ failed: {(r.stderr or r.stdout).strip()[-400:]}")
    git(app, "add", "-A")
    git(app, "commit", "-q", "-m", f"{name} {spec['version']} set up for Claude Code (setup, not counted)")


# ---------- new

def cmd_new(a):
    for k in ("eval", "framework", "stack"):
        if not SLUG.match(getattr(a, k)):
            raise Fail(f"{k} {getattr(a, k)!r} is not a slug (^[a-z0-9]+(-[a-z0-9]+)*$)")
    if a.variant and not SLUG.match(a.variant):
        raise Fail(f"variant {a.variant!r} is not a slug (^[a-z0-9]+(-[a-z0-9]+)*$)")
    date = a.date or today_local()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        raise Fail(f"date {date!r} is not YYYY-MM-DD")
    ev = load_eval(a.eval)
    if ev.get("kind") != "build":
        raise Fail(f"{a.eval} is not a build eval")
    rid = "-".join(x for x in (date, a.eval, a.framework, a.stack, a.variant) if x)
    if not SLUG.match(rid):
        raise Fail(f"run id {rid!r} is not a slug")
    folder = runs_dir(a) / rid
    if folder.exists():
        raise Fail(f"{rid} exists already: a run folder is never reused")
    st = STACKS.get(a.stack, {})
    language = a.language or st.get("language")
    database = a.database or st.get("database")
    if a.stack == OPEN_STACK:
        if a.stack_chosen_by not in (None, "tool") or a.from_:
            raise Fail(f"stack {OPEN_STACK!r} means the tool chooses, from an empty app")
    elif language not in LANGUAGES:
        raise Fail(f"no language known for stack {a.stack!r}: give --language {'|'.join(LANGUAGES)}")
    fw_spec = FRAMEWORKS.get(a.framework) if not a.no_framework_setup else None
    if fw_spec and a.framework_version and a.framework_version != fw_spec["version"]:
        raise Fail(f"{a.framework} is pinned at {fw_spec['version']} (FRAMEWORKS); --framework-version differs")
    if fw_spec:
        a.framework_version = fw_spec["version"]
        ensure_framework(a.framework)
    legs_wanted = [x.strip() for x in a.legs.split(",") if x.strip()]
    if not legs_wanted or any(x not in ("brief", "spec") for x in legs_wanted):
        raise Fail("--legs is a comma list of brief and spec")
    version = a.brief or next((b["version"] for b in reversed(ev["briefs"]) if b.get("file")), None)
    if a.line and a.framework != "codemyspec":
        raise Fail("--line is for the CodeMySpec lines only")
    cost_basis = a.cost_basis or ("tool_reported" if a.driver == "headless" else "list_price_from_tokens")
    if a.from_ and not pathlib.Path(a.from_).is_dir():
        raise Fail(f"--from {a.from_}: no such folder")

    folder.mkdir(parents=True)
    try:
        for sub in ("turns-in", "turns", "walks", "transcripts/sessions"):
            (folder / sub).mkdir(parents=True)
        os.symlink("../turns", folder / "transcripts" / "turns")  # report.py reads transcripts/turns
        app = folder / "app"
        if a.from_:
            shutil.copytree(a.from_, app, symlinks=True)
            if not (app / ".git").exists():
                git(app.parent, "init", "-q", "app")
                git(app, "add", "-A")
                git(app, "commit", "-q", "-m", "Starting template")
        else:
            app.mkdir()
            git(app, "init", "-q")
            git(app, "commit", "-q", "--allow-empty", "-m", "Empty start")
        git(app, "tag", "start")
        # installs the tool makes inside the app never reach a commit, even one the operator makes at a leg's end
        excl = app / ".git" / "info" / "exclude"
        if excl.parent.is_dir():
            with excl.open("a") as f:
                f.write("# evalrun.py: dependencies installed inside the app\n"
                        + "".join(f"/{x}/\n" for x in ("vendor/bundle", ".venv", "venv", "node_modules", "deps", "_build")))
        if fw_spec and fw_spec.get("setup"):
            setup_framework(a.framework, app)
        text = (TEMPLATES / "turn.sh").read_text()
        fw_env = ['FW="${EVALRUN_FRAMEWORKS:-$R/../../../frameworks}"']
        if fw_spec and fw_spec.get("env"):
            fw_env.append(fw_spec["env"])
        plugin = f'--plugin-dir "$FW/{a.framework}-{fw_spec["version"]}" ' if fw_spec and fw_spec.get("plugin") else ""
        text = (text.replace("@MODEL@", a.model).replace("@PERMISSION_MODE@", a.permission_mode)
                .replace("@ALLOWED_TOOLS@", a.allowed_tools).replace("@FRAMEWORK_ENV@", "\n".join(fw_env))
                .replace("@PLUGIN_FLAGS@", plugin))
        (folder / "turn.sh").write_text(text)
        (folder / "turn.sh").chmod(0o755)
        hook = (TEMPLATES / "gen-hook.py").read_text().replace("@GENERATORS@", code_lines.GENERATORS)
        (folder / "gen-hook.py").write_text(hook)
        cmd = 'python3 -I "$CLAUDE_PROJECT_DIR/../gen-hook.py" '
        dump(folder / "gen-hooks.json", {"hooks": {
            ev: [{"matcher": "Bash", "hooks": [{"type": "command", "command": cmd + ph, "timeout": 120}]}]
            for ev, ph in (("PreToolUse", "pre"), ("PostToolUse", "post"))}})
        legs, inp = [], None
        if "brief" in legs_wanted:
            inp, b = brief_input(ev, version)
            (folder / "brief.md").write_text(spec_words.brief_text(ROOT, b["file"]))
        for n in legs_wanted:
            legs.append(new_leg(ev, n, 1, dict(inp) if n == "brief" else
                                {"kind": "spec", "file": None, "words": None}, cost_basis))
        fw = {"name": a.framework, "version": a.framework_version, "line": a.line}
        reasons = {}
        if a.stack == OPEN_STACK:
            language = database = None  # `evalrun.py stack` fills them once the tool has chosen
        if a.framework_version is None:
            reasons["framework.version"] = "the operator gave no version (evalrun.py new --framework-version)"
        if a.line is None:
            reasons["framework.line"] = f"{a.framework} has no lines" if a.framework != "codemyspec" else NOT_YET
        if database is None:
            reasons["database"] = NOT_YET
        if language is None:
            reasons["language"] = NOT_YET
            reasons["stack"] = NOT_YET
        reasons["app.repo"] = "the app's repo is not public"
        if "brief" not in legs_wanted:
            reasons["eval_version.brief"] = "no brief: the spec was the input from the start"
        run = {
            "schema": 2, "eval": a.eval,
            "eval_version": {"brief": version if "brief" in legs_wanted else None, "spec": None},
            "run_id": rid, "date": date, "framework": fw, "framework_name": a.framework,
            "language": language, "stack": None if a.stack == OPEN_STACK else a.stack, "database": database,
            "stack_chosen_by": a.stack_chosen_by or ("scaffold" if a.from_ else "tool"),
            "models": [a.model], "harness": HARNESS[a.driver], "operator": a.operator,
            "web_access": None, "network_installs": None, "attempt": a.attempt,
            "legs": legs, "totals": {}, "status": None, "publish": True,
            "summary": None, "findings": [], "caveats": [],
            "transcripts": {"sessions": None, "raw_kept": True, "redacted": None, "index": None},
            "app": {"path": f"evals/runs/{rid}/app", "repo": None},
            "numbers_from": {"legs owner_messages, questions_asked, approvals, interventions, hand_steps":
                             "scripts/evalrun.py turn: one count per message by its kind (evalrun.json turns)",
                             "legs window, from, to": "scripts/evalrun.py leg start / leg end (UTC, the app's commits)"},
            "null_reasons": reasons,
        }
        normalize(run)
        state = {"driver": a.driver, "model": a.model, "open_leg": None, "turns": [], "legs": [{} for _ in legs],
                 "handover": None, "framework_pin": fw_spec["pin"] if fw_spec else None,
                 "stack_chosen": False if a.stack == OPEN_STACK else None,
                 "own_path_not_a_hit": True,  # cheat_check.py: the run's own folder path is not the evals repo
                 "setup_commit": short(app) if fw_spec and fw_spec.get("setup") else None}
        dump(folder / "run.json", run)
        dump(folder / "evalrun.json", state)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    (runs_dir(a) / ".current").write_text(rid + "\n")
    print(f"made evals/runs/{rid}/ (app/ at {short(folder / 'app')}, legs: {', '.join(legs_wanted)}, driver {a.driver})")
    if fw_spec:
        print(f"{a.framework} {fw_spec['version']} ({fw_spec['pin']}): "
              + ("set up in app/ and committed (setup, not counted)" if fw_spec.get("setup") else "loaded by turn.sh"))
    print(f"next: evalrun.py leg start {legs_wanted[0]}")


# ---------- legs

def tag_for(leg):
    if leg["name"] == "brief":
        return "blind-build" if leg["try"] == 1 else f"blind-build-{leg['try']}"
    return "to-spec" if leg["try"] == 1 else f"to-spec-{leg['try']}"


def cmd_leg(a):
    run = find_run(a)
    if a.action == "start":
        return leg_start(run, a.name, a.try_)
    return leg_end(run, a)


def leg_start(run, name, try_):
    if name not in ("brief", "spec"):
        raise Fail("a leg is brief or spec")
    if run.open_leg() is not None:
        l = run.legs[run.open_leg()]
        raise Fail(f"the {l['name']} leg (try {l['try']}) is still open: `leg end` first")
    same = [i for i, l in enumerate(run.legs) if l["name"] == name]
    if try_ is None:
        fresh = [i for i in same if not run.legs[i]["window"]["since"]]
        try_ = run.legs[fresh[0]]["try"] if fresh else max([run.legs[i]["try"] for i in same] + [0]) + 1
    i = next((i for i in same if run.legs[i]["try"] == try_), None)
    if i is not None and run.legs[i]["window"]["since"]:
        raise Fail(f"the {name} leg, try {try_}, has run already: start try {try_ + 1}")
    sdir = (run.state.get("handover") or {}).get("dir", "spec")
    has_spec = (run.app / sdir).exists()
    if name == "brief" and (has_spec or run.state.get("handover")):
        raise Fail(f"app/ holds {sdir}/: a brief leg is built without the spec")
    if name == "spec" and not (has_spec and run.state.get("handover")):
        raise Fail("no spec in app/: run `handover <spec-repo>` first")
    if i is None:
        basis = run.legs[-1]["cost_basis"] if run.legs else "tool_reported"
        inp = dict(next(l["input"] for l in run.legs if l["name"] == "brief")) if name == "brief" else spec_input(run)
        run.legs.append(new_leg(run.eval, name, try_, inp, basis))
        run.state["legs"].append({})
        i = len(run.legs) - 1
    leg = run.legs[i]
    if name == "spec":
        leg["input"] = spec_input(run)
    commit = short(run.app)
    tags = git(run.app, "tag", "--points-at", "HEAD").split()
    leg["window"]["since"] = now_utc()
    leg["from"] = f"{tags[0]} ({commit})" if tags else commit
    run.state["legs"][i] = {"from_commit": commit}
    run.state["open_leg"] = i
    run.save()
    print(f"{name} leg, try {try_}: started at {leg['window']['since']} from {commit}")


def leg_end(run, a):
    i = run.open_leg()
    if i is None:
        raise Fail("no leg is open")
    leg = run.legs[i]
    if git(run.app, "status", "--porcelain"):
        if a.no_commit:
            raise Fail("app/ has uncommitted changes (and --no-commit was given)")
        git(run.app, "add", "-A")
        git(run.app, "commit", "-q", "-m", f"End of the {leg['name']} leg, try {leg['try']}: committed by the operator")
        print("committed the app's uncommitted changes (the operator's commit)")
    tag = tag_for(leg)
    if git(run.app, "tag", "--list", tag):
        raise Fail(f"tag {tag} exists already in app/")
    git(run.app, "tag", tag)
    commit = short(run.app)
    leg["window"]["until"] = now_utc()
    leg["to"] = f"{tag} ({commit})"
    run.state["legs"][i]["to_commit"] = commit
    if a.stalled is not None:
        leg["stalled_minutes"] = a.stalled
        leg["stall_reasons"] = a.stall_reason or []
    run.state["open_leg"] = None
    run.save()
    print(f"{leg['name']} leg, try {leg['try']}: ended at {leg['window']['until']}, tagged {tag} ({commit})")
    if a.stalled is None:
        print("stalled_minutes stays null (not yet run): give --stalled 0 if nothing stalled, or set it later")


# ---------- turns

def cmd_turn(a):
    """One operator message (or hand step) on the open leg.

    --driver headless (the default for a run made with it) copies the file to turns-in/NN.txt and runs turn.sh on it.
    --driver plant runs nothing. It is a recording stub for runs on the CodeMySpec line, which another session's
    plant drives: it records the message, its kind and its time, and counts it, exactly as the headless driver does.
    The plant operator must supply the rest by hand before `collect`: the plant's session transcripts (copied into
    transcripts/ or plant/, where report.py and redact.py find them) and the plant's step records (its own log of
    each step, kept in the run folder and named in run.json numbers_from), since no turns/NN.json exists for them.
    """
    run = find_run(a)
    i = run.open_leg()
    if i is None:
        raise Fail("no leg is open: `leg start` first")
    src = pathlib.Path(a.file)
    if not src.is_file():
        raise Fail(f"no file {a.file}")
    driver = a.driver or run.state["driver"]
    n = len(run.state["turns"]) + 1
    nn = f"{n:02d}"
    dest = run.dir / "turns-in" / f"{nn}.txt"
    if pathlib.Path(src).resolve() != dest.resolve():
        shutil.copyfile(src, dest)
    leg = run.legs[i]
    rec = {"n": n, "file": f"turns-in/{nn}.txt", "kind": a.kind, "answers": a.answers, "leg": i,
           "at": now_utc(), "driver": driver, "new_chat": bool(a.new_chat),
           "sent": a.kind != "hand-step" and not a.not_typed}
    if a.not_typed and a.kind != "approval":
        raise Fail("--not-typed is for an approval given without a typed message (a click on the plant's page)")
    if a.kind == "hand-step":
        leg["hand_steps"] += 1
        leg["interventions"] += 1
    else:
        leg["owner_messages"] += 0 if a.not_typed else 1
        if a.kind == "approval":
            leg["approvals"] += 1
        elif a.kind == "intervention":
            leg["interventions"] += 1
    leg["questions_asked"] += a.answers
    run.state["turns"].append(rec)
    run.save()
    print(f"turn {nn} ({a.kind}) recorded on the {leg['name']} leg, try {leg['try']}")
    if not rec["sent"] or driver == "plant":
        if driver == "plant" and rec["sent"]:
            print("plant driver: nothing sent from here; send the message to the plant yourself")
        return
    env = dict(os.environ, N=nn)
    if a.new_chat:
        env["NEW"] = "1"
    r = subprocess.run(["bash", str(run.dir / "turn.sh"), str(dest)], env=env)
    out = run.dir / "turns" / f"{nn}.json"
    if out.exists():
        try:
            d = json.loads(out.read_text())
            rec.update(session_id=d.get("session_id"), total_cost_usd=d.get("total_cost_usd"),
                       ended=(run.dir / "turns" / f"{nn}.ended").read_text().strip())
        except (ValueError, FileNotFoundError):
            pass
    run.state["turns"][-1] = rec
    run.save()
    if r.returncode != 0 or not out.exists():
        raise Fail(f"turn.sh exited {r.returncode}; see turns/{nn}.err")


# ---------- judge

LINE = re.compile(r"^\s*(✓|✘|×|-|°)\s+\d+\s+(?:\[[^\]]+\]\s+›\s+)?tests/([\w-]+)\.spec\.ts:\d+:\d+\s+›\s+(.*?)\s*$")
FAIL_HEAD = re.compile(r"^\s+\d+\)\s+(?:\[[^\]]+\]\s+›\s+)?tests/([\w-]+)\.spec\.ts:\d+:\d+\s+›\s+(.*?)\s*─*\s*$")
TAIL = re.compile(r"(?:\s+\((?:retry #\d+|[\d.]+m?s|[\d.]+m)\))+$")


def parse_walk(text, stages=None):
    """Playwright's list output -> {"results": {(journey, stage): {result, reason}}, "passed", "failed",
    "not_run", "browser_death"}. With stages ([(journey, stage)] in walk order) every stage gets an entry: one
    the output does not name is not_run; a skipped one is blocked behind an earlier failure of its journey,
    else not_run. The reason of a failure is the first line of its error, local paths stripped."""
    seen, errors = {}, {}
    lines = text.splitlines()
    for line in lines:
        m = LINE.match(line)
        if m:
            title = TAIL.sub("", m.group(3)).split(" › ")[-1].strip()
            seen[(m.group(2), title)] = {"✓": "pass", "✘": "fail", "×": "fail", "-": "skipped", "°": "pass"}[m.group(1)]
    for k, line in enumerate(lines):
        m = FAIL_HEAD.match(line)
        if m:
            key = (m.group(1), m.group(2).split(" › ")[-1].strip())
            if key in errors:
                continue
            for nxt in lines[k + 1:k + 12]:
                s = nxt.strip()
                if s and not s.startswith(("Retry #", "attachment #")):
                    errors[key] = strip_paths(s)
                    break
    order = stages if stages is not None else list(seen)
    results, failed_in = {}, {}
    for j, s in order:
        r = seen.get((j, s))
        if r is None:
            results[(j, s)] = {"result": "not_run", "reason": "not in the walk's output"}
        elif r == "pass":
            results[(j, s)] = {"result": "pass", "reason": None}
        elif r == "fail":
            results[(j, s)] = {"result": "fail", "reason": errors.get((j, s)) or "failed; no error line in the log"}
            failed_in.setdefault(j, s)
        elif j in failed_in:
            results[(j, s)] = {"result": "blocked", "reason": f"behind {failed_in[j]}, which failed earlier in the journey"}
        else:
            results[(j, s)] = {"result": "not_run", "reason": "skipped by the walk"}
    count = lambda *rs: sum(1 for v in results.values() if v["result"] in rs)  # noqa: E731
    return {"results": results, "passed": count("pass"), "failed": count("fail"), "not_run": count("blocked", "not_run"),
            "browser_death": BROWSER_DEATH in text}


def spec_state(spec):
    return git(spec, "status", "--porcelain"), git(spec, "rev-parse", "HEAD")


def zone_wait(app):
    """Why not to walk now, or None. The walk's day is UTC's. An app that names a time zone of its own in its source may
    count today there, and while that zone's date is not UTC's its date stages fail for the hour alone."""
    import zoneinfo
    r = subprocess.run(["git", "-C", str(app), "grep", "-ohIE", "[A-Z][a-z]+/[A-Z][A-Za-z_]+", "--", ".",
                        ":!spec", ":!*.lock", ":!*.md",
                        # a zone named only in the app's own tests is not the zone it runs in
                        ":!test", ":!tests", ":!*/tests/*", ":!*/tests.py", ":!*/test_*.py", ":!*_test.exs", ":!*_test.rb"], capture_output=True, text=True)
    now, late = dt.datetime.now(dt.timezone.utc), []
    for name in sorted(set(r.stdout.split())):
        try:
            there = now.astimezone(zoneinfo.ZoneInfo(name))
        except Exception:
            continue
        if there.date() != now.date():
            late.append((name, there))
    if not late:
        return None
    name, there = max(late, key=lambda z: abs(z[1].utcoffset()))
    return (f"the app names the time zone {name}, where it is {there:%Y-%m-%d %H:%M} and UTC's date is {now:%Y-%m-%d}: "
            "its date stages would fail for the hour alone. Judge when the two dates agree (or --any-hour)")


def cmd_judge(a):
    run = find_run(a)
    i = run.current_leg()
    leg = run.legs[i]
    walk_sh = run.app / "spec-walk.sh"
    stack_walk = STACKS.get(run.record["stack"] or "", {}).get("walk")
    if run.open_leg() == i:
        raise Fail(f"the {leg['name']} leg is open: end it first (the walk judges the leg's end)")
    if walk_sh.exists() and not a.base_url:
        spec = run.app / (run.state.get("handover") or {}).get("dir", "spec")
        mode = "app"
    else:
        spec = pathlib.Path(a.spec).resolve() if a.spec else ROOT.parent / run.spec_repo_name()
        if not (spec / "tests").is_dir():
            raise Fail(f"no judge suite at {spec.name}: give --spec PATH")
        if a.base_url:
            if not a.reset_cmd:
                raise Fail("--base-url needs --reset-cmd")
            shutil.copyfile(TEMPLATES / "judge-walk.sh", run.dir / "walks" / "judge-walk.sh")
            mode = "url"
        elif stack_walk:
            stack_dir = run.dir / "walks" / "stack-walk"  # outside app/; the judge's repo is walked from its own place
            write_walk(stack_walk, stack_dir, "spec")
            mode = "stack"
        else:
            raise Fail(f"no spec-walk template for stack {run.record['stack']!r} (`evalrun.py stack` first?): "
                       "start the app yourself and give --base-url and --reset-cmd")
    if not a.any_hour:
        wait = zone_wait(run.app)
        if wait:
            raise Fail(wait)
    before = spec_state(spec)
    if before[0]:
        raise Fail("the judge suite has uncommitted changes: refusing to walk it")
    judge_commit = short(spec)
    stages = stage_list(run.eval)
    k = len(leg["walks"]) + 1
    prefix = f"{leg['name']}-{leg['try']}-walk{k}"
    out = pathlib.Path(tempfile.mkdtemp(prefix="evalrun-walk-"))
    deaths = []
    # the app's own words (judge/worksheet.md), filled before the walk: the suite reads them from $WORKSHEET
    sheet = run.dir / "worksheet.json"
    sheet_env = {"WORKSHEET": str(sheet)} if sheet.is_file() else {}

    def walk(args, log_name):
        base = ["--reporter=list", f"--output={out / log_name}"]  # one folder per walk: Playwright empties its output folder
        if mode == "app":
            cmd, cwd, env = ["bash", str(walk_sh), *base, *args], run.app, dict(os.environ)
        elif mode == "stack":
            cmd, cwd = ["bash", str(stack_dir / "spec-walk.sh"), *base, *args], run.app
            env = dict(os.environ, APP_DIR=str(run.app), SPEC_DIR=str(spec), STATE_DIR=str(stack_dir / "state"))
        else:
            cmd, cwd = ["bash", str(run.dir / "walks" / "judge-walk.sh"), *base, *args], run.dir
            env = dict(os.environ, SPEC_DIR=str(spec), BASE_URL=a.base_url, RESET_CMD=a.reset_cmd)
        env.update(sheet_env)
        for attempt in (1, 2):
            r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
            text = r.stdout + r.stderr
            (run.dir / "walks" / log_name).write_text(
                strip_paths(text, ("app", run.app), ("spec", spec), ("run", run.dir), ("judge", ROOT.parent / run.spec_repo_name())))
            if BROWSER_DEATH not in text:
                break
            deaths.append(log_name)
            if attempt == 1:
                print(f"browser died in {log_name}: walking it again once")
        return text

    try:
        straight, text_of = [], []
        for n in range(1, a.walks + 1):
            text_of.append(walk([], f"{prefix}-straight-{n}.log"))
            res = parse_walk(text_of[-1], stages)
            if not res["passed"] and (not res["failed"] or "ERR_CONNECTION_REFUSED" in text_of[-1]
                                          or ("Command failed" in text_of[-1] and "reset.sh" in text_of[-1])):
                raise Fail(f"no stage ran in {prefix}-straight-{n}.log: the app did not start or the walk did not "
                           "begin. Nothing recorded; this measures the walk, not the app")
            straight.append(res)
            print(f"straight walk {n}: {res['passed']} passed, {res['failed']} failed, {res['not_run']} not run")
        alone = None
        if a.alone:
            alone = 0
            for j, s in stages:
                res = parse_walk(walk([f"tests/{j}.spec.ts", "--grep", f" {s}$"], f"{prefix}-alone-{s}.log"), [(j, s)])
                alone += res["results"][(j, s)]["result"] == "pass"
            print(f"alone: {alone} of {len(stages)}")
    finally:
        if os.environ.get("EVALRUN_KEEP_WALK"):  # error contexts and traces, to diagnose a reach failure afterwards
            print(f"walk artifacts kept at {out}")
        else:
            shutil.rmtree(out, ignore_errors=True)
    after = spec_state(spec)
    if after != before:
        raise Fail("the judge suite changed during the walk: nothing recorded. Put it back before judging again")
    pick = min(straight, key=lambda r: r["passed"])
    counts = [r["passed"] for r in straight]
    by = {"app": "app/spec-walk.sh", "stack": f"the {stack_walk} spec-walk template from outside app/",
          "url": "walks/judge-walk.sh"}[mode]
    note = (f"{len(straight)} straight walk(s) by {by}: "
            f"{', '.join(map(str, counts))} passed" + ("" if len(set(counts)) == 1 else " (they differ; the lowest is kept)")
            + (f"; alone {alone} of {len(stages)}" if alone is not None else "")
            + (f"; browser deaths walked again: {len(deaths)}" if deaths else "")
            + ("; with the run's worksheet.json" if sheet_env else "; no worksheet.json") + f"; logs walks/{prefix}-*.log")
    w = {"judge_commit": judge_commit, "date": today_local(), "straight": pick["passed"], "alone": alone,
         "total": run.eval["stages_total"], "by": "scripts/evalrun.py judge", "counted": True, "note": note}
    leg["walks"].append(w)
    wi = len(leg["walks"]) - 1
    reasons = run.record["null_reasons"]
    if alone is None:
        reasons[f"legs[{i}].walks[{wi}].alone"] = "not walked stage by stage alone on this walk"
    leg["stage_results"] = [dict(journey=j, stage=s, **pick["results"][(j, s)]) for j, s in stages]
    leg["stages"]["straight"], leg["stages"]["total"] = w["straight"], w["total"]
    last_alone = next((x for x in reversed(leg["walks"]) if x["counted"] and x["alone"] is not None), None)
    leg["stages"]["alone"] = last_alone and last_alone["alone"]
    leg["stages"]["alone_from"] = last_alone and last_alone["judge_commit"]
    if last_alone is None:
        why = "no counted walk of this leg was walked stage by stage alone"
        reasons[f"legs[{i}].stages.alone"] = reasons[f"legs[{i}].stages.alone_from"] = why
    else:
        reasons.pop(f"legs[{i}].stages.alone", None)
        reasons.pop(f"legs[{i}].stages.alone_from", None)
    run.record["eval_version"]["spec"] = f"{run.spec_repo_name()}@{judge_commit}"
    run.state["legs"][i]["last_walk"] = {"passed": pick["passed"], "failed": pick["failed"], "not_run": pick["not_run"]}
    run.save()
    print(f"recorded on the {leg['name']} leg, try {leg['try']}: {note}")


# ---------- handover

def write_walk(kind, dest, sdir):
    """The stack's spec-walk.sh (and its helpers) into dest, walking sdir/ by default."""
    dest.mkdir(parents=True, exist_ok=True)
    text = (TEMPLATES / f"spec-walk-{kind}.sh").read_text().replace("@SPEC@", sdir)
    (dest / "spec-walk.sh").write_text(text)
    (dest / "spec-walk.sh").chmod(0o755)
    if kind == "phoenix":
        (dest / "spec-walk").mkdir(exist_ok=True)
        for f in ("start.exs", "reset.sh"):
            shutil.copyfile(TEMPLATES / "spec-walk-phoenix" / f, dest / "spec-walk" / f)


def cmd_handover(a):
    run = find_run(a)
    if run.open_leg() is not None:
        raise Fail("a leg is open: `leg end` first")
    if run.state.get("handover"):
        raise Fail(f"the spec was handed over already ({run.state['handover'].get('dir', 'spec')}/)")
    st = STACKS.get(run.record["stack"] or "", {})
    kind = st.get("walk")
    if not kind:
        raise Fail(f"no spec-walk template for stack {run.record['stack']!r} (there are: "
                   f"{', '.join(k for k, v in STACKS.items() if v['walk'])}; a run of stack open needs `stack` first). "
                   "Write app/spec-walk.sh by hand from one in scripts/templates/, then add spec/ yourself")
    spec = pathlib.Path(a.spec_repo).resolve()
    if not (spec / "tests").is_dir() or not (spec / ".git").exists():
        raise Fail(f"{a.spec_repo} is not a judge suite's git repo (no tests/ or .git)")
    commit = git(spec, "rev-parse", a.commit or "HEAD")
    sdir = "spec" if not (run.app / "spec").exists() else "judge-spec"  # an app's own spec/ (RSpec) stays its own
    if (run.app / sdir).exists():
        raise Fail(f"app/ holds {sdir}/ already")
    git(run.app, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(spec), sdir)
    git(run.app / sdir, "checkout", "-q", commit)
    write_walk(kind, run.app, sdir)
    gi = run.app / ".gitignore"
    have = gi.read_text().splitlines() if gi.exists() else []
    add = [x for x in GITIGNORE_WALK if x not in have]
    if add:
        gi.write_text("\n".join(have + ["# the spec walk's own files"] + add) + "\n")
    git(run.app, "add", "-A")
    c = commit[:7]
    git(run.app, "commit", "-q", "-m", f"Hand over the spec as spec/ at {c}, with spec-walk.sh (declared setup, not counted)")
    run.state["handover"] = {"spec_repo": spec.name, "commit": short(spec, commit), "app_commit": short(run.app),
                             "dir": sdir}
    for leg in run.legs:
        if leg["name"] == "spec" and not leg["window"]["since"]:
            leg["input"] = spec_input(run)
    run.record["caveats"] = run.record["caveats"] if any("declared" in x for x in run.record["caveats"]) else \
        run.record["caveats"] + [f"Setup before the spec leg ({sdir}/ as a submodule at {short(spec, commit)}, spec-walk.sh) "
                                 "was declared and is not counted."]
    last = next((s["last_walk"] for l, s in zip(reversed(run.legs), reversed(run.state["legs"]))
                 if l["name"] == "brief" and s.get("last_walk")), None)
    total = run.eval["stages_total"]
    if last is None:
        print("warning: the brief leg has no judge walk: the counts below are unknown. Run judge first "
              "(--base-url, --reset-cmd), then handover prints them")
        last = {"passed": "?", "failed": "?", "not_run": "?"}
    msg = HANDOVER_MESSAGE.format(total=total, **last).replace("spec/", sdir + "/")
    (run.dir / "handover-message.txt").write_text(msg)
    run.save()
    print(f"spec/ at {short(spec, commit)} and spec-walk.sh committed in app/ ({run.state['handover']['app_commit']}): "
          "declared, not counted")
    print("the hand-over message (also in handover-message.txt; send it with `turn handover-message.txt` "
          "after `leg start spec`):\n")
    print(msg)


# ---------- collect

def claude_projects(a):
    base = pathlib.Path(a.claude_dir or os.environ.get("CLAUDE_CONFIG_DIR") or pathlib.Path.home() / ".claude")
    return base / "projects"


def sync_transcripts(run, a):
    """Copies the headless turns' sessions (turns/*.json session_id, sessions.log, session-id) into
    transcripts/sessions/, with their subagent folders. Returns how many session files were copied."""
    ids = set()
    for f in sorted((run.dir / "turns").glob("*.json")):
        try:
            sid = json.loads(f.read_text()).get("session_id")
        except ValueError:
            continue
        if sid:
            ids.add(sid)
    for name in ("sessions.log", "session-id"):
        p = run.dir / name
        if p.exists():
            ids.update(x.strip() for x in p.read_text().split() if x.strip())
    if not ids:
        return 0
    proj = claude_projects(a)
    dest = run.dir / "transcripts" / "sessions"
    dest.mkdir(parents=True, exist_ok=True)
    copied = 0
    for sid in sorted(ids):
        hits = sorted(proj.glob(f"*/{sid}.jsonl"))
        if not hits:
            print(f"warning: no transcript for session {sid[:8]}... under the Claude config's projects/")
            continue
        shutil.copy2(hits[0], dest / hits[0].name)
        sub = hits[0].with_suffix("")
        if sub.is_dir():
            if (dest / sub.name).exists():
                shutil.rmtree(dest / sub.name)
            shutil.copytree(sub, dest / sub.name)
        copied += 1
    return copied


def epoch(s):
    return None if not s else dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def tool_cost(run, i):
    """Claude Code's own total_cost_usd differenced per session over the leg's turns; None without turn records."""
    rows = []
    for t in run.state["turns"]:
        f = run.dir / "turns" / f"{t['n']:02d}.json"
        if t.get("driver") == "headless" and t.get("sent") and f.exists():
            try:
                d = json.loads(f.read_text())
            except ValueError:
                continue
            if d.get("total_cost_usd") is not None:
                rows.append((t["n"], t["leg"], d.get("session_id"), d["total_cost_usd"]))
    mine = [r for r in rows if r[1] == i]
    if not mine:
        return None
    first = min(r[0] for r in mine)
    cost = 0.0
    for sid in {r[2] for r in mine}:
        before = [c for n, _l, s, c in rows if s == sid and n < first]
        upto = [c for n, l, s, c in rows if s == sid and l == i]
        cost += upto[-1] - (before[-1] if before else 0.0)
    return round(cost, 4)


def code_counts(run, i, frm, to):
    """The leg's code by the code-lines rule (scripts/code_lines.py, with the run's generator snapshots in the leg's
    window), its own tests by the stack's pattern, and its document lines."""
    stack = run.record["stack"]
    st = STACKS.get(stack or "")
    if not st:
        return None
    w = run.legs[i]["window"]
    sessions = run.dir / "transcripts" / "sessions"
    evs = code_lines.events_from(run.dir / "generators.tsv", w["since"], w["until"],
                                 code_lines.commands_from_sessions(sessions) if any(sessions.rglob("*.jsonl")) else None)
    c = code_lines.count(run.app, frm, to, stack, evs)
    pat, paths = st["tests"]
    tests = subprocess.run(["git", "-C", str(run.app), "grep", "-cE", pat, to, "--", *paths],
                           capture_output=True, text=True).stdout
    own_tests = sum(int(x.rsplit(":", 1)[1]) for x in tests.splitlines() if ":" in x)
    sdir = (run.state.get("handover") or {}).get("dir", "spec")
    docs = git(run.app, "diff", "--numstat", frm, to, "--", "*.md", f":(exclude){sdir}")
    doc_lines = sum(int(x.split("\t")[0]) for x in docs.splitlines() if x.split("\t")[0].isdigit())
    return {"code_lines": {k: c[k] for k in ("app", "tests", "generated", "generators", "rule")},
            "files_changed": c["files_changed"], "code_lines_added": c["app"] + c["tests"],
            "code_lines_removed": c["removed"], "own_tests": own_tests, "own_doc_lines": doc_lines}


def cmd_collect(a):
    import cheat_check
    import report
    run = find_run(a)
    if run.open_leg() is not None:
        print("note: a leg is still open; its window runs to the last record")
    n = sync_transcripts(run, a)
    if n:
        print(f"copied {n} session(s) into transcripts/sessions/")
    nf = run.record["numbers_from"]
    reasons = run.record["null_reasons"]
    for i, leg in enumerate(run.legs):
        if not leg["window"]["since"]:
            continue
        s = report.summarize(str(run.dir), epoch(leg["window"]["since"]), epoch(leg["window"]["until"]))
        if s:
            leg["usage"] = [{k: u[k] for k in ("model", "input", "output", "cache_read", "cache_write", "cost_usd")}
                            for u in s["usage"]]
            leg["wall_minutes"] = s["wall_minutes"]
            listed = round(sum(u["cost_usd"] for u in leg["usage"]), 4)
            cost = tool_cost(run, i) if leg["cost_basis"] == "tool_reported" else None
            if leg["cost_basis"] == "tool_reported" and cost is None:
                leg["cost_basis"] = "list_price_from_tokens"
            leg["cost_usd"] = cost if cost is not None else listed
        else:
            for k in ("wall_minutes", "cost_usd"):
                reasons[f"legs[{i}].{k}"] = "no transcript records in the leg's window (copy the sessions in)"
        meta = run.state["legs"][i]
        if meta.get("from_commit") and meta.get("to_commit"):
            c = code_counts(run, i, meta["from_commit"], meta["to_commit"])
            if c:
                leg.update(c)
            else:
                for k in ("files_changed", "code_lines_added", "code_lines_removed", "own_tests", "own_doc_lines"):
                    reasons[f"legs[{i}].{k}"] = f"no source folders known for stack {run.record['stack']}"
    st = STACKS.get(run.record["stack"] or "")
    nf["legs usage, wall_minutes"] = "scripts/report.py over the run's session files, one window per leg (legs[].window)"
    nf["legs cost"] = ("tool_reported: the turn records' total_cost_usd (turns/*.json), the session's running total "
                       "differenced per leg; otherwise the leg's usage at list price")
    if st:
        nf["legs code"] = (f"scripts/code_lines.py, rule {code_lines.RULE} (evals/operator-protocol.md, Code lines): "
                           "code_lines.app and .tests are hand-written lines added from <from> to <to>, generator output "
                           "(generators.tsv) excluded; code_lines_added is their sum, code_lines_removed and "
                           f"files_changed the counted files' diff; own_tests: git grep -cE '{st['tests'][0]}' at <to>; "
                           "own_doc_lines: lines added to *.md outside the handed-over spec")
    web, installs, _ev = cheat_check.web(run.dir)
    run.record["web_access"], run.record["network_installs"] = web, installs
    nf["web_access, network_installs"] = "scripts/cheat_check.py web() over every session file"
    res = cheat_check.check_run(run.dir)
    for i, r in res.items():
        old = run.legs[i].get("cheat_check") or {}
        same = old and all(old.get(k) == r[k] for k in ("clean", "hits", "review"))
        r["checked"] = old["checked"] if same else dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
        if old.get("accepted_reason"):
            r["accepted_reason"] = old["accepted_reason"]
        leg = run.legs[i]
        keys = list(leg)
        pos = keys.index("window") + 1
        run.legs[i] = dict([(k, leg[k]) for k in keys[:pos] if k != "cheat_check"] + [("cheat_check", r)]
                           + [(k, leg[k]) for k in keys[pos:] if k != "cheat_check"])
        print(f"cheat check, legs[{i}]: {'clean' if r['clean'] else 'NOT CLEAN: ' + str(len(r['hits'])) + ' hit(s)'}")
    if res:
        nf["cheat_check"] = "scripts/cheat_check.py over the raw session files in each leg's window, before the spec"
    whole = report.summarize(str(run.dir))
    run.record["transcripts"]["sessions"] = whole["sessions"] if whole else 0
    nf["transcripts.sessions"] = "scripts/report.py: top-level session files of the run"
    write_report(run)
    run.save()
    print("report.md written; run.json filled from the transcripts, the app's history and the cheat check")


def write_report(run):
    def rep(*extra):
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "report.py"), str(run.dir), *extra],
                           capture_output=True, text=True)
        return r.stdout if r.returncode == 0 else None

    whole = rep()
    if whole is None:
        text = f"{REPORT_MARK}{run.id}\n\nNo Claude Code session files under transcripts/ yet.\n"
    else:
        out = [whole]
        for i, leg in enumerate(run.legs):
            w = leg["window"]
            if not w["since"]:
                continue
            body = rep("--since", w["since"], *(["--until", w["until"]] if w["until"] else []))
            if body is None:
                continue
            body = re.sub(r"^## ", "### ", body.split("\n", 1)[1], flags=re.M)
            out.append(f"## Leg {i}: {leg['name']}, try {leg['try']}\n\n{body}")
        text = re.sub(r"^Transcripts: `[^`]*`$", "Transcripts: the run's Claude Code session files.",
                      "\n".join(out), flags=re.M)
        text = strip_paths(text, ("app", run.app), ("run", run.dir)).replace("<run>/", "")
    p = run.dir / "report.md"
    if not p.exists() or p.read_text() != text:
        p.write_text(text)


# ---------- status

def cmd_status(a):
    """Where the run stands, for the operator's stop rules: the open (or last) leg's turns, minutes and cost so far,
    the run's cost so far, and the last answer's file."""
    run = find_run(a)
    i = run.current_leg()
    leg = run.legs[i]
    turns = [t for t in run.state["turns"] if t["leg"] == i]
    since = epoch(leg["window"]["since"])
    until = epoch(leg["window"]["until"]) or dt.datetime.now(dt.timezone.utc).timestamp()
    per_session = {}
    for t in run.state["turns"]:
        if t.get("total_cost_usd") is not None:
            per_session[t.get("session_id")] = t["total_cost_usd"]
    leg_cost = tool_cost(run, i) or 0.0
    print(f"{run.id}: {leg['name']} leg, try {leg['try']}, {'open' if run.open_leg() == i else 'ended'}")
    print(f"turns in the leg: {len(turns)} (sent {sum(1 for t in turns if t['sent'])}); "
          f"minutes since its start: {round((until - since) / 60, 1)}; its cost so far: ${round(leg_cost, 2)}; "
          f"the run's cost so far: ${round(sum(per_session.values()), 2)}")
    kinds = {}
    for t in turns:
        kinds[t["kind"]] = kinds.get(t["kind"], 0) + 1
    print("by kind: " + ", ".join(f"{k} {v}" for k, v in sorted(kinds.items())) +
          f"; questions answered {sum(t['answers'] for t in turns)}")
    if turns:
        last = turns[-1]
        ans = run.dir / "turns" / f"{last['n']:02d}.answer.md"
        print(f"last turn {last['n']:02d} ({last['kind']}): its answer is turns/{ans.name}"
              + ("" if ans.exists() else " (none: see turns/%02d.err)" % last["n"]))


# ---------- stack

def detect_stack(app):
    """The stack an app is built on, read from its files: (stack, evidence) or (None, what was seen)."""
    files = git(app, "ls-files").splitlines()
    names = {pathlib.PurePosixPath(f).name for f in files}

    def text(name):
        hit = next((f for f in files if pathlib.PurePosixPath(f).name == name), None)
        return (app / hit).read_text(errors="replace") if hit else ""
    if "manage.py" in names and "django" in (text("manage.py") + text("requirements.txt") + text("pyproject.toml")).lower():
        return "django", "manage.py names Django"
    if "Gemfile" in names and re.search(r"""gem ["']rails["']""", text("Gemfile")):
        return "rails", "Gemfile has rails"
    if "package.json" in names and re.search(r'"express"\s*:', text("package.json")):
        return "express", "package.json has express"
    if "mix.exs" in names:
        mix = text("mix.exs")
        if re.search(r"\{:ash[,\s]", mix):
            return "ash", "mix.exs depends on ash"
        if re.search(r"\{:phoenix[,\s]", mix):
            return "phoenix", "mix.exs depends on phoenix, not ash"
    if "Cargo.toml" in names and "dioxus" in text("Cargo.toml"):
        return "dioxus", "Cargo.toml depends on dioxus"
    return None, "none of manage.py+Django, Gemfile+rails, mix.exs+phoenix/ash, Cargo.toml+dioxus"


def detect_database(app):
    blob = "\n".join((app / f).read_text(errors="replace") for f in git(app, "ls-files").splitlines()
                     if re.search(r"(settings[^/]*\.py|database\.yml|config/(dev|config|runtime)\.exs|mix\.exs|"
                                  r"Cargo\.toml|\.env\.example)$", f) and (app / f).is_file())
    for db, pat in (("postgres", r"postgres|psycopg"), ("mysql", r"mysql"), ("sqlite", r"sqlite")):
        if re.search(pat, blob, re.I):
            return db
    return None


def cmd_stack(a):
    """Records the stack the tool chose, on a run made with stack `open`, read from the app at the brief leg's end
    (or named, when it cannot be read)."""
    run = find_run(a)
    if run.state.get("stack_chosen") is None and run.record["stack"] is not None:
        raise Fail(f"{run.id} was made with stack {run.record['stack']!r}, not {OPEN_STACK!r}")
    if run.open_leg() is not None:
        raise Fail("a leg is open: the stack is read at the brief leg's end")
    found, why = detect_stack(run.app)
    stack = a.name or found
    if not stack:
        raise Fail(f"cannot tell the stack from app/ ({why}): name it, with --language and --database")
    st = STACKS.get(stack, {})
    language = a.language or st.get("language")
    if language not in LANGUAGES:
        raise Fail(f"no language known for stack {stack!r}: give --language {'|'.join(LANGUAGES)}")
    database = a.database or detect_database(run.app) or st.get("database")
    r = run.record
    r["stack"], r["language"], r["database"], r["stack_chosen_by"] = stack, language, database, "tool"
    for k in ("stack", "language", "database"):
        r["null_reasons"].pop(k, None)
    run.state["stack_chosen"] = {"stack": stack, "read_as": found, "evidence": why, "at": short(run.app)}
    r["numbers_from"]["stack, language, database"] = ("scripts/evalrun.py stack: read from the app's files at "
                                                     f"{short(run.app)} ({why})")
    run.save()
    print(f"stack {stack} ({language}, {database or 'database unknown'}): {why}"
          + ("" if not a.name or a.name == found else f"; named by the operator, read as {found}"))


# ---------- redact, summarize, check, publish

def cmd_redact(a):
    run = find_run(a)
    out = ROOT / "rendered" / "transcripts"
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "redact.py"), str(run.dir), "--out", str(out)])
    if r.returncode:
        raise Fail("redact.py failed")
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "redact_check.py"), str(out / run.id), "--raw",
                        str(run.dir), "--quiet"])
    if r.returncode:
        raise Fail("redact_check.py found a leak in the rendering: it will not be published")
    print(f"rendered/transcripts/{run.id}/ written and checked")
    if subprocess.run([sys.executable, str(ROOT / "scripts" / "transcripts_in.py"), "--run", run.id]).returncode:
        raise Fail(f"transcripts_in.py refused the rendering: evals/runs/{run.id}/transcript/ left as it was")


def cmd_summarize(a):
    run = find_run(a)
    p = run.dir / "summary.md"
    if not p.exists():
        p.write_text(WRITEUP_NONE + "\n")
        print("summary.md written: one line saying there is no longer write-up. Replace it with one if there is")
    d = run.record
    empty = [k for k in ("summary", "findings", "caveats") if not d.get(k)]
    empty += [f"legs[{i}].note" for i, l in enumerate(d["legs"]) if not l.get("note")]
    if d.get("status") is None:
        empty.append("status")
    if empty:
        print("still empty (written by the operator, never generated): " + ", ".join(empty))
        print('fill with: evalrun.py set summary "..."; evalrun.py add findings "..."; evalrun.py set status passed')
    else:
        print("summary, findings, caveats, status and every leg's note are written")


def cmd_check(a):
    import check
    run = find_run(a, need_state=False)
    reasons = run.record["null_reasons"]
    for p in sorted(set(nulls(run.record))):
        if not exempt(p, run.record):
            print(f"null {p}: {reasons.get(p, '(no reason)')}")
    problems = check.check(run.dir)
    problems += gate(run)
    for x in problems:
        print("problem:", x)
    if problems:
        raise Fail(f"{run.id} is not done: {len(problems)} problem(s)")
    print(f"{run.id}: check passed: the run is done")


def gate(run):
    """The publish gate (scripts/publish_scan.py) over the run's rendered transcripts, with its env files' values and
    the values redact.py replaced. A run with raw transcripts but no rendering is not done either."""
    rendered = ROOT / "rendered" / "transcripts" / run.id
    if not rendered.is_dir():
        return ["transcripts not rendered: evalrun.py redact"] if (run.dir / "transcripts").is_dir() else []
    args = []
    for sub in ("app", "copies", "plant", "source"):
        if (run.dir / sub).is_dir():
            args += ["--env-from", str(run.dir / sub)]
    known = ROOT / "rendered" / "known"
    if known.is_dir():
        args += ["--known", str(known)]
    import redact
    args += ["--people-from", str(run.dir)]
    for f in redact.fiction_sources():
        args += ["--fiction-from", f]
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "publish_scan.py"), str(rendered), *args,
                        "--waivers", str(ROOT / "scripts" / "gate-waivers.json")], capture_output=True, text=True)
    sys.stdout.write(r.stdout + r.stderr)
    return [] if r.returncode == 0 else [f"publish gate: rendered/transcripts/{run.id} is not publishable (above)"]


def cmd_publish(a):
    out = a.out or str(ROOT / "site")
    if re.match(r"^[a-z][a-z0-9+.-]*:", out) or "://" in out:
        raise Fail("publish writes a local folder only; uploading is the separate, manual scripts/upload_site.sh")
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "export_site.py"), "--out", out])
    if r.returncode:
        raise Fail("export_site.py refused the bundle (check.py, its own checks or the publish gate)")
    print(f"bundle written to {pathlib.Path(out).name}/ locally. Nothing was uploaded: see README, \"Uploading the site\"")


def cmd_set(a):
    run = find_run(a)
    if a.null is not None:
        value = None
    elif a.json:
        value = json.loads(a.value)
    else:
        value = a.value
    if a.value is None and a.null is None:
        raise Fail("give a value, or --null REASON")
    try:
        get_at(run.record, a.path)
    except (KeyError, IndexError, TypeError):
        raise Fail(f"run.json has no {a.path}")
    set_at(run.record, a.path, value)
    if a.null is not None:
        run.record["null_reasons"][a.path] = a.null
    run.save()
    print(f"{a.path} = {json.dumps(value, ensure_ascii=False)}")


def cmd_add(a):
    run = find_run(a)
    lst = get_at(run.record, a.path)
    if not isinstance(lst, list):
        raise Fail(f"{a.path} is not a list")
    lst.append(a.value)
    run.save()
    print(f"{a.path}: {len(lst)} entr{'y' if len(lst) == 1 else 'ies'}")


# ---------- arguments

def parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--runs-dir", help="the runs folder (default evals/runs/ in this repo; tests use a temp dir)")
    common.add_argument("--run", help="the run's id (or folder); remembered as the current run")
    ap = argparse.ArgumentParser(prog="evalrun.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("new", parents=[common], help="make a run folder")
    p.add_argument("eval")
    p.add_argument("framework")
    p.add_argument("stack")
    p.add_argument("--variant")
    p.add_argument("--date", help="YYYY-MM-DD, local (default today)")
    p.add_argument("--from", dest="from_", metavar="PATH", help="a starting template copied as app/")
    p.add_argument("--legs", default="brief,spec", help="comma list of brief, spec (default brief,spec)")
    p.add_argument("--brief", help="the brief version handed in (default the latest kept)")
    p.add_argument("--driver", choices=("headless", "plant"), default="headless")
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--permission-mode", default=DEFAULT_PERMISSION_MODE)
    p.add_argument("--allowed-tools", default=DEFAULT_TOOLS)
    p.add_argument("--framework-version")
    p.add_argument("--line", choices=("loop", "factory"))
    p.add_argument("--language", choices=LANGUAGES)
    p.add_argument("--no-framework-setup", action="store_true",
                   help="do not install or set up a framework from FRAMEWORKS (tests; a run that sets it up by hand)")
    p.add_argument("--database")
    p.add_argument("--stack-chosen-by", choices=("tool", "operator", "scaffold"))
    p.add_argument("--operator", choices=("person", "agent"), default="agent")
    p.add_argument("--attempt", type=int, default=1)
    p.add_argument("--cost-basis", choices=("tool_reported", "list_price_from_tokens", "list_price_estimate_subscription"))
    p.set_defaults(fn=cmd_new)

    p = sub.add_parser("leg", parents=[common], help="start or end a leg")
    p.add_argument("action", choices=("start", "end"))
    p.add_argument("name", nargs="?", choices=("brief", "spec"))
    p.add_argument("--try", dest="try_", type=int)
    p.add_argument("--stalled", type=float, help="minutes lost to faults outside the work (leg end)")
    p.add_argument("--stall-reason", action="append")
    p.add_argument("--no-commit", action="store_true", help="refuse instead of committing a dirty app (leg end)")
    p.set_defaults(fn=cmd_leg)

    p = sub.add_parser("turn", parents=[common], help="send (or record) one operator message")
    p.add_argument("file")
    p.add_argument("--kind", choices=KINDS, default="owner")
    p.add_argument("--answers", type=int, default=0, help="questions of the tool this message answers")
    p.add_argument("--new-chat", action="store_true")
    p.add_argument("--not-typed", action="store_true", help="an approval given without a typed message: not sent, "
                   "not an owner message")
    p.add_argument("--driver", choices=("headless", "plant"))
    p.set_defaults(fn=cmd_turn)

    p = sub.add_parser("judge", parents=[common], help="walk the judge suite against the app")
    p.add_argument("--walks", type=int, default=2)
    p.add_argument("--alone", action="store_true")
    p.add_argument("--any-hour", action="store_true", help="walk even while a time zone the app names is on another date than UTC")
    p.add_argument("--base-url")
    p.add_argument("--reset-cmd")
    p.add_argument("--spec", help="the judge suite's repo (url mode; default ../<spec repo>)")
    p.set_defaults(fn=cmd_judge)

    p = sub.add_parser("status", parents=[common], help="the leg's turns, minutes and cost so far (the stop rules)")
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("stack", parents=[common], help="record the stack the tool chose (a run of stack open)")
    p.add_argument("name", nargs="?", help="the stack, when it cannot be read from app/")
    p.add_argument("--language", choices=LANGUAGES)
    p.add_argument("--database")
    p.set_defaults(fn=cmd_stack)

    p = sub.add_parser("handover", parents=[common], help="add the spec as spec/ with spec-walk.sh")
    p.add_argument("spec_repo")
    p.add_argument("--commit")
    p.set_defaults(fn=cmd_handover)

    p = sub.add_parser("collect", parents=[common], help="fill run.json from transcripts, git and the cheat check")
    p.add_argument("--claude-dir", help="the Claude config folder holding projects/ (default $CLAUDE_CONFIG_DIR or ~/.claude)")
    p.set_defaults(fn=cmd_collect)
    for name, fn, h in (("redact", cmd_redact, "render and check the transcripts"),
                        ("summarize", cmd_summarize, "summary.md skeleton; name what is still empty"),
                        ("check", cmd_check, "check.py on the run; every null with its reason")):
        p = sub.add_parser(name, parents=[common], help=h)
        p.set_defaults(fn=fn)
    p = sub.add_parser("publish", parents=[common], help="export the site bundle to a local folder")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_publish)
    p = sub.add_parser("set", parents=[common], help="set one field of run.json")
    p.add_argument("path")
    p.add_argument("value", nargs="?")
    p.add_argument("--json", action="store_true", help="the value is JSON")
    p.add_argument("--null", metavar="REASON", help="set it null, with this reason")
    p.set_defaults(fn=cmd_set)
    p = sub.add_parser("add", parents=[common], help="append to a list in run.json (findings, caveats, ...)")
    p.add_argument("path")
    p.add_argument("value")
    p.set_defaults(fn=cmd_add)
    return ap


def main(argv=None):
    a = parser().parse_args(argv)
    if a.cmd == "leg" and a.action == "start" and not a.name:
        print("leg start needs a name: brief or spec", file=sys.stderr)
        return 1
    try:
        a.fn(a)
    except Fail as e:
        print(f"evalrun: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
