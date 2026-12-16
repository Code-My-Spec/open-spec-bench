#!/usr/bin/env python3
"""The standard run report for a drill on the factory line.

Two commands, standard library only:

    python3 run_report.py collect APP --factory DIR --projects DIR [--since ISO]
        Copies every record of a drill into APP/drill/ (one folder per attempt) and
        writes the derived files: brief.md, interviews.md, timeline.csv,
        attempts/N/transcripts/index.csv, travelers.json, redactions.txt.

    python3 run_report.py APP [--attempt N]
        Reads APP/drill/ and APP's git history and prints the report's tables
        (time, tokens and estimated dollars, code, interviews, evidence) as Markdown.

APP is the app the drill built (a git repo). DIR for --factory is the plant's folder
(factory.json, state/factory.db, logs/, attempt-N/ for earlier attempts). DIR for
--projects is the claude command's projects folder (~/.claude/projects or wherever
CLAUDE_CONFIG_DIR points); the transcripts are the folders named after APP and its
work copies. --since (local time, ISO) drops transcripts last written before it.
"""
import argparse
import collections
import csv
import datetime as dt
import io
import json
import os
import pathlib
import re
import shutil
import sqlite3
import subprocess
import sys

# --- prices, US dollars per million tokens ------------------------------------------
# Cache writes are priced at 1.25x input: an assumption (the 5-minute cache-write rate).
CACHE_WRITE_MULT = 1.25
PRICES = {
    "claude-sonnet-5-5": {"input": 2.00, "output": 10.00, "cache_read": 0.10},
    "claude-opus-5-5": {"input": 4.00, "output": 20.00, "cache_read": 0.20},
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50, "cache_read": 0.01},
    "claude-fable-5-2": {"input": 8.00, "output": 40.00, "cache_read": 0.20},
}

# --- credentials --------------------------------------------------------------------
SECRET_PATTERNS = [
    (re.compile(r'(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}'), r'\1<redacted>'),
    (re.compile(r'(Authorization:\s*)[^\s"\\]+(\s+[^\s"\\]+)?'), r'\1<redacted>'),
    (re.compile(r'((?:access_token|refresh_token|client_secret)\\?"?\s*[:=]\s*\\?"?)[^"\\\s,&}]{4,}'), r'\1<redacted>'),
    (re.compile(r'\bsk-[A-Za-z0-9_-]{16,}'), '<redacted sk- key>'),
    (re.compile(r'\bghp_[A-Za-z0-9]{20,}'), '<redacted ghp_ token>'),
    (re.compile(r'\bgithub_pat_[A-Za-z0-9_]{20,}'), '<redacted github_pat_ token>'),
]
NEVER_COPY = re.compile(r'(oauth|credential|secret).*\.json$', re.I)

# --- how the line's agent steps announce themselves in a transcript ------------------
BRIEF_MARKERS = [
    ("triaging its reported issues", "triage", "product_manager"),
    ("A message has come for you, from", "message", "product_manager"),
    ("You are the project manager for one repository", "resolve", "manager"),
    ("the one who writes its story and journey files", "interview", "product_manager"),
    ("You write one test for the next stage", "specify", "qa"),
    ("You are the coder on one", "work", "coder"),
    ("You review one", "review", "reviewer"),
]
WORK_RE = re.compile(r"(?:This work is|It is about the work) `([^`]+)`")

# --- time categories ----------------------------------------------------------------
CATEGORY = {
    "triage": "triage (product manager)",
    "interview": "interview (product manager)",
    "message": "interview (product manager)",
    "owner_wait": "waiting on the owner: interview answers",
    "approve": "waiting on the owner: approval",
    "copy": "setting up the work copy",
    "specify": "QA test writing",
    "work": "coding",
    "run": "test run",
    "certify": "certify",
    "review": "review",
    "demo": "demo",
    "promote": "merge",
    "ci": "merge",
    "resolve": "manager resolving a stop",
    "idle": "between steps and works (line hand-off)",
}
STEP_EVENTS = {"copy", "interview", "specify", "work", "run", "certify", "review", "demo", "approve", "promote", "ci"}


def local(ts):
    return dt.datetime.fromtimestamp(ts).strftime("%H:%M:%S")


def iso_to_ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def mmss(sec):
    sec = int(round(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def mins(sec):
    return f"{sec / 60:.1f}"


def user_scrub(text):
    """Replaces the home folder's user name in text this script writes."""
    name = pathlib.Path.home().name
    return text.replace(name, "<user>") if name else text


def redact(text):
    hits = collections.Counter()
    for rx, rep in SECRET_PATTERNS:
        text, n = rx.subn(rep, text)
        if n:
            hits[rx.pattern[:40]] += n
    return text, hits


def copy_redacted(src, dst, log):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if NEVER_COPY.search(src.name):
        log.append(f"{src}: not copied (credential file)")
        return
    try:
        text = src.read_text()
    except UnicodeDecodeError:
        shutil.copy2(src, dst)
        return
    text, hits = redact(text)
    dst.write_text(text)
    shutil.copystat(src, dst)
    for pat, n in hits.items():
        log.append(f"{dst}: {n} value(s) after /{pat}/ replaced with <redacted>")


# --- reading transcripts ------------------------------------------------------------
def read_transcript(path):
    """Splits one claude transcript into agent-step segments with their token usage."""
    segs, cur, usage_by_id, cost_state = [], None, {}, None
    for line in open(path):
        try:
            j = json.loads(line)
        except ValueError:
            continue
        t = j.get("type")
        if t == "cost-state":
            cost_state = j
        if t == "user" and isinstance(j.get("message", {}).get("content"), str):
            c = j["message"]["content"]
            for marker, step, role in BRIEF_MARKERS:
                if marker in c:
                    m = WORK_RE.search(c, c.find(marker))
                    cur = {"step": step, "role": role, "work": m.group(1) if m else "?",
                           "start": iso_to_ts(j["timestamp"]), "end": iso_to_ts(j["timestamp"]), "ids": []}
                    segs.append(cur)
                    break
        if t == "assistant" and cur is not None:
            msg = j["message"]
            if msg.get("model") == "<synthetic>" or not msg.get("usage"):
                continue
            cur["end"] = iso_to_ts(j["timestamp"])
            mid = msg.get("id") or j.get("requestId")
            u = msg["usage"]
            prev = usage_by_id.get(mid)
            if prev is None:
                cur["ids"].append(mid)
            if prev is None or u.get("output_tokens", 0) >= prev[1].get("output_tokens", 0):
                usage_by_id[mid] = (msg.get("model"), u)
    for s in segs:
        tot = collections.Counter()
        for mid in s["ids"]:
            model, u = usage_by_id[mid]
            tot["requests"] += 1
            tot["input"] += u.get("input_tokens", 0)
            tot["cache_write"] += u.get("cache_creation_input_tokens", 0)
            tot["cache_write_1h"] += (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens", 0)
            tot["cache_read"] += u.get("cache_read_input_tokens", 0)
            tot["output"] += u.get("output_tokens", 0)
            tot["model:" + str(model)] += 1
        s["tokens"] = tot
        s["models"] = sorted(k[6:] for k in tot if k.startswith("model:"))
        del s["ids"]
    return segs, cost_state


def price(tok, model):
    p = PRICES.get(model)
    if not p:
        return None
    return (tok["input"] * p["input"] + tok["cache_write"] * p["input"] * CACHE_WRITE_MULT
            + tok["cache_read"] * p["cache_read"] + tok["output"] * p["output"]) / 1e6


def seg_cost(s):
    if len(s["models"]) != 1:
        return None
    return price(s["tokens"], s["models"][0])


# --- collect ------------------------------------------------------------------------
def export_travelers(db):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rows = [json.loads(b) for (b,) in con.execute("select body from travelers order by key")]
    orders = [k for (k,) in con.execute("select key from orders")]
    con.close()
    rows.sort(key=lambda t: (t.get("position") or 0, t["key"]))
    return {"travelers": rows, "orders": orders}


def first_at(travelers):
    ats = [e["at"] for t in travelers for e in t["evidence"]]
    return min(ats) if ats else None


def collect(args):
    app = pathlib.Path(args.app).resolve()
    fac = pathlib.Path(args.factory).resolve()
    out = app / "drill"
    log = []
    attempts = []  # (number, source folder, factory.db, sessions folder, analysis folder)
    for d in sorted(fac.glob("attempt-*"), key=lambda p: int(p.name.split("-")[1])):
        attempts.append((int(d.name.split("-")[1]), d, d / "factory.db", d / "sessions", None))
    n = len(attempts) + 1
    attempts.append((n, fac, fac / "state" / "factory.db", app / ".git" / "factory" / "sessions",
                     app / ".git" / "factory" / "analysis"))

    starts = {}
    for num, src, db, sess, analysis in attempts:
        dst = out / "attempts" / str(num)
        data = export_travelers(db)
        starts[num] = first_at(data["travelers"])
        (dst).mkdir(parents=True, exist_ok=True)
        (dst / "travelers.json").write_text(user_scrub(json.dumps(data, indent=1)) + "\n")
        for p in sorted((src / "logs" / "steps").glob("*.log")):
            copy_redacted(p, dst / "steps" / p.name, log)
        for name in ("serve.log", "work.log"):
            if (src / "logs" / name).exists():
                copy_redacted(src / "logs" / name, dst / name, log)
        if sess.exists():
            for p in sorted(sess.glob("*.json")):
                copy_redacted(p, dst / "sessions" / p.name, log)
        if analysis and analysis.exists():
            for p in sorted(analysis.rglob("*")):
                if p.is_file():
                    copy_redacted(p, dst / "analysis" / p.relative_to(analysis), log)
    if (fac / "factory.json").exists():
        copy_redacted(fac / "factory.json", out / "factory.json", log)

    # transcripts: the folders the claude command named after the app and its work copies
    mangled = re.sub(r"[^A-Za-z0-9]", "-", str(app))
    since = dt.datetime.fromisoformat(args.since).timestamp() if args.since else 0
    order = sorted(starts.items())
    found = collections.defaultdict(list)
    for folder in sorted(pathlib.Path(args.projects).glob(mangled + "*")):
        for f in sorted(folder.glob("*.jsonl")):
            if f.stat().st_mtime < since:
                continue
            segs, _ = read_transcript(f)
            if not segs:
                continue
            t0 = segs[0]["start"]
            num = order[0][0]
            for k, s in order:
                if s is not None and t0 >= s - 120:
                    num = k
            found[num].append((f, segs))
    for num, items in found.items():
        dst = out / "attempts" / str(num) / "transcripts"
        steplogs = collections.defaultdict(list)
        for p in (out / "attempts" / str(num) / "steps").glob("*.log"):
            steplogs[p.name.split("-")[0]].append((p.stat().st_mtime, p.name))
        segrefs = collections.defaultdict(list)
        rows = []
        for f, segs in items:
            role = segs[0]["role"]
            works = []
            for s in segs:
                if s["work"] not in works:
                    works.append(s["work"])
            label = "pm" if role == "product_manager" else role
            wpart = works[0] if len(works) == 1 else "all-works"
            name = f"{dt.datetime.fromtimestamp(segs[0]['start']).strftime('%H%M%S')}-{label}-{wpart}-{f.stem[:8]}.jsonl"
            copy_redacted(f, dst / name, log)
            for i, s in enumerate(segs):
                segrefs[s["step"]].append((s["end"], name, i))
                rows.append([name, f.name, i + 1, s["work"], s["step"], s["role"], local(s["start"]), local(s["end"]),
                             mmss(s["end"] - s["start"]), s["tokens"]["requests"], s["tokens"]["input"],
                             s["tokens"]["cache_write"], s["tokens"]["cache_read"], s["tokens"]["output"],
                             ";".join(s["models"]), ""])
        # match step logs to segments of the same step, in order of finishing
        for step, refs in segrefs.items():
            logs = sorted(steplogs.get(step, []))
            refs.sort()
            if len(logs) == len(refs):
                for (_, name, i), (_, logname) in zip(refs, logs):
                    for r in rows:
                        if r[0] == name and r[2] == i + 1:
                            r[-1] = logname
        rows.sort(key=lambda r: (r[6], r[0]))
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["file", "original_file", "segment", "work", "step", "role", "start_local", "end_local",
                    "duration", "requests", "input", "cache_write", "cache_read", "output", "model", "step_log"])
        w.writerows(rows)
        (dst / "index.csv").write_text(user_scrub(buf.getvalue()))

    run = load_run(app)
    write_derived(app, run)
    (out / "redactions.txt").write_text(user_scrub("\n".join(log) + "\n") if log else "nothing redacted\n")
    print(f"collected into {out}; {len(log)} redaction line(s)")


# --- loading the records folder -----------------------------------------------------
def load_run(app):
    app = pathlib.Path(app).resolve()
    out = app / "drill"
    run = {"app": app, "attempts": {}}
    for d in sorted((out / "attempts").iterdir(), key=lambda p: int(p.name)):
        num = int(d.name)
        data = json.loads((d / "travelers.json").read_text())
        segs = []
        for f in sorted((d / "transcripts").glob("*.jsonl")):
            s, cost_state = read_transcript(f)
            for x in s:
                x["file"] = f.name
            segs.extend(s)
            if cost_state:
                run.setdefault("cost_state", collections.Counter())[num] += cost_state.get("totalCostUSD", 0)
        segs.sort(key=lambda s: s["start"])
        run["attempts"][num] = {"dir": d, "travelers": data["travelers"], "segments": segs}
    run["last"] = max(run["attempts"])
    return run


def attempt_window(a):
    ats = [e["at"] for t in a["travelers"] for e in t["evidence"]]
    ats += [s["start"] for s in a["segments"]] + [s["end"] for s in a["segments"]]
    return min(ats), max(ats)


def timeline(a):
    """Every step of every work, in order, with start, end, role and verdict."""
    rows = []
    segs = a["segments"]
    for t in a["travelers"]:
        ev = t["evidence"]
        prev = None
        seen = set()
        for e in ev:
            name = e["name"]
            if name == "arrived":
                prev = prev if prev is not None and e["station"] == "landed" else e["at"]
                continue
            if name not in STEP_EVENTS:
                continue
            key = (name, e["at"], e["station"])
            if key in seen:
                continue
            seen.add(key)
            start = prev if prev is not None else e["at"]
            role = {"copy": "copy", "interview": "product_manager", "specify": "qa", "work": "coder",
                    "run": "recipe", "certify": "recipe", "review": "reviewer", "demo": "recipe",
                    "approve": "owner", "promote": "merge", "ci": "wait"}[name]
            note = (e["note"] or "").split("\n")[0][:120]
            if name == "specify":
                part = [x for x in ev if x["name"] == "part" and x["at"] == e["at"]]
                if part:
                    note = f"stage {part[0]['pointer']} test committed: {part[0]['verdict']}"
            row = {"work": t["key"], "station": e["station"], "step": name, "role": role, "start": start,
                   "end": e["at"], "verdict": e["verdict"], "note": note}
            if name == "interview":
                rows.extend(split_interview(row, [s for s in segs if s["work"] == t["key"] and
                                                  s["role"] == "product_manager" and start - 5 <= s["start"] <= e["at"] + 5]))
            else:
                rows.append(row)
            prev = e["at"]
            if name == "promote" and e["station"] == "specify":
                prev = None  # a new station starts with its own arrival
    # agent steps with no traveler of their own (triage, the manager resolving a stop)
    covered = {(r["work"], r["step"]) for r in rows}
    for s in segs:
        if s["step"] in ("triage", "resolve") or (s["work"], "interview") not in covered and s["step"] in ("interview", "message"):
            rows.append({"work": s["work"], "station": "-", "step": s["step"], "role": s["role"], "start": s["start"],
                         "end": s["end"], "verdict": "", "note": "from the transcript only"})
    rows.sort(key=lambda r: (r["start"], r["end"]))
    return rows


def split_interview(row, segs):
    """Cuts an interview into the product manager's turns and the waits on the owner."""
    if not segs:
        return [dict(row, step="interview")]
    out, t = [], row["start"]
    for i, s in enumerate(segs):
        if s["start"] > t + 1 and i > 0:
            out.append(dict(row, step="owner_wait", role="owner", start=t, end=s["start"], verdict="answered", note=""))
            t = s["start"]
        end = s["end"] if i < len(segs) - 1 else row["end"]
        out.append(dict(row, step=s["step"], start=t, end=end, verdict="asked" if i < len(segs) - 1 else row["verdict"],
                        note="" if i < len(segs) - 1 else row["note"]))
        t = end
    return out


def write_derived(app, run):
    out = pathlib.Path(app) / "drill"
    a = run["attempts"][run["last"]]
    # timeline.csv: every attempt
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["attempt", "work", "station", "step", "role", "start_local", "end_local", "duration", "verdict", "note"])
    for num, at in sorted(run["attempts"].items()):
        for r in timeline(at):
            w.writerow([num, r["work"], r["station"], r["step"], r["role"], local(r["start"]), local(r["end"]),
                        mmss(r["end"] - r["start"]), r["verdict"], r["note"]])
    (out / "timeline.csv").write_text(user_scrub(buf.getvalue()))
    # brief.md: what the counted attempt's intake was handed, from its transcript
    brief = None
    for f in sorted((a["dir"] / "transcripts").glob("*.jsonl")):
        for line in open(f):
            if "What was asked for" not in line:
                continue
            j = json.loads(line)
            c = j.get("message", {}).get("content")
            if j.get("type") != "user" or not isinstance(c, str):
                continue
            m = re.search(r"What was asked for, in the words of whoever asked:\\n\\n(.*?)\\n\\n\\nThis work is", c)
            if m:
                brief = json.loads('"' + m.group(1) + '"')
                break
        if brief:
            break
    if brief:
        (out / "brief.md").write_text(user_scrub(
            "# The brief as handed in (attempt %d)\n\nTaken word for word from the product manager's first intake "
            "request in `attempts/%d/transcripts/`. It matches the intake traveler's note in "
            "`attempts/%d/travelers.json`: %s.\n\n---\n\n%s\n" % (
                run["last"], run["last"], run["last"],
                "yes" if any(t["key"] == "intake" and t["note"].strip() == brief.strip() for t in a["travelers"]) else "no",
                brief.strip())))
    # interviews.md
    rounds = interview_rounds(a)
    lines = [f"# Interview rounds (attempt {run['last']})", "",
             "Each round: the work, the round number, when it was asked and answered (local time), the question "
             "exactly as the product manager put it, and the owner's answer exactly as it came back. Taken from "
             f"`attempts/{run['last']}/sessions/product_manager.json`, timed from the transcripts.", ""]
    for r in rounds:
        lines += [f"## {r['work']}, round {r['round']}", "",
                  f"Asked {r['asked']}, answered {r['answered']} (owner took {r['wait']}).", "",
                  f"**Question: {r['title']}**", "", r["body"], "",
                  f"Recommended answer: {r['recommended']}. Options: {', '.join(r['options'])}.", "",
                  f"Guide for the chat (not shown to the owner): {r['guide']}", "",
                  "**Owner's answer:**", "", "> " + r["answer"].replace("\n", "\n> "), ""]
    (out / "interviews.md").write_text(user_scrub("\n".join(lines)))


def lua_field(src, key):
    m = re.search(key + r'\s*=\s*\[\[(.*?)\]\]', src, re.S)
    if m:
        return m.group(1)
    m = re.search(key + r'\s*=\s*"((?:[^"\\]|\\.)*)"', src, re.S)
    return m.group(1).replace('\\"', '"') if m else ""


def interview_rounds(a):
    sess = a["dir"] / "sessions" / "product_manager.json"
    if not sess.exists():
        return []
    msgs = json.loads(sess.read_text())["messages"]
    asks, answers = [], {}
    for m in msgs:
        if m["role"] == "assistant":
            for c in m["content"]:
                if c.get("type") == "tool_use":
                    script = c["input"].get("script", "") if isinstance(c["input"], dict) else ""
                    if "ask_questions({" in script:
                        work = re.search(r'work\s*=\s*"([^"]+)"', script).group(1)
                        opts = re.search(r'options\s*=\s*\{([^}]*)\}', script)
                        asks.append({"work": work, "title": lua_field(script, "title"), "body": lua_field(script, "body"),
                                     "recommended": lua_field(script, "recommended"), "guide": lua_field(script, "guide"),
                                     "options": re.findall(r'"([^"]*)"', opts.group(1)) if opts else []})
        elif isinstance(m["content"], str):
            mm = re.search(r"The person answered round (\d+):\n\n(.*?)\n(.*?)\n\nIt is about the work `([^`]+)`",
                           m["content"], re.S)
            if mm:
                answers.setdefault(mm.group(4), []).append((int(mm.group(1)), mm.group(3).strip()))
    # times from the transcripts: asked = the reply that called ask_questions, answered = the message's arrival
    asked_at, answered_at = collections.defaultdict(list), collections.defaultdict(list)
    for f in sorted((a["dir"] / "transcripts").glob("*.jsonl")):
        for line in open(f):
            if '"type":"assistant"' in line.replace(" ", "") and "ask_questions({" in line:
                j = json.loads(line)
                w = re.search(r'ask_questions\(\{\s*work\s*=\s*\\*"([^"\\]+)', line)
                if w:
                    asked_at[w.group(1)].append(iso_to_ts(j["timestamp"]))
            elif "The person answered round" in line:
                j = json.loads(line)
                if j.get("type") == "user":
                    w = re.search(r"It is about the work `([^`]+)`", line)
                    asked = re.search(r"The person answered round (\d+)", line)
                    if w:
                        answered_at[w.group(1)].append((int(asked.group(1)), iso_to_ts(j["timestamp"])))
    out, count = [], collections.Counter()
    for ask in asks:
        w = ask["work"]
        count[w] += 1
        rnd = count[w]
        ans = dict(answers.get(w, [])).get(rnd, "(no answer recorded)")
        t_ask = sorted(set(asked_at[w]))
        t_ask = [t for i, t in enumerate(t_ask) if i == 0 or t - t_ask[i - 1] > 2]
        a_t = t_ask[rnd - 1] if len(t_ask) >= rnd else None
        b_t = dict(answered_at[w]).get(rnd)
        out.append(dict(ask, round=rnd, answer=ans, asked=local(a_t) if a_t else "?",
                        answered=local(b_t) if b_t else "?",
                        wait=mmss(b_t - a_t) if a_t and b_t else "?", wait_s=(b_t - a_t) if a_t and b_t else None))
    return out


# --- report -------------------------------------------------------------------------
def md_table(headers, rows):
    s = "| " + " | ".join(headers) + " |\n|" + "|".join("---" for _ in headers) + "|\n"
    for r in rows:
        s += "| " + " | ".join(str(x) for x in r) + " |\n"
    return s


def money(x):
    return "unpriced" if x is None else f"${x:,.2f}"


def tok_row(label, segs):
    t = collections.Counter()
    cost, unpriced = 0.0, False
    for s in segs:
        t.update({k: v for k, v in s["tokens"].items() if not k.startswith("model:")})
        c = seg_cost(s)
        if c is None:
            unpriced = True
        else:
            cost += c
    return [label, f"{t['input']:,}", f"{t['cache_write']:,}", f"{t['cache_read']:,}", f"{t['output']:,}",
            f"{t['requests']:,}", money(cost) + (" (part unpriced)" if unpriced else "")], t, cost


TOK_HEAD = ["", "input", "cache write", "cache read", "output", "requests", "est. cost"]


def git(app, *args):
    return subprocess.run(["git", "-C", str(app), *args], capture_output=True, text=True, check=True).stdout


def area(path):
    if path.startswith(".code_my_spec/"):
        return "spec files (.code_my_spec)"
    if path.startswith("lib/") and "_web/" in path or path.startswith("lib/") and path.split("/")[1].endswith("_web.ex"):
        return "lib: web code"
    if path.startswith("lib/"):
        return "lib: app code"
    if path.startswith("test/"):
        return "tests"
    if path.startswith("priv/repo/migrations/") or path.startswith("priv/resource_snapshots/"):
        return "migrations and snapshots"
    return "other"


AREAS = ["lib: app code", "lib: web code", "tests", "migrations and snapshots", "spec files (.code_my_spec)", "other"]


def numstat(app, a, b):
    by = collections.defaultdict(lambda: [0, 0, 0])
    for line in git(app, "diff", "--numstat", a, b).splitlines():
        add, rem, path = line.split("\t", 2)
        if add == "-":
            continue
        x = by[area(path)]
        x[0] += int(add)
        x[1] += int(rem)
        x[2] += 1
    return by


def count_tests(app, rev):
    out = subprocess.run(["git", "-C", str(app), "grep", "-cE", '^[[:space:]]*test "', rev, "--", "test"],
                         capture_output=True, text=True).stdout
    return sum(int(l.rsplit(":", 1)[1]) for l in out.splitlines() if l.strip())


def report(args):
    run = load_run(args.app)
    app = run["app"]
    last = args.attempt or run["last"]
    a = run["attempts"][last]
    out = []
    P = out.append

    # ---- time
    rows = timeline(a)
    w0, w1 = attempt_window(a)
    P(f"## Time (attempt {last})\n")
    P(f"Run window: first record {local(w0)}, last record {local(w1)}: {mins(w1 - w0)} minutes.\n")
    per_work = []
    for t in a["travelers"]:
        ats = [e["at"] for e in t["evidence"]]
        ws = [s for s in a["segments"] if s["work"] == t["key"]]
        start = min(ats + [s["start"] for s in ws])
        land = [e["at"] for e in t["evidence"] if e["name"] == "landed"]
        stages = len([e for e in t["evidence"] if e["name"] == "part"])
        owner = sum(r["end"] - r["start"] for r in rows if r["work"] == t["key"] and r["role"] == "owner")
        per_work.append([t["key"], t["kind"], local(start), local(max(land)) if land else "-",
                         mins((max(land) if land else max(ats)) - start), mins(owner), t["state"]])
    for s in a["segments"]:
        if s["step"] == "triage":
            per_work.insert(0, [s["work"], "triage", local(s["start"]), "-", mins(s["end"] - s["start"]), "0.0", "done"])
    P(md_table(["work", "kind", "start", "last merge", "minutes", "of which owner", "state"], per_work))
    cat = collections.Counter()
    for r in rows:
        cat[CATEGORY.get(r["step"], r["step"])] += r["end"] - r["start"]
    accounted = sum(cat.values())
    cat[CATEGORY["idle"]] += (w1 - w0) - accounted
    P("\nTime by step type (sums of step durations; a step starts when the one before it in its work ended):\n")
    P(md_table(["step type", "minutes", "share"],
               [[k, mins(v), f"{100 * v / (w1 - w0):.0f}%"] for k, v in sorted(cat.items(), key=lambda kv: -kv[1])]
               + [["total (run window)", mins(w1 - w0), "100%"]]))
    agent = collections.Counter()
    for s in a["segments"]:
        agent[s["role"]] += s["end"] - s["start"]
    P("\nAgent time from the transcripts (first request to last reply of each step), by role:\n")
    P(md_table(["role", "minutes", "steps"],
               [[r, mins(v), sum(1 for s in a["segments"] if s["role"] == r)] for r, v in sorted(agent.items())]))

    # ---- tokens
    P("\n## Tokens and estimated dollars\n")
    P(f"Prices per million tokens: claude-sonnet-5-5 ${PRICES['claude-sonnet-5-5']['input']:.2f} input, "
      f"${PRICES['claude-sonnet-5-5']['output']:.2f} output, ${PRICES['claude-sonnet-5-5']['cache_read']:.2f} cache read, "
      f"cache write at {CACHE_WRITE_MULT}x input (an assumption).\n")
    att_rows, grand = [], []
    totals = {}
    for num, at in sorted(run["attempts"].items()):
        r, t, c = tok_row(f"attempt {num}" + (" (counted)" if num == last else " (failed)"), at["segments"])
        att_rows.append(r)
        grand.extend(at["segments"])
        totals[num] = (t, c)
    r, t, c = tok_row("all attempts", grand)
    att_rows.append(r)
    totals["all"] = (t, c)
    P(md_table(TOK_HEAD, att_rows))
    models = sorted({m for s in grand for m in s["models"]})
    P(f"\nModels named in the transcripts: {', '.join(models)}.\n")
    for key, label in (("work", "work"), ("step", "step type"), ("role", "role")):
        groups = collections.OrderedDict()
        for s in a["segments"]:
            groups.setdefault(s[key], []).append(s)
        P(f"\nAttempt {last} by {label}:\n")
        P(md_table([label] + TOK_HEAD[1:], [tok_row(k, v)[0] for k, v in groups.items()]))
    t3, _ = totals[last]
    one_h = t3["cache_write_1h"]
    P(f"\nCache writes in attempt {last}: {t3['cache_write']:,} tokens, of which {one_h:,} were one-hour cache writes. "
      f"Priced at 2x input instead of {CACHE_WRITE_MULT}x, attempt {last} would cost "
      f"{money(totals[last][1] + one_h * 2.0 * (2.0 - CACHE_WRITE_MULT) / 1e6)}.\n")
    if run.get("cost_state"):
        P("The claude command's own running cost figure (last `cost-state` line of each transcript, summed): "
          + ", ".join(f"attempt {k} ${v:.2f}" for k, v in sorted(run["cost_state"].items())) + ".\n")

    # ---- code
    P("\n## Code\n")
    lands = []
    for tr in a["travelers"]:
        for e in tr["evidence"]:
            if e["name"] == "landed" and e["pointer"]:
                lands.append((e["at"], tr["key"], e["pointer"]))
    lands.sort()
    first_land = lands[0][2]
    base = git(app, "rev-parse", first_land + "^1").strip()
    head = lands[-1][2]
    P(f"Base: `{git(app, 'log', '-1', '--format=%h %s', base).strip()}`. Head: `{git(app, 'log', '-1', '--format=%h %s', head).strip()}`.\n")
    tot = numstat(app, base, head)
    P(md_table(["area", "lines added", "lines removed", "files"],
               [[k, tot[k][0], tot[k][1], tot[k][2]] for k in AREAS if k in tot]
               + [["total", sum(v[0] for v in tot.values()), sum(v[1] for v in tot.values()),
                   sum(v[2] for v in tot.values())]]))
    tests_base, tests_head = count_tests(app, base), count_tests(app, head)
    P(f"\nTests (`test \"` lines under test/): {tests_base} in the base, {tests_head} at the head, {tests_head - tests_base} added.\n")
    # per work: from the main tip before its first landing to its last landing
    by_work = collections.OrderedDict()
    for at_, key, sha in lands:
        by_work.setdefault(key, []).append(sha)
    prev = base
    rows_w = []
    lib_total = tot["lib: app code"][0] + tot["lib: web code"][0]
    stage_total = 0
    for key, shas in by_work.items():
        d = numstat(app, prev, shas[-1])
        jt = len([l for l in git(app, "diff", "--name-only", "--diff-filter=A", prev, shas[-1], "--", "test").splitlines()])
        nst = len([e for tr in a["travelers"] if tr["key"] == key for e in tr["evidence"] if e["name"] == "part"])
        stage_total += nst
        rows_w.append([key, nst, d["lib: app code"][0], d["lib: web code"][0], d["tests"][0],
                       d["migrations and snapshots"][0], d["spec files (.code_my_spec)"][0], jt])
        prev = shas[-1]
    P(md_table(["work", "stages", "lib app +", "lib web +", "tests +", "migrations +", "spec +", "test files added"], rows_w))
    cost3 = totals[last][1]
    P(f"\nDerived: {lib_total} lines added under lib/ ({stage_total} stages). "
      f"Per 100 lib lines: {money(cost3 * 100 / lib_total)} and {(w1 - w0) / 60 * 100 / lib_total:.1f} minutes. "
      f"Per stage: {money(cost3 / stage_total)} and {(w1 - w0) / 60 / stage_total:.1f} minutes "
      f"(attempt {last} estimate and run window).\n")

    # ---- interviews
    P("\n## Interviews\n")
    rounds = interview_rounds(a)
    rw = collections.OrderedDict()
    for r in rounds:
        rw.setdefault(r["work"], []).append(r)
    P(md_table(["work", "rounds", "answers", "owner wait"],
               [[k, len(v), " / ".join(x["answer"].split(".")[0] for x in v),
                 " + ".join(x["wait"] for x in v)] for k, v in rw.items()]))
    waits = [r["wait_s"] for r in rounds if r["wait_s"] is not None]
    P(f"\n{len(rounds)} rounds; the owner's answers took {mins(sum(waits))} minutes in all.\n")

    # ---- evidence
    P("\n## Evidence\n")
    ev_rows = []
    for tr in a["travelers"]:
        for e in tr["evidence"]:
            if e["name"].endswith("_results") and e["pointer"]:
                kind = e["name"][:-8]
                ptr = pathlib.Path(e["pointer"])
                folder = a["dir"] / "analysis" / (ptr.parent.name if ptr.name == kind else ptr.name) / kind
                if folder.exists():
                    meta = json.loads((folder / "meta.json").read_text())
                    results = 0
                    for sf in folder.glob("*.sarif"):
                        results += sum(len(r_.get("results", [])) for r_ in json.loads(sf.read_text())["runs"])
                    files = sorted(p.name for p in folder.iterdir())
                    ev_rows.append([tr["key"], local(e["at"]), kind, e["verdict"],
                                    "; ".join(f"{k}: `{v}`" for k, v in meta.get("analyzer_calls", {}).items()),
                                    results, ", ".join(files)])
                else:
                    ev_rows.append([tr["key"], local(e["at"]), kind, e["verdict"], "folder missing", "-", "-"])
    P(md_table(["work", "at", "check", "verdict", "commands", "findings", "files"], ev_rows))
    used = {pathlib.Path(e["pointer"]).parent.name for tr in a["travelers"] for e in tr["evidence"]
            if e["name"].endswith("_results")}
    extra = sorted(p.name for p in (a["dir"] / "analysis").iterdir() if p.name not in used) \
        if (a["dir"] / "analysis").exists() else []
    if extra:
        P(f"\n{len(extra)} analysis folders no traveler points at (the test runs behind the QA steps' red checks):\n")
        rows_x = []
        for name in extra:
            for sub in sorted((a["dir"] / "analysis" / name).iterdir()):
                meta = json.loads((sub / "meta.json").read_text())
                res = []
                for sf in sub.glob("*.sarif"):
                    for r_ in json.loads(sf.read_text())["runs"]:
                        res += [x["message"]["text"].split("\n")[0][:90] for x in r_.get("results", [])]
                at_ = max(v["at"] for v in meta["analyzers"].values())
                rows_x.append([name[:10], local(iso_to_ts(at_)), sub.name,
                               ", ".join(f"{k} exit {v['exit']}" for k, v in meta["analyzers"].items()),
                               "; ".join(res) or "none"])
        rows_x.sort(key=lambda r: r[1])
        P(md_table(["folder", "at", "tree", "analyzers", "findings (first line)"], rows_x))
    print("\n".join(out))


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "collect":
        ap = argparse.ArgumentParser(prog="run_report.py collect")
        ap.add_argument("cmd")
        ap.add_argument("app")
        ap.add_argument("--factory", required=True)
        ap.add_argument("--projects", required=True)
        ap.add_argument("--since")
        collect(ap.parse_args())
    else:
        ap = argparse.ArgumentParser(prog="run_report.py")
        ap.add_argument("app")
        ap.add_argument("--attempt", type=int)
        report(ap.parse_args())


if __name__ == "__main__":
    main()
