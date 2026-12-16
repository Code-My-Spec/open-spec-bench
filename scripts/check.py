#!/usr/bin/env python3
"""Validates run.json v2 records against SCHEMA.md. Standard library only.

    python3 scripts/check.py [evals/runs/<id> ...]     (default: every run whose run.json has "schema": 2)

Exits 1 with a list of problems, 0 when every record passes.

A record written by scripts/evalrun.py (no run.v1.json) and one rebuilt by scripts/migrate_v2.py are checked
alike. A null whose null_reasons entry is exactly "not yet run" (what evalrun.py writes for a field it has not
filled yet) is a problem: the run is incomplete until every such field is filled or given its real reason.
"""
import json
import pathlib
import re
import sys

import cheat_check
from labels import LABELS

ROOT = pathlib.Path(__file__).resolve().parent.parent
SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
TOP = ["schema", "eval", "eval_version", "run_id", "date", "framework", "framework_name", "language", "stack",
       "database", "stack_chosen_by", "models", "harness", "operator", "web_access", "attempt", "legs", "totals",
       "status", "summary", "findings", "caveats", "transcripts", "app", "numbers_from", "null_reasons",
       "network_installs"]
LEG = ["name", "try", "input", "window", "from", "to", "stages", "walks", "stage_results", "wall_minutes", "stalled_minutes",
       "stall_reasons", "usage", "cost_usd", "cost_basis", "owner_messages", "questions_asked", "approvals",
       "interventions", "hand_steps", "code_lines_added", "code_lines_removed", "files_changed", "own_tests",
       "own_doc_lines", "counts_in_totals", "note"]
WALK = ["judge_commit", "date", "straight", "alone", "total", "by", "counted", "note"]
USAGE = ["model", "input", "output", "cache_read", "cache_write", "cost_usd"]
ENUMS = {
    "language": {"python", "elixir", "rust", "ruby", "javascript"},
    "framework.line": {"loop", "factory", None},
    "operator": {"person", "agent", None},
    "legs[].name": {"brief", "spec"},
}
ENUMS.update({k: set(v) for k, v in LABELS.items()})  # status, stack_chosen_by, harness, input.kind, cost_basis, result
# Nulls the schema fixes, needing no reason.
FIXED_NULL = {"transcripts.redacted", "transcripts.index", "transcripts.redactions"}
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TOL = 0.0051
VISIBILITY = {"hidden", "public"}
PUBLIC = ["summary", "findings", "caveats", "leg_notes", "walk_notes"]
NOT_YET = "not yet run"  # evalrun.py's reason for a field not filled yet: never acceptable in a finished record


def in_progress(d):
    """True for a record evalrun.py is still filling: some null's reason is "not yet run"."""
    return NOT_YET in (d.get("null_reasons") or {}).values()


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


def check(run_dir):
    p = []
    rid = run_dir.name
    f = run_dir / "run.json"
    if not f.exists():
        return [f"{rid}: no run.json"]
    try:
        d = json.loads(f.read_text())
    except ValueError as e:
        return [f"{rid}: run.json does not parse: {e}"]
    if d.get("schema") != 2:
        return [f"{rid}: not schema 2"]
    for name in ("summary.md", "report.md"):
        if not (run_dir / name).exists():
            p.append(f"missing file {name}")
    for k in TOP:
        if k not in d:
            p.append(f"missing {k}")
    if p and any(x.startswith("missing ") and not x.endswith(".md") for x in p):
        return [f"{rid}: {x}" for x in p]

    if d["run_id"] != rid:
        p.append(f"run_id {d['run_id']!r} is not the folder name")
    for k in ("eval", "run_id"):
        if not SLUG.match(str(d[k])):
            p.append(f"{k} {d[k]!r} does not match ^[a-z0-9]+(-[a-z0-9]+)*$")
    if not DATE.match(str(d["date"])):
        p.append(f"date {d['date']!r} is not YYYY-MM-DD")
    if d["framework_name"] != d["framework"].get("name"):
        p.append(f"framework_name {d['framework_name']!r} != framework.name {d['framework'].get('name')!r}")
    for k in ("name", "version", "line"):
        if k not in d["framework"]:
            p.append(f"missing framework.{k}")
    for k in ("brief", "spec"):
        if k not in d["eval_version"]:
            p.append(f"missing eval_version.{k}")
    for k in ("language", "stack_chosen_by", "status", "operator", "harness"):
        if d[k] not in ENUMS[k]:
            p.append(f"{k} {d[k]!r} not one of {sorted(map(str, ENUMS[k]))}")
    if d["framework"].get("line") not in ENUMS["framework.line"]:
        p.append(f"framework.line {d['framework'].get('line')!r} not one of loop, factory, null")
    if not isinstance(d["attempt"], int) or d["attempt"] < 1:
        p.append("attempt is not a positive integer")
    if not isinstance(d["models"], list) or not d["models"]:
        p.append("models is empty")
    if not (isinstance(d["summary"], str) and d["summary"].strip()):
        p.append("summary is empty")
    for k in ("findings", "caveats"):
        if not isinstance(d[k], list):
            p.append(f"{k} is not a list")
    for k in ("web_access", "network_installs"):
        if d[k] not in (True, False):
            p.append(f"{k} {d[k]!r} is not true or false")
    p += public_problems(d)
    for k in ("sessions", "raw_kept", "redacted", "index"):
        if k not in d["transcripts"]:
            p.append(f"missing transcripts.{k}")
    t = d["transcripts"]
    if t.get("redacted") not in (None, True, False):
        p.append(f"transcripts.redacted {t.get('redacted')!r} is not true, false or null")
    if t.get("index") is not None and t.get("index") != f"transcripts/{rid}/index.json":
        p.append(f"transcripts.index {t.get('index')!r} is not transcripts/{rid}/index.json")
    if t.get("index") is not None and t.get("redacted") is not True:
        p.append("transcripts.index given for transcripts that are not redacted")
    if "redactions" in t and t["redactions"] is not None and not (isinstance(t["redactions"], int) and t["redactions"] >= 0):
        p.append(f"transcripts.redactions {t['redactions']!r} is not a count")
    for k in ("path", "repo"):
        if k not in d["app"]:
            p.append(f"missing app.{k}")
    publish = d.get("publish", True)
    if not isinstance(publish, bool):
        p.append(f"publish {publish!r} is not true or false")
    elif not publish and not (isinstance(d.get("publish_reason"), str) and d["publish_reason"].strip()):
        p.append("publish is false with no publish_reason")
    elif publish and "publish_reason" in d:
        p.append("publish_reason given for a run that is published")

    legs = d["legs"]
    if not legs:
        p.append("legs is empty")
    for i, l in enumerate(legs):
        at = f"legs[{i}]"
        for k in LEG:
            if k not in l:
                p.append(f"missing {at}.{k}")
        if any(k not in l for k in LEG):
            continue
        if l["name"] not in ENUMS["legs[].name"]:
            p.append(f"{at}.name {l['name']!r} not one of brief, spec")
        if l["input"].get("kind") not in ENUMS["legs[].input.kind"]:
            p.append(f"{at}.input.kind {l['input'].get('kind')!r} not one of brief, description, spec")
        for k in ("file", "words"):
            if k not in l["input"]:
                p.append(f"missing {at}.input.{k}")
        if set(l["window"] or {}) != {"since", "until"}:
            p.append(f"{at}.window is not {{since, until}}")
        cc = l.get("cheat_check")
        if l["input"].get("kind") != "spec":
            if not isinstance(cc, dict) or any(k not in cc for k in ("clean", "hits", "review", "checked")):
                p.append(f"{at}.cheat_check missing or incomplete (run scripts/migrate_v2.py, or evalrun.py collect)")
            elif not cc["clean"] and not (isinstance(cc.get("accepted_reason"), str) and cc["accepted_reason"].strip()):
                p.append(f"{at}: the cheat check found {len(cc['hits'])} hit(s) before the spec was handed over "
                         f"({', '.join(sorted({h['kind'] for h in cc['hits']}))}) and no accepted_reason")
        elif cc is not None:
            p.append(f"{at}.cheat_check on a spec leg")
        if l["cost_basis"] not in ENUMS["legs[].cost_basis"]:
            p.append(f"{at}.cost_basis {l['cost_basis']!r} not valid")
        if not isinstance(l["counts_in_totals"], bool):
            p.append(f"{at}.counts_in_totals is not true or false")
        st = l["stages"]
        for k in ("straight", "alone", "alone_from", "total"):
            if k not in st:
                p.append(f"missing {at}.stages.{k}")
        for wi, w in enumerate(l["walks"]):
            for k in WALK:
                if k not in w:
                    p.append(f"missing {at}.walks[{wi}].{k}")
            if w.get("date") and not DATE.match(w["date"]):
                p.append(f"{at}.walks[{wi}].date {w['date']!r} is not YYYY-MM-DD")
        if not l["walks"]:
            # a leg no walk evidences: no score at all, each null with its reason (checked below)
            if any(st.get(k) is not None for k in ("straight", "alone", "alone_from")):
                p.append(f"{at} has no walks but stages {st} are not null")
        else:
            last = l["walks"][-1]
            if not last.get("counted"):
                p.append(f"{at}: the last walk is not counted")
            for k in ("straight", "total"):
                if last.get(k) != st.get(k):
                    p.append(f"{at}: stages.{k} {st.get(k)} != the last counted walk's {last.get(k)}")
            alone = next((w for w in reversed(l["walks"]) if w.get("counted") and w.get("alone") is not None), None)
            want = (alone["alone"], alone["judge_commit"]) if alone else (None, None)
            if (st.get("alone"), st.get("alone_from")) != want:
                p.append(f"{at}: stages.alone, alone_from {st.get('alone')}, {st.get('alone_from')} != the latest "
                         f"counted walk with an alone count: {want[0]}, {want[1]}")
        sr = l["stage_results"]
        if len(sr) != st.get("total"):
            p.append(f"{at}: {len(sr)} stage_results, stages.total is {st.get('total')}")
        passes = sum(1 for s in sr if s.get("result") == "pass")
        if st.get("straight") is not None and passes != st.get("straight"):
            p.append(f"{at}: {passes} passes in stage_results, stages.straight is {st.get('straight')}")
        if st.get("straight") is None and passes:
            p.append(f"{at}: {passes} passes in stage_results but no straight count")
        for si, s in enumerate(sr):
            for k in ("journey", "stage", "result", "reason"):
                if k not in s:
                    p.append(f"missing {at}.stage_results[{si}].{k}")
            if s.get("result") not in ENUMS["stage_results[].result"]:
                p.append(f"{at}.stage_results[{si}].result {s.get('result')!r} not valid")
        for ui, u in enumerate(l["usage"]):
            for k in USAGE:
                if k not in u:
                    p.append(f"missing {at}.usage[{ui}].{k}")

    t = d["totals"]
    for k in ("legs", "wall_minutes", "cost_usd", "owner_messages", "tokens"):
        if k not in t:
            p.append(f"missing totals.{k}")
    named = t.get("legs") or []
    flagged = [i for i, l in enumerate(legs) if l.get("counts_in_totals")]
    if sorted(named) != flagged:
        p.append(f"totals.legs {named} != the legs with counts_in_totals {flagged}")
    if all(0 <= i < len(legs) for i in named):
        for k in ("wall_minutes", "cost_usd", "owner_messages"):
            vals = [legs[i].get(k) for i in named]
            want = None if any(v is None for v in vals) else sum(vals)
            got = t.get(k)
            if (want is None) != (got is None) or (want is not None and abs(want - got) > TOL):
                p.append(f"totals.{k} {got} != sum of legs {named}: {want}")
        for k in ("input", "output", "cache_read", "cache_write"):
            want = sum(u.get(k, 0) for i in named for u in legs[i].get("usage", []))
            if (t.get("tokens") or {}).get(k) != want:
                p.append(f"totals.tokens.{k} {(t.get('tokens') or {}).get(k)} != sum of legs' usage {want}")
    else:
        p.append(f"totals.legs {named} names a leg that does not exist")

    reasons = d["null_reasons"]
    for path in nulls(d):
        if path in FIXED_NULL or re.match(r"^legs\[\d+\]\.window\.(since|until)$", path):
            continue
        if re.match(r"^legs\[\d+\]\.stage_results\[\d+\]\.reason$", path):
            if path not in FIXED_NULL:
                i, si = map(int, re.findall(r"\d+", path))
                if legs[i]["stage_results"][si]["result"] != "pass":
                    p.append(f"{path} is null for a stage that did not pass")
            continue
        if not reasons.get(path):
            p.append(f"{path} is null with no null_reasons entry")
        elif reasons[path] == NOT_YET:
            p.append(f"{path} is null: not yet run (incomplete)")
    for path in reasons:
        if path not in set(nulls(d)):
            p.append(f"null_reasons names {path}, which is not null")
    p += rescan(run_dir, d)
    return [f"{rid}: {x}" for x in p]


def public_problems(d):
    """The optional public wording a hidden eval exports in place of the private text: shape only."""
    p = []
    pub = d.get("public")
    if pub is not None:
        if not isinstance(pub, dict) or set(pub) - set(PUBLIC):
            p.append(f"public has keys other than {PUBLIC}")
        else:
            if "summary" in pub and not (isinstance(pub["summary"], str) and pub["summary"].strip()):
                p.append("public.summary is empty")
            for k in ("findings", "caveats"):
                if k in pub and (not isinstance(pub[k], list) or len(pub[k]) != len(d[k])):
                    p.append(f"public.{k} does not have one entry per {k} entry")
            if "leg_notes" in pub and len(pub["leg_notes"]) != len(d["legs"]):
                p.append("public.leg_notes does not have one entry per leg")
            if "walk_notes" in pub and [len(x) for x in pub["walk_notes"]] != [len(l["walks"]) for l in d["legs"]]:
                p.append("public.walk_notes does not have one entry per walk")
    for i, l in enumerate(d["legs"]):
        for si, s in enumerate(l.get("stage_results", [])):
            if "reason_public" in s and s.get("reason") is not None and not s["reason_public"]:
                p.append(f"legs[{i}].stage_results[{si}].reason_public is empty where reason is given")
    return p


def rescan(run_dir, d):
    """Runs scripts/cheat_check.py again and compares with what run.json recorded."""
    try:
        res = cheat_check.check_run(run_dir)
    except FileNotFoundError as e:
        return [f"cheat check could not run: {e}"]
    p = []
    for i, r in res.items():
        cc = d["legs"][i].get("cheat_check") or {}
        if any(cc.get(k) != r[k] for k in ("clean", "hits", "review")):
            p.append(f"legs[{i}].cheat_check differs from a fresh scripts/cheat_check.py (run scripts/migrate_v2.py, or evalrun.py collect)")
    return p


def check_evals():
    p = []
    for f in sorted(ROOT.glob("specs/*/eval.json")):
        ev = json.loads(f.read_text())
        if ev.get("kind") == "build" and ev.get("spec_visibility") not in VISIBILITY:
            p.append(f"{f.parent.name}: spec_visibility {ev.get('spec_visibility')!r} not one of hidden, public")
    return p


def main(argv):
    if argv:
        dirs = [pathlib.Path(a) if pathlib.Path(a).is_absolute() else ROOT / a for a in argv]
    else:
        dirs = [f.parent for f in sorted(ROOT.glob("evals/runs/*/run.json"))
                if json.loads(f.read_text()).get("schema") == 2]
    problems = check_evals()
    for dd in dirs:
        problems += check(dd)
    for x in problems:
        print("problem:", x)
    held = [dd.name for dd in dirs if (dd / "run.json").exists()
            and json.loads((dd / "run.json").read_text()).get("publish", True) is False]
    for h in held:
        print("not published:", h)
    print(f"{len(dirs)} run(s) checked, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
