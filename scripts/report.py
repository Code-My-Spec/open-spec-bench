#!/usr/bin/env python3
"""The standard report for any run with Claude Code transcripts. Standard library only.

    python3 scripts/report.py RUN [--app PATH --base REV [--head REV]] [--since T --until T] [--json]

RUN is a run folder (its transcripts/ is read: transcripts/sessions/ when present)
or any directory of Claude Code session .jsonl files, searched recursively.
Files under a subagents/ folder count as subagent sessions.

Prints Markdown: wall and active time, tokens and list-price dollars by model,
sessions, prompts, tool calls, and with --app, lines added by top-level folder
and commits in BASE..HEAD.

Cost comes from each answer's usage record, once per message id (a message is
written once per content block; the record with the most output is kept). A
resumed headless session's json total_cost_usd is a running total, so it is
shown only for comparison, never added up.

--since/--until (ISO times, UTC unless an offset is given) keep only records
inside the window, so one leg of a run can be counted on its own. --json prints
the time and token figures as JSON instead of Markdown (summarize() returns the same).
"""
import argparse
import collections
import datetime as dt
import glob
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_report import PRICES, CACHE_WRITE_MULT, md_table  # noqa: E402

CACHE_WRITE_1H_MULT = 2.0  # one-hour cache writes; checked against Claude Code's own costUSD
# A prompt (input + cache read + cache write) over the threshold is priced at a multiple of every rate.
LONG_PROMPT = {"claude-haiku-5-5": (100_000, 5.0)}
IDLE = 300  # seconds; a longer gap between any two records is not active time
NOT_TYPED = ("<task-notification>", "<local-command-", "<command-stdout>", "[Request interrupted", "Caveat: ")


def ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def utc(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")


def hm(sec):
    m = int(round(sec / 60))
    return f"{m // 60} h {m % 60:02d} min ({sec / 60:.1f} min)"


def root_of(path):
    t = os.path.join(path, "transcripts")
    if os.path.isdir(t):
        path = t
    s = os.path.join(path, "sessions")
    return (s if os.path.isdir(s) else path), path


def is_session(path):
    with open(path, errors="replace") as f:
        for i, line in enumerate(f):
            if i > 200:
                break
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("sessionId") and d.get("type") in ("user", "assistant"):
                return True
    return False


def read(files, sroot, since=None, until=None):
    usage = {}  # message id -> (model, usage, folder)
    tools, times, prompts = {}, [], []
    sessions = collections.Counter()
    for f in files:
        sub = "/subagents/" in f or os.path.basename(f).startswith("agent-")
        rel = os.path.relpath(f, sroot)
        folder = rel.split(os.sep)[0] if os.sep in rel else "."
        sessions[(folder, sub)] += 1
        for line in open(f, errors="replace"):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            if since is not None or until is not None:
                t = ts(d["timestamp"]) if isinstance(d.get("timestamp"), str) else None
                if t is None or (since is not None and t < since) or (until is not None and t > until):
                    continue
            if isinstance(d.get("timestamp"), str) and d.get("type") in ("user", "assistant"):
                times.append(ts(d["timestamp"]))
            m = d.get("message")
            if not isinstance(m, dict):
                continue
            if d.get("type") == "assistant":
                if m.get("model") == "<synthetic>":
                    continue
                for b in m.get("content") or []:
                    if isinstance(b, dict) and b.get("type") == "tool_use":
                        tools[b.get("id") or (d.get("uuid"), len(tools))] = b.get("name")
                u = m.get("usage")
                if u:
                    k = m.get("id") or d.get("requestId") or d.get("uuid")
                    prev = usage.get(k)
                    if prev is None or (u.get("output_tokens") or 0) >= (prev[1].get("output_tokens") or 0):
                        usage[k] = (m.get("model"), u, folder)
            elif d.get("type") == "user" and not sub and not d.get("isMeta") and not d.get("isSidechain") \
                    and not d.get("isCompactSummary"):
                c = m.get("content")
                texts = [c] if isinstance(c, str) else [b.get("text", "") for b in c or []
                                                         if isinstance(b, dict) and b.get("type") == "text"]
                if texts and not any(texts[0].lstrip().startswith(p) for p in NOT_TYPED):
                    prompts.append((d.get("timestamp"), texts[0]))
    return usage, tools, times, prompts, sessions


FIELDS = ["input", "cache_write_5m", "cache_write_1h", "cache_read", "output"]


def tokens_of(u):
    w1h = (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
    return {"input": u.get("input_tokens") or 0,
            "cache_write_5m": (u.get("cache_creation_input_tokens") or 0) - w1h,
            "cache_write_1h": w1h,
            "cache_read": u.get("cache_read_input_tokens") or 0,
            "output": u.get("output_tokens") or 0}


def dollars(t, model):
    """One request's list price; None for a model with no price."""
    p = PRICES.get(model)
    if not p:
        return None
    over, mult = LONG_PROMPT.get(model, (None, 1.0))
    prompt = t["input"] + t["cache_read"] + t["cache_write_5m"] + t["cache_write_1h"]
    mult = mult if over is not None and prompt > over else 1.0
    return mult * (t["input"] * p["input"] + t["cache_write_5m"] * p["input"] * CACHE_WRITE_MULT
            + t["cache_write_1h"] * p["input"] * CACHE_WRITE_1H_MULT
            + t["cache_read"] * p["cache_read"] + t["output"] * p["output"]) / 1e6


def money(x):
    return "unpriced" if x is None else f"${x:,.2f}"


def token_table(groups):
    """groups: label -> {model -> Counter}. One row per label, priced per model."""
    rows, total_cost, total = [], 0.0, collections.Counter()
    for label, per in groups:
        t, cost, unpriced = collections.Counter(), 0.0, False
        for model, c in per.items():
            t.update(c)
            cost += c["usd"]
            unpriced = unpriced or c["unpriced"] > 0
        total.update(t)
        total_cost += cost
        rows.append([label, f"{t['requests']:,}", f"{t['input']:,}", f"{t['cache_write_5m'] + t['cache_write_1h']:,}",
                     f"{t['cache_read']:,}", f"{t['output']:,}", money(cost) + (" (part unpriced)" if unpriced else "")])
    return rows, total, total_cost


def session_files(run):
    sroot, troot = root_of(run)
    files = sorted(f for f in glob.glob(os.path.join(sroot, "**", "*.jsonl"), recursive=True) if is_session(f))
    return files, sroot, troot


def summarize(run, since=None, until=None):
    """Time and tokens of RUN (optionally inside a window, epoch seconds) as a dict; None when no records."""
    files, sroot, _ = session_files(run)
    usage, tools, times, prompts, sessions = read(files, sroot, since, until)
    if not times:
        return None
    times.sort()
    by_model = collections.defaultdict(collections.Counter)
    unpriced = False
    for model, u, _folder in usage.values():
        t = tokens_of(u)
        x = dollars(t, model)
        unpriced = unpriced or x is None
        t["usd"], t["requests"] = x or 0.0, 1
        by_model[model].update(t)
    models = []
    for m, c in sorted(by_model.items(), key=lambda kv: str(kv[0])):
        models.append({"model": m, "requests": c["requests"], "input": c["input"], "output": c["output"],
                       "cache_read": c["cache_read"], "cache_write": c["cache_write_5m"] + c["cache_write_1h"],
                       "cost_usd": round(c["usd"], 4)})
    return {"first": utc(times[0]), "last": utc(times[-1]),
            "wall_minutes": round((times[-1] - times[0]) / 60, 1),
            "active_minutes": round(sum(b - x for x, b in zip(times, times[1:]) if b - x <= IDLE) / 60, 1),
            "sessions": sum(n for (_f, sub), n in sessions.items() if not sub),
            "subagent_sessions": sum(n for (_f, sub), n in sessions.items() if sub),
            "prompts": len(prompts), "tool_calls": len(tools),
            "usage": models, "cost_usd": round(sum(c["usd"] for c in by_model.values()), 4),
            "unpriced": unpriced}


def when(s):
    return None if s is None else ts(s if ("+" in s[10:] or s.endswith("Z")) else s + "Z")


def git(app, *args):
    return subprocess.run(["git", "-C", app, *args], capture_output=True, text=True, check=True).stdout


def main():
    ap = argparse.ArgumentParser(prog="report.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("run")
    ap.add_argument("--app")
    ap.add_argument("--base")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--since")
    ap.add_argument("--until")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if bool(a.app) != bool(a.base):
        ap.error("--app and --base go together")
    since, until = when(a.since), when(a.until)
    if a.json:
        print(json.dumps(summarize(a.run, since, until), indent=2))
        return
    files, sroot, troot = session_files(a.run)
    if not files:
        sys.exit(f"no Claude Code session files under {sroot}")
    usage, tools, times, prompts, sessions = read(files, sroot, since, until)
    if not times:
        sys.exit("no records in that window")
    out = []
    P = out.append
    P(f"# Report: {os.path.basename(os.path.abspath(a.run))}\n")
    P(f"Transcripts: `{sroot}`\n")
    if since is not None or until is not None:
        P(f"Window: {utc(since) if since else 'start'} to {utc(until) if until else 'end'} (records outside it left out)\n")

    # time
    times.sort()
    active = sum(b - x for x, b in zip(times, times[1:]) if b - x <= IDLE)
    P("## Time\n")
    P(md_table(["", "value"], [
        ["first record", utc(times[0])], ["last record", utc(times[-1])],
        ["wall", hm(times[-1] - times[0])],
        [f"active (gaps over {IDLE // 60} min left out)", hm(active)]]))

    # sessions and prompts
    top = sum(n for (f, sub), n in sessions.items() if not sub)
    subs = sum(n for (f, sub), n in sessions.items() if sub)
    said = sorted(glob.glob(os.path.join(troot, "turns", "*.said.txt")))
    P("## Sessions and messages\n")
    rows = [["session files", f"{top} top-level, {subs} subagent, in {len({f for f, _ in sessions})} folder(s)"],
            ["prompts in top-level sessions", f"{len(prompts)} (user turns that are not tool results, "
                                              "background-task notices, compaction summaries or command output)"]]
    if said:
        rows.append(["operator messages (turns/*.said.txt)", str(len(said))])
    P(md_table(["", "count"], rows))
    if not said:
        P("Prompts are whatever drove the session: a person, a turn script, or for loop and factory runs the loop itself.\n")

    # tokens
    by_model = collections.defaultdict(collections.Counter)
    by_folder = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    for model, u, folder in usage.values():
        t = tokens_of(u)
        x = dollars(t, model)
        t["usd"], t["unpriced"], t["requests"] = x or 0.0, int(x is None), 1
        by_model[model].update(t)
        by_folder[folder][model].update(t)
    head = ["", "requests", "input", "cache write", "cache read", "output", "list price"]
    rows, total, cost = token_table([(str(m), {m: c}) for m, c in sorted(by_model.items(), key=lambda kv: str(kv[0]))])
    rows.append(["**total**", f"{total['requests']:,}", f"{total['input']:,}",
                 f"{total['cache_write_5m'] + total['cache_write_1h']:,}", f"{total['cache_read']:,}",
                 f"{total['output']:,}", f"**{money(cost)}**"])
    P("## Tokens and cost by model\n")
    P(md_table(head, rows))
    P("List price per million tokens: " + "; ".join(
        f"{m} {p['input']:.2f} in, {p['output']:.2f} out, {p['cache_read']:.2f} cache read" for m, p in PRICES.items())
      + f"; cache writes {CACHE_WRITE_MULT}x input (5 min) and {CACHE_WRITE_1H_MULT}x input (1 h); "
      + "; ".join(f"{m} prompts over {n:,} tokens at {k}x" for m, (n, k) in LONG_PROMPT.items()) + ".\n")
    if len(by_folder) > 1:
        rows, _, _ = token_table(sorted(by_folder.items()))
        P("### By session folder\n")
        P(md_table(["folder"] + head[1:], rows))
    reported = []
    for f in sorted(glob.glob(os.path.join(troot, "turns", "*.json"))):
        try:
            c = json.load(open(f)).get("total_cost_usd")
        except (ValueError, AttributeError):
            continue
        if c is not None:
            reported.append((os.path.basename(f), c))
    if reported:
        P("Headless json `total_cost_usd` per turn (each is the session's running total, so the last is the run's): "
          + ", ".join(f"{n} ${c:,.2f}" for n, c in reported) + ".\n")

    # tools
    P("## Tool calls\n")
    tc = collections.Counter(tools.values())
    P(md_table(["tool", "calls"], [[str(k), f"{v:,}"] for k, v in tc.most_common()] + [["**total**", f"**{sum(tc.values()):,}**"]]))

    # code
    if a.app:
        rng = f"{a.base}..{a.head}"
        by = collections.defaultdict(lambda: [0, 0, 0])
        for line in git(a.app, "diff", "--numstat", a.base, a.head).splitlines():
            add, rem, path = line.split("\t", 2)
            if add == "-":
                continue
            x = by[path.split("/")[0] if "/" in path else "(root files)"]
            x[0] += int(add)
            x[1] += int(rem)
            x[2] += 1
        rows = [[k, f"{v[0]:,}", f"{v[1]:,}", str(v[2])] for k, v in sorted(by.items(), key=lambda kv: -kv[1][0])]
        rows.append(["**total**", f"**{sum(v[0] for v in by.values()):,}**", f"{sum(v[1] for v in by.values()):,}",
                     str(sum(v[2] for v in by.values()))])
        P(f"## Code, {rng} in `{a.app}`\n")
        P(f"Commits: {git(a.app, 'rev-list', '--count', rng).strip()}\n")
        P(md_table(["top-level folder", "lines added", "lines removed", "files"], rows))
    print("\n".join(out))


if __name__ == "__main__":
    main()
