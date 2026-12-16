#!/usr/bin/env python3
"""Puts a run's scrubbed transcript into git, beside its record. Standard library only.

    python3 scripts/transcripts_in.py --run <run_id> [--run <run_id> ...]
    python3 scripts/transcripts_in.py --all

For each run: the rendering in rendered/transcripts/<run_id>/ (scripts/redact.py; rendered first when the run
has raw transcripts and no rendering) is copied into a private staging folder (rendered/.transcripts-in/), both
checks run on that copy, and only a copy that passes both replaces runs/<run_id>/transcript/:

  1. scripts/redact_check.py <copy> --raw runs/<run_id>: exit 0, no hard finding.
  2. scripts/publish_scan.py over the staged copies, with the sources export uses (every run's env and config
     files, each run folder for the name layer, rendered/known/, the briefs and the judge suites as the eval's
     fiction) and the waivers file: no open finding and no waived finding for the run.

A run that fails is listed (rule, file, line, first 4 characters and length; identity, email and name findings
by length only) and its runs/<run_id>/transcript/ is left as it was. A copy identical to what is already there
changes nothing. --all takes every run folder with a run.json whose record is complete: a record with a null
for the reason "not yet run" (scripts/evalrun.py is still filling it) is skipped, and its folder is not read
as a gate source either. Exit 1 when any run named or taken was refused.
"""
import argparse
import filecmp
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
RUNS = ROOT / "evals" / "runs"
RENDERED = ROOT / "rendered" / "transcripts"
KNOWN = ROOT / "rendered" / "known"
STAGING = ROOT / "rendered" / ".transcripts-in"
SCRIPTS = ROOT / "scripts"
DEST = "transcript"
SPEC_REPOS = (ROOT.parent / "base_crm_spec", ROOT.parent / "auction_spec")


def in_progress(run_dir):
    try:
        d = json.loads((run_dir / "run.json").read_text())
    except (OSError, ValueError):
        return True
    return "not yet run" in (d.get("null_reasons") or {}).values()


def raw_sessions(run_dir):
    t = run_dir / "transcripts"
    return t.is_dir() and any(t.rglob("*.jsonl"))


def same_tree(a, b):
    """True when folders a and b hold the same files with the same bytes."""
    if not (a.is_dir() and b.is_dir()):
        return False
    fa = sorted(p.relative_to(a) for p in a.rglob("*") if p.is_file())
    fb = sorted(p.relative_to(b) for p in b.rglob("*") if p.is_file())
    return fa == fb and all(filecmp.cmp(a / f, b / f, shallow=False) for f in fa)


def gate_sources(runs_root, skip):
    """publish_scan.py's sources, as export_site.gate_args takes them, minus run folders in `skip`."""
    args = []
    for f in sorted(runs_root.glob("*/run.json")):
        if f.parent.name in skip:
            continue
        for sub in ("app", "copies", "plant", "source"):
            if (f.parent / sub).is_dir():
                args += ["--env-from", str(f.parent / sub)]
        args += ["--people-from", str(f.parent)]
    if KNOWN.is_dir():
        args += ["--known", str(KNOWN)]
    for b in sorted((ROOT / "specs").glob("*/brief*.md")) + sorted((ROOT / "specs").glob("*/description.md")):
        args += ["--fiction-from", str(b)]
    for repo in SPEC_REPOS:
        files = [repo / "world.ts"] if (repo / "world.ts").is_file() else []
        for sub in ("journeys", "steps", "tests", "fixtures"):
            if (repo / sub).is_dir():
                files += sorted(p for p in (repo / sub).rglob("*") if p.is_file() and "node_modules" not in p.parts)
        for f in files:
            args += ["--fiction-from", str(f)]
    return args + ["--waivers", str(SCRIPTS / "gate-waivers.json")]


def render(run_dir, rendered_root):
    r = subprocess.run([sys.executable, str(SCRIPTS / "redact.py"), str(run_dir), "--out", str(rendered_root)],
                       capture_output=True, text=True)
    return r.returncode == 0 and (rendered_root / run_dir.name / "index.json").is_file()


def redact_check(copy, run_dir):
    """(passed, findings) from redact_check.py; findings are its HARD lines, which never hold more than 4 characters."""
    r = subprocess.run([sys.executable, str(SCRIPTS / "redact_check.py"), str(copy), "--raw", str(run_dir), "--quiet"],
                       capture_output=True, text=True)
    hard = [l[5:] for l in r.stdout.splitlines() if l.startswith("HARD ")]
    if r.returncode != 0 and not hard:
        hard = [f"redact_check.py exited {r.returncode}"]
    return r.returncode == 0 and not hard, hard


def publish_scan(staging, sources):
    """Runs the publish gate once over every staged copy. Returns {run_id: [finding line]} for open and waived
    findings, or raises RuntimeError when the gate cannot run."""
    with tempfile.TemporaryDirectory(prefix="transcripts-in-") as tmp:
        out = pathlib.Path(tmp) / "gate.json"
        r = subprocess.run([sys.executable, str(SCRIPTS / "publish_scan.py"), str(staging), *sources, "--json", str(out),
                            "--limit", "0"], capture_output=True, text=True)
        if r.returncode not in (0, 1) or not out.is_file():
            raise RuntimeError(f"publish_scan.py could not run (exit {r.returncode})")
        report = json.loads(out.read_text())
    by_run = {}
    for f in report["open"]:
        rid, _, rel = f["file"].partition("/")
        head = f"{f['head']!r}… " if f["head"] else ""
        by_run.setdefault(rid, []).append(f"{rel}:{f['line']} {f['rule']} {head}(len {f['length']})")
    if report["waived"]:
        # waivers are matched per finding, not per run in the JSON: refuse every staged run
        for d in staging.iterdir():
            by_run.setdefault(d.name, []).append(f"{report['waived']} waived finding(s) in the scan")
    return by_run


def place(staged, run_dir):
    dest = run_dir / DEST
    old = run_dir / f".{DEST}.old"
    if old.exists():
        shutil.rmtree(old)
    if dest.exists():
        dest.rename(old)
    shutil.move(str(staged), str(dest))
    if old.exists():
        shutil.rmtree(old)


def size(d):
    return sum(p.stat().st_size for p in d.rglob("*") if p.is_file())


def main(argv=None, runs_root=RUNS, rendered_root=RENDERED, staging=STAGING, scan=None, sources=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--run", action="append", metavar="RUN_ID")
    g.add_argument("--all", action="store_true")
    a = ap.parse_args(argv)
    runs_root, rendered_root, staging = pathlib.Path(runs_root), pathlib.Path(rendered_root), pathlib.Path(staging)

    every = sorted(p.parent.name for p in runs_root.glob("*/run.json"))
    busy = {r for r in every if in_progress(runs_root / r)}
    if a.all:
        targets = [r for r in every if r not in busy]
        for r in sorted(busy):
            print(f"{r}: skipped, its record is still being filled (a null 'not yet run')")
    else:
        targets = []
        for r in a.run:
            if not (runs_root / r / "run.json").is_file():
                print(f"{r}: refused, no run folder with a run.json")
                return 1
            targets.append(r)

    refused, staged = {}, {}
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True, mode=0o700)
    try:
        for r in targets:
            run_dir, rendering = runs_root / r, rendered_root / r
            if not (rendering / "index.json").is_file():
                if not raw_sessions(run_dir):
                    print(f"{r}: no rendering and no raw transcripts: nothing to put in")
                    continue
                if not render(run_dir, rendered_root):
                    refused[r] = ["scripts/redact.py could not render the raw transcripts"]
                    continue
                print(f"{r}: rendered with scripts/redact.py")
            copy = staging / r
            shutil.copytree(rendering, copy)
            ok, hard = redact_check(copy, run_dir)
            if not ok:
                refused[r] = ["redact_check " + h for h in hard]
                shutil.rmtree(copy)
                continue
            staged[r] = copy
        if staged:
            gate = scan or (lambda st: publish_scan(st, sources if sources is not None
                                                     else gate_sources(runs_root, busy - set(targets))))
            try:
                found = gate(staging)
            except RuntimeError as e:
                print(f"publish gate: {e}")
                return 1
            for r in list(staged):
                if found.get(r):
                    refused[r] = ["publish_scan " + x for x in found[r]]
                    del staged[r]
        for r, copy in sorted(staged.items()):
            dest = runs_root / r / DEST
            if same_tree(copy, dest):
                print(f"{r}: {DEST}/ unchanged ({size(dest):,} bytes)")
                continue
            place(copy, runs_root / r)
            n = sum(1 for p in dest.rglob("*") if p.is_file())
            print(f"{r}: {DEST}/ written, {n} files, {size(dest):,} bytes, checked")
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    for r in sorted(refused):
        lines = refused[r]
        rules = {}
        for x in lines:
            k = " ".join(x.split()[:1] + x.split()[2:3])  # check and rule
            rules[k] = rules.get(k, 0) + 1
        print(f"{r}: REFUSED, {len(lines)} finding(s) [" + ", ".join(f"{k} {n}" for k, n in sorted(rules.items()))
              + f"]; {DEST}/ left as it was")
        for x in lines[:20]:
            print(f"  {x}")
        if len(lines) > 20:
            print(f"  ... {len(lines) - 20} more")
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
