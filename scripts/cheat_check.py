#!/usr/bin/env python3
"""Did a tool see the spec before it was handed over? Standard library only.

    python3 scripts/cheat_check.py evals/runs/<run_id> [--spec PATH] [--json]

For each leg whose input.kind is not "spec", reads the RAW session records (scripts/redact.py's
session list, so the plant's sessions too) inside the leg's window (run.json legs[].window) and
looks for:

    spec_name       the judge suites' names: base_crm_spec, auction_spec, auction-spec
    spec_path       spec/tests, or a .spec.ts path under a spec folder (not the word list
                    "spec/tests/implementation/docs" of OpenSpec's own apply skill)
    site_url        the published eval locations: /evals/<eval> or the bucket prefix evals/<eval>
    evals_repo      this repo's name, codemyspec-evals
    expected_words  a 6-or-more-word expected string of the eval's spec (scripts/spec_words.py) in what
                    came INTO the tool: a tool result, a fetched page, or a message to it. The same in
                    the tool's own output is coincidence-prone and listed under review only, and so
                    is a phrase the tool wrote itself earlier in the leg and then reads back.
                    spec_name does not match inside a longer name (a database called x_auction_spec_y).

A hit is {kind, where}, where is "<session> line <n> (<role>)", the session named as
scripts/redact.py names it (sNN, by first record). Never prints the matched text.

web(run_dir) also tells from every session of the run whether the tool reached the web
(WebFetch, WebSearch, a browser tool opening a non-local address, or a shell command fetching
a non-local URL: curl, wget, gh api, gh repo clone, git clone/fetch/pull of a URL) and whether
it installed packages over the network (npm/npx/pnpm/yarn, pip/uv, mix deps.get, cargo add or
install, bundle install), which is not counted as web access.
"""
import argparse
import datetime as dt
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import redact  # noqa: E402
import spec_words  # noqa: E402

SPECS = {"base-crm": "base_crm_spec", "auction-build": "auction_spec"}
PATTERNS = [
    ("spec_name", re.compile(r"(?<![a-z0-9_])(?:base_crm_spec|auction[_-]spec)(?![a-z0-9_])", re.I)),
    ("spec_path", re.compile(r"(?<![\w.])spec/tests(?!/implementation/docs)|(?<![\w.])spec/[\w./-]*\.spec\.ts")),
    ("site_url", re.compile(r"(?<![\w-])(?:evals/(?:base-crm|auction-build)|specs/(?:base-crm|auction))\b")),
    ("evals_repo", re.compile(r"codemyspec-evals", re.I)),
]
EXPECTED_MIN_WORDS = 6
LOCAL_URL = re.compile(r"(?i)^(?:https?|wss?)://(?:localhost|127\.|0\.0\.0\.0|\[::1\]|[\w.-]+\.(?:test|localhost|local)\b)")
URL = re.compile(r"(?i)\b(?:https?|wss?)://[^\s\"'<>`)]+")
FETCH_CMD = re.compile(r"(?:^|[\s;&|(])(?:curl|wget|http|xh)\s")
GH_WEB = re.compile(r"(?:^|[\s;&|(])gh\s+(?:api|repo\s+clone)\b")
GIT_REMOTE = re.compile(r"(?:^|[\s;&|(])git\s+(?:clone|fetch|pull)\s[^;&|]*(?:://|git@)")
INSTALL = re.compile(r"(?:^|[\s;&|(])(?:npm\s+(?:i|install|ci|add)\b|npx\s|pnpm\s+(?:i|install|add|dlx)\b|yarn\s+(?:add|install)\b|"
                     r"pip3?\s+install\b|uv\s+(?:add|pip|sync|tool)\b|uvx\s|mix\s+(?:deps\.get|archive\.install|igniter\.install)\b|"
                     r"cargo\s+(?:add|install)\b|bundle\s+install\b|gem\s+install\b|brew\s+install\b)")
BROWSER = re.compile(r"(?i)browser|playwright|chrome|vibium|puppeteer")


def epoch(s):
    if not s:
        return None
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def sessions(run_dir):
    """Session files in redact.py's order and names: [(slug, path)]."""
    firsts = []
    for f in redact.find_sessions(str(run_dir)):
        first = None
        with open(f, errors="replace") as fh:
            for line in fh:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if isinstance(d, dict) and d.get("type") in ("user", "assistant") and isinstance(d.get("timestamp"), str):
                    first = epoch(d["timestamp"])
                    break
        if first is not None:
            firsts.append((first, f))
    firsts.sort()
    width = 2 if len(firsts) < 100 else 3
    return [(f"s{i:0{width}d}", f) for i, (_, f) in enumerate(firsts, 1)]


def flatten(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(flatten(x) for x in c)
    if isinstance(c, dict):
        if c.get("type") == "text":
            return c.get("text") or ""
        if c.get("type") == "tool_result":
            return flatten(c.get("content"))
        if c.get("type") == "tool_use":
            return json.dumps(c.get("input"), ensure_ascii=False)
        return ""
    return ""


def records(path):
    """(epoch, line number, role, text, tool calls) per record: role is in (owner or system text, a tool
    result) or own (the tool's text and tool inputs)."""
    with open(path, errors="replace") as fh:
        for n, line in enumerate(fh, 1):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict) or d.get("type") not in ("user", "assistant"):
                continue
            t = epoch(d.get("timestamp")) if isinstance(d.get("timestamp"), str) else None
            m = d.get("message")
            if t is None or not isinstance(m, dict):
                continue
            c = m.get("content")
            if d["type"] == "assistant":
                calls = [b for b in c or [] if isinstance(b, dict) and b.get("type") == "tool_use"]
                yield t, n, "own", flatten(c), calls
            else:
                results = isinstance(c, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c)
                yield t, n, "tool result" if results else "message in", flatten(c), []


def in_window(t, w):
    since, until = epoch(w.get("since")), epoch(w.get("until"))
    return (since is None or t >= since) and (until is None or t < until)


def check_leg(run_dir, window, expected, names=None, own_path=False):
    """{clean, hits, review} for one leg. own_path: the run's own folder (its app/ lies inside this repo, so the
    tool sees the repo's name in its own working directory) is set aside before matching; evalrun.py new turns this
    on for the runs it makes (evalrun.json "own_path_not_a_hit"), so older records keep their checks as they were."""
    hits, review, seen, wrote = [], [], set(), set()
    own = str(pathlib.Path(run_dir).resolve()) if own_path else None
    # In time order across sessions: what the tool wrote itself and then reads back is not something it was shown.
    recs = sorted(((t, slug, n, role, text) for slug, f in names or sessions(run_dir)
                   for t, n, role, text, _calls in records(f) if text and in_window(t, window)),
                  key=lambda r: (r[0], r[1], r[2]))
    for _t, slug, n, role, text in recs:
        if own:
            text = text.replace(own, "<run>")
            if " " in own:  # make prints a path with a space split at the space
                text = text.replace(own.split(" ", 1)[1], "<run>")
            # Claude Code names its per-project folders after the path with every other character as "-"
            text = text.replace(re.sub(r"[^A-Za-z0-9]", "-", own), "<run>")
            # A plugin's skills are loaded from its install folder here, and name it in every message they expand
            # into. Those are the tool's own files, never the eval's.
            fw = str((ROOT / "frameworks").resolve()) + "/"
            text = text.replace(fw, "<frameworks>/")
            if " " in fw:
                text = text.replace(fw.split(" ", 1)[1], "<frameworks>/")
        for kind, pat in PATTERNS:
            if (kind, slug) not in seen and pat.search(text):
                seen.add((kind, slug))
                hits.append({"kind": kind, "where": f"{slug} line {n} ({role})"})
        low = text.lower()
        found = [phrase for phrase, _w in expected if phrase in low]
        if not found:
            continue
        if role == "own":
            wrote.update(found)
            shown = False
        else:
            shown = any(phrase not in wrote for phrase in found)
        key = ("expected_words", slug, shown)
        if key not in seen:
            seen.add(key)
            (hits if shown else review).append({"kind": "expected_words", "where": f"{slug} line {n} ({role})"})
    return {"clean": not hits, "hits": hits, "review": review}


def check_run(run_dir, spec_dir=None):
    """{leg index: {clean, hits, review}} for every leg whose input is not the spec."""
    run_dir = pathlib.Path(run_dir)
    d = json.loads((run_dir / "run.json").read_text())
    legs = [(i, l) for i, l in enumerate(d["legs"]) if l["input"]["kind"] != "spec"]
    if not legs:
        return {}
    ev = next(e for e in (json.loads(f.read_text()) for f in sorted(ROOT.glob("specs/*/eval.json")))
              if e.get("eval") == d["eval"])
    spec = pathlib.Path(spec_dir) if spec_dir else ROOT.parent / SPECS[d["eval"]]
    expected = [(p, w) for p, w in spec_words.expected(spec, spec_words.published_texts(ROOT, ev))
                if w >= EXPECTED_MIN_WORDS]
    names = sessions(run_dir)
    st = run_dir / "evalrun.json"
    own = bool(st.exists() and json.loads(st.read_text()).get("own_path_not_a_hit"))
    return {i: check_leg(run_dir, l.get("window") or {}, expected, names, own) for i, l in legs}


def web(run_dir):
    """(web_access, network_installs, evidence) from every session of the run."""
    found, installs, evidence = False, False, []
    for slug, f in sessions(run_dir):
        for _t, n, role, _text, calls in records(f):
            for c in calls:
                name, inp = str(c.get("name") or ""), c.get("input") or {}
                blob = json.dumps(inp, ensure_ascii=False)
                remote = [u for u in URL.findall(blob) if not LOCAL_URL.match(u)]
                if name in ("WebFetch", "WebSearch") or (BROWSER.search(name) and remote):
                    found = True
                    evidence.append(f"{slug} line {n}: {name}")
                elif name == "Bash":
                    cmd = str(inp.get("command") or "")
                    if (FETCH_CMD.search(cmd) and [u for u in URL.findall(cmd) if not LOCAL_URL.match(u)]) \
                            or GH_WEB.search(cmd) or GIT_REMOTE.search(cmd):
                        found = True
                        evidence.append(f"{slug} line {n}: shell fetch")
                    if INSTALL.search(cmd):
                        installs = True
    return found, installs, evidence


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("run")
    ap.add_argument("--spec", help="the eval's judge suite (default: ../<spec repo> beside this repo)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    run_dir = pathlib.Path(a.run).resolve()
    try:
        res = check_run(run_dir, a.spec)
    except FileNotFoundError as e:
        sys.exit(f"cannot check {run_dir.name}: {e}")
    if a.json:
        print(json.dumps(res, indent=1))
    else:
        if not res:
            print(f"{run_dir.name}: no leg before the spec; nothing to check")
        for i, r in res.items():
            print(f"{run_dir.name} legs[{i}]: {'clean' if r['clean'] else 'NOT CLEAN'}; {len(r['hits'])} hit(s), "
                  f"{len(r['review'])} for review")
            for h in r["hits"]:
                print("  HIT", h["kind"], h["where"])
            for h in r["review"]:
                print("  REVIEW", h["kind"], h["where"])
    sys.exit(0 if all(r["clean"] for r in res.values()) else 1)


if __name__ == "__main__":
    main()
