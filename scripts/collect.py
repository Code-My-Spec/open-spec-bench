#!/usr/bin/env python3
"""Regenerates results.csv and the README's headline table from evals/runs/*/run.json.

Reads both shapes: v1 (README) and v2 (SCHEMA.md, "schema": 2). A v2 record is
flattened to the v1 columns by from_v2(); it is checked by scripts/check.py, not here. A v2
record written by scripts/evalrun.py reads the same as one rebuilt by scripts/migrate_v2.py;
while evalrun.py is still filling it (a null whose reason is "not yet run") its status shows
as "running".

Usage: python3 scripts/collect.py   (standard library only)
"""
import csv
import json
import pathlib
import sys

from labels import label

ROOT = pathlib.Path(__file__).resolve().parent.parent
REQUIRED = ["eval", "system", "stack", "variant", "date", "status", "stages_passed", "stages_total",
            "minutes", "cost_usd", "interventions", "model", "source_dir", "notes"]
STATUSES = {"passed", "failed", "partial", "running", "not-recorded", "scored", "thrown-away"}
COLUMNS = ["run", "eval", "system", "stack", "variant", "date", "status", "stages_passed", "stages_total",
           "minutes", "cost_usd", "interventions", "operator_messages", "score", "model", "numbers_from", "source_dir"]
START, END = "<!-- results:start -->", "<!-- results:end -->"


def from_v2(d):
    """The v1 columns of a v2 record: stages and totals from the legs counted in totals,
    score from the brief leg (straight run, brief alone)."""
    legs = d["legs"]
    counted = [legs[i] for i in d["totals"]["legs"]] or legs
    last = counted[-1] if counted else {"stages": {"straight": None, "total": None}}
    brief = next((l for l in legs if l["name"] == "brief"), None)
    fw = d["framework"]
    system = fw["name"] + (f"-{fw['line']}" if fw.get("line") else "")
    spec_legs = [l for l in legs if l["name"] == "spec"]
    if not brief:
        variant = "the spec from the start"
    else:
        what = "the description" if brief["input"]["kind"] == "description" else f"brief {d['eval_version'].get('brief') or '?'}"
        variant = what + (f", then the spec ({len(spec_legs)} tr{'ies' if len(spec_legs) > 1 else 'y'})" if spec_legs else "")
    if not d.get("publish", True):
        variant += " (not published)"
    intv = [l["interventions"] for l in counted] or [None]
    return {
        "eval": d["eval"], "system": system, "stack": d["stack"], "variant": variant, "date": d["date"],
        "status": "running" if "not yet run" in d["null_reasons"].values() else d["status"],
        "stages_passed": last["stages"]["straight"], "stages_total": last["stages"]["total"],
        "minutes": d["totals"]["wall_minutes"],
        "cost_usd": None if d["totals"]["cost_usd"] is None else round(d["totals"]["cost_usd"], 2),
        "interventions": None if None in intv else sum(intv),
        "operator_messages": d["totals"]["owner_messages"],
        "score": {"passed": brief["stages"]["straight"], "total": brief["stages"]["total"],
                  "unit": f"stages passing a straight run from the {brief['input']['kind']} alone"} if brief and spec_legs else None,
        "model": ", ".join(d["models"]),
        "numbers_from": "run.json numbers_from",
        "source_dir": d["app"].get("path"),  # an exported record has no app path
        "notes": d["summary"],
    }


def load():
    runs, problems = [], []
    for path in sorted(ROOT.glob("evals/runs/*/run.json")):
        d = json.loads(path.read_text())
        rid = path.parent.name
        if d.get("schema") == 2:
            d = from_v2(d)
        missing = [k for k in REQUIRED if k not in d]
        if missing:
            problems.append(f"{rid}: missing {', '.join(missing)}")
        if d.get("status") not in STATUSES:
            problems.append(f"{rid}: status {d.get('status')!r} not one of {sorted(STATUSES)}")
        if not rid.startswith(f"{d.get('date')}-{d.get('eval')}-"):
            problems.append(f"{rid}: folder name does not start with <date>-<eval>-")
        d["run"] = rid
        runs.append(d)
    return runs, problems


def score_text(s):
    if not s:
        return ""
    return f"{s['passed']}/{s['total']} {s['unit']}"


def cell(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def write_csv(runs):
    with open(ROOT / "results.csv", "w", newline="") as o:
        w = csv.writer(o)
        w.writerow(COLUMNS)
        for d in runs:
            w.writerow([score_text(d.get("score")) if c == "score" else cell(d.get(c)) for c in COLUMNS])


def table(runs):
    head = "| Run | Eval | System | Stack / variant | Status | Stages | Score | Min | Cost $ | Interv. |"
    lines = [head, "|---|---|---|---|---|---|---|---|---|---|"]
    for d in runs:
        stages = f"{d['stages_passed']}/{d['stages_total']}" if d.get("stages_passed") is not None else (
            f"?/{d['stages_total']}" if d.get("stages_total") else "")
        s = d.get("score")
        score = f"{s['passed']}/{s['total']}" if s else ""
        sv = " ".join(x for x in (d.get("stack"), d.get("variant")) if x)
        lines.append("| " + " | ".join([
            f"[{d['run']}](evals/runs/{d['run']}/run.json)", d["eval"], d["system"], sv, label("status", d["status"]), stages, score,
            cell(d.get("minutes")), cell(d.get("cost_usd")), cell(d.get("interventions"))]) + " |")
    lines.append("")
    lines.append("Blank means the run's files do not state it. Score units differ by eval: see `results.csv`.")
    return "\n".join(lines)


def write_readme(runs):
    readme = ROOT / "README.md"
    text = readme.read_text()
    if START not in text or END not in text:
        sys.exit("README.md has no results markers")
    before, rest = text.split(START, 1)
    _, after = rest.split(END, 1)
    readme.write_text(before + START + "\n" + table(runs) + "\n" + END + after)


def main():
    runs, problems = load()
    runs.sort(key=lambda d: (d["eval"] != "auction-build", d["eval"], d["date"], d["run"]))
    write_csv(runs)
    write_readme(runs)
    print(f"{len(runs)} runs -> results.csv and README.md")
    for p in problems:
        print("problem:", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
