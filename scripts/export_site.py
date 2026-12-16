#!/usr/bin/env python3
"""Writes the website bundle under site/ from the build evals and their v2 runs. Standard library only.

    python3 scripts/export_site.py [--with-answer-key] [--now 2026-12-11T00:00:00Z] [--out DIR]
                                   [--hidden EVAL ...] [--spec PATH] [--auction-spec PATH] [--gate-report FILE]

Runs scripts/check.py first and writes nothing if it fails. A run with "publish": false
is left out and named on the way, and so is a run scripts/evalrun.py is still filling (a null whose
reason is "not yet run"); every other v2 run is checked and exported alike, whether scripts/evalrun.py
wrote it or scripts/migrate_v2.py rebuilt it. Then it verifies the bundle and writes nothing if that
fails. Everything under the output folder is public (it is served from a public bucket).

Each eval's spec_visibility (eval.json) decides how much of its judge suite ships:

  public  the journeys in full with their files, judge_assumptions, the runs' own wording,
          every transcript, and the suite's own files under evals/<eval>/spec/ (a file
          that matches a secret pattern is held back and named in spec.withheld).
  hidden  journeys as [{id, name, stages: [{id, name}]}] only; no journey files, no
          judge_assumptions, no answer key. Run text ships only in its public wording
          (stage_results[].reason_public, run.public), and where none was written the
          private text is dropped: reason null, findings and caveats [], leg and walk notes
          null; summary ships as it is, under the guard. Transcripts keep only events
          before the spec was handed over (a session crossing it is cut with a note).
          A guard built from the private suite at export time (scripts/spec_words.py,
          never written anywhere) refuses the whole bundle if any exported string holds
          one of its expected phrases; a missing suite refuses it too.

--hidden EVAL exports that eval as hidden whatever eval.json says (for checking the hidden
mode, e.g. into a scratch --out). Transcripts are copied from rendered/transcripts/
(scripts/redact.py) only after scripts/redact_check.py passes on the copy; each session
carries the leg it belongs to ("leg") or the legs it spans ("legs").

Output (paths in evals.json and manifest.json are relative to the output folder):

    manifest.json, evals.json
    evals/<eval>/brief-<version>.md          the brief text only
    evals/<eval>/journeys/*.yml              public evals: the judge's journey files
    evals/<eval>/spec/...                    public evals: the judge suite's files
    evals/<eval>/answer-key.md               public evals, only with --with-answer-key
    evals/<eval>/runs/<run_id>/summary.md, report.md
    transcripts/<run_id>/index.json, <sNN>.jsonl, <sNN>/NNNN.jsonl

The whole bundle is written to a staging folder beside the output folder first, and the publish gate
(scripts/publish_scan.py: gitleaks, the built-in secret and personal-data rules, the operator's identity and
every known value from the runs' env files and rendered/known/) scans it there. Any open finding refuses the
bundle and leaves the output folder as it was; a clean scan writes .gate-passed (the sha256 of manifest.json,
which scripts/upload_site.sh requires) and then replaces the output folder whole. A session that spans legs
carries leg_starts: [{leg, event, t}], the first event at or after each leg's start.

generated_at is --now if given, else the newest modification time (UTC) of the files the
bundle was built from; only manifest.json carries it, so evals.json's sha256 is the same on
a rerun with unchanged inputs. It refuses any exported string holding a repo-local path
(brief-and-answer-key, transcripts/, a home or volume path), except a run's transcripts.index.
"""
import argparse
import datetime
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import redact  # noqa: E402
import redact_check  # noqa: E402
import spec_words  # noqa: E402

SITE = ROOT / "site"
RENDERED = ROOT / "rendered" / "transcripts"
KNOWN = ROOT / "rendered" / "known"  # scripts/redact.py's private side files of the raw values it replaced
GATE_FILE = ".gate-passed"  # sha256 of manifest.json, written only on a clean publish gate; upload_site.sh needs it
WRITEUP_NONE = "Nothing longer than the run's summary was written for this run."  # as migrate_v2.py writes it
SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
STATUS = {"passed", "failed", "partial", "thrown-away"}
LOCAL = re.compile(r"brief-and-answer-key|transcripts/|/Users/|/Volumes/")
TRANSCRIPT_INDEX = re.compile(r"^transcripts/[a-z0-9]+(-[a-z0-9]+)*/index\.json$")
RUN_REQUIRED = ["run_id", "eval", "framework_name", "language", "stack", "status", "date", "last_changed"]
CHUNK = 1_000_000
CUT_NOTE = "The rest of this session is withheld: from here the tool was given the hidden spec."
WITHHELD_WHY = "from the spec leg on, the tool had the hidden spec"
ALL_WITHHELD = "the tool had the hidden spec for the whole run"
NOT_YET = "not yet run"  # scripts/evalrun.py's reason for a field it has not filled yet
REFUSE_WORDS = 4  # a transcript hit this long refuses; shorter ones are listed for review
# The suite's files that ship with a public eval: its journeys, tests, steps, the replay server and top-level config.
SPEC_DIRS = ("seeds/", "journeys/", "tests/", "steps/", "square/")
# Secret shapes beyond redact_check.py's, for recorded payment-sandbox calls.
SPEC_SECRETS = [
    ("square_application_id", re.compile(r"(?i)\b(?:sandbox-)?sq0id[a-z]-[\w-]{6,}")),
    ("square_access_token", re.compile(r"\bEAAA[\w-]{12,}|\bsq0at[a-z]-[\w-]{6,}")),
    ("card_fingerprint", re.compile(r"\bsq-1-[\w-]{10,}|\"fingerprint\"\s*:\s*\"[^\"]{6,}\"")),
    ("card_nonce", re.compile(r"\bcnon:[\w-]+|\bccof:[\w-]+")),
    ("payment_ids", re.compile(r"\"(?:order_id|location_id|customer_id|merchant_id|payment_id|card_id|source_id|"
                               r"idempotency_key|id)\"\s*:\s*\"[A-Za-z0-9:_-]{8,}\"")),
    ("payment_ids", re.compile(r"(?i)\b(?:location_?id|customer_?id|order_?id|application_?id|access_?token|merchant_?id)"
                               r"\s*[:=]\s*['\"`][A-Za-z0-9:_-]{8,}")),
    ("webhook_signature", re.compile(r"(?i)x-square-(?:hmacsha256-)?signature['\"]?\s*[:=]\s*['\"]?[A-Za-z0-9+/=]{16,}")),
]


def gate_args(spec_dirs=()):
    """The publish gate's sources: every run's env and config files (app/, copies/, plant/, source/ of each folder
    holding a run.json; encrypted files skipped), the values redact.py replaced (rendered/known/), each run folder for
    the name layer's own harvest (git people, raw transcripts' trailers and paths), and the judge suites whose own
    test fixtures are exempt where they ship."""
    args = []
    for f in sorted(ROOT.glob("evals/runs/*/run.json")):
        for sub in ("app", "copies", "plant", "source"):
            if (f.parent / sub).is_dir():
                args += ["--env-from", str(f.parent / sub)]
        args += ["--people-from", str(f.parent)]
    for sd in spec_dirs:
        args += ["--fixtures-from", str(sd)]
    if KNOWN.is_dir():
        args += ["--known", str(KNOWN)]
    return args + ["--waivers", str(ROOT / "scripts" / "gate-waivers.json")]


# Run and eval fields that are names, paths, dates, enums or ids of the record itself: never rewritten.
STRUCTURAL = {"run_id", "eval", "eval_version", "date", "last_changed", "paths", "path", "index", "judge_commit", "commit",
              "framework", "language", "stack", "database", "status", "harness", "models", "operator", "stack_chosen_by",
              "web_access", "network_installs", "publish", "schema", "kind", "spec_visibility", "slug", "id", "format",
              "briefs", "journeys", "spec", "answer_key", "files"}


class Ident:
    users, names, locals, emails, hosts, volumes = set(), set(), set(), set(), set(), set()


def publication(people):
    """A redactor for one run's or eval's published text (report, summary, the record's prose): ids aliased in the
    order met, phones, addresses, known real names, other projects, and names in prose. Returns (text fn, counts)."""
    import collections
    counts = collections.Counter()
    red = redact.Redactor(Ident(), [], counts, set(), people)

    def text(s):
        if not isinstance(s, str) or not s:
            return s
        return red.personal(redact.UUID.sub(red._uuid, s), prose=True)
    return text, counts


def rewrite(x, fn, key=None):
    """x with fn over every string, keys in STRUCTURAL left as they are."""
    if key in STRUCTURAL:
        return x
    if isinstance(x, dict):
        return {k: rewrite(v, fn, k) for k, v in x.items()}
    if isinstance(x, list):
        return [rewrite(v, fn, key) for v in x]
    if isinstance(x, str):
        return fn(x)
    return x


FIXTURE_NOTE = """# Test fixtures redacted

This copy of the judge suite was published with its synthetic test data replaced by `[fixture]`: the test users'
passwords, phone numbers and email addresses, and the payment provider's test card nonces. Those values are the
suite's own inputs, so this copy is not runnable as published. Every other line is the suite as it ran.
"""


def refuse(problems):
    for p in problems:
        print("problem:", p)
    sys.exit("bundle refused: nothing written")


def leg_label(leg):
    return f"{leg['name']} {leg['try']}"


def epoch(s):
    return None if not s else datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def in_window(t, w):
    since, until = epoch(w.get("since")), epoch(w.get("until"))
    return (since is None or t >= since) and (until is None or t < until)


def legs_of(start, end, legs):
    """Labels of the legs whose windows a session (start..end, epoch) touches."""
    out = []
    for leg in legs:
        since, until = epoch(leg["window"]["since"]), epoch(leg["window"]["until"])
        if (since is None or end >= since) and (until is None or start < until):
            out.append(leg_label(leg))
    return out


def place(entry, labels):
    entry.pop("leg", None)
    entry.pop("legs", None)
    if len(labels) > 1:
        entry["legs"] = labels
    else:
        entry["leg"] = labels[0] if labels else None


def leg_starts(start, events, legs):
    """[{leg, event, t}] for a session spanning legs: event is the zero-based index, in the whole-session file, of
    the first event at or after the leg's start (0 for a leg that began before the session); t is that event's t."""
    out = []
    for leg in legs:
        since = epoch(leg["window"]["since"])
        i = next((n for n, e in enumerate(events) if since is None or start + e["t"] >= since), None)
        if i is not None:
            out.append({"leg": leg_label(leg), "event": i, "t": events[i]["t"]})
    return out


def write_session(dest, slug, events):
    """<slug>.jsonl and <slug>/NNNN.jsonl chunks of at most 1 MB; returns (bytes, chunk names relative to dest)."""
    lines = [(json.dumps(e, ensure_ascii=False) + "\n").encode() for e in events]
    (dest / f"{slug}.jsonl").write_bytes(b"".join(lines))
    (dest / slug).mkdir()
    chunks, buf, size = [], [], 0
    for line in lines:
        if buf and size + len(line) > CHUNK:
            chunks.append(buf)
            buf, size = [], 0
        buf.append(line)
        size += len(line)
    if buf:
        chunks.append(buf)
    names = []
    for n, c in enumerate(chunks, 1):
        (dest / slug / f"{n:04d}.jsonl").write_bytes(b"".join(c))
        names.append(f"{slug}/{n:04d}.jsonl")
    return sum(map(len, lines)), names


def stage_transcripts(run, hidden, stage):
    """Copies rendered/transcripts/<run_id>/ into stage/<run_id>/ as it ships. Returns (index or None, why none)."""
    rid = run["run_id"]
    src = RENDERED / rid
    if not (src / "index.json").exists():
        return None, "no rendered transcripts (scripts/redact.py)"
    index = json.loads((src / "index.json").read_text())
    dest = stage / rid
    dest.mkdir(parents=True)
    spec_legs = [l for l in run["legs"] if l["input"]["kind"] == "spec"]
    sessions, withheld, cut = [], 0, 0
    redactions = {}
    for s in index["sessions"]:
        start, end = epoch(s["start"]), epoch(s["end"])
        labels = legs_of(start, end, run["legs"])
        entry = {k: v for k, v in s.items() if k not in ("start", "end", "redactions")}
        events = [json.loads(x) for x in (src / f"{s['session']}.jsonl").read_text().splitlines() if x.strip()]
        keep = events
        if not hidden:
            shutil.copy2(src / f"{s['session']}.jsonl", dest / f"{s['session']}.jsonl")
            shutil.copytree(src / s["session"], dest / s["session"])
        else:
            keep = []
            for e in events:
                if any(in_window(start + e["t"], l["window"]) for l in spec_legs):
                    break
                keep.append(e)
            if not keep:
                withheld += 1
                continue
            if len(keep) < len(events):
                cut += 1
                keep.append({"t": events[len(keep)]["t"], "role": "note", "text": CUT_NOTE})
                labels = legs_of(start, start + keep[-1]["t"], [l for l in run["legs"] if l not in spec_legs])
            size, names = write_session(dest, s["session"], keep)
            entry.update(turns=sum(1 for e in keep if e["role"] == "owner"), events=len(keep), bytes=size,
                         chunks=[f"transcripts/{rid}/{n}" for n in names], whole=f"transcripts/{rid}/{s['session']}.jsonl")
        place(entry, labels)
        if len(labels) > 1:
            entry["leg_starts"] = leg_starts(start, keep, [l for l in run["legs"] if leg_label(l) in labels])
        sessions.append(entry)
        for k, v in s.get("redactions", {}).items():
            redactions[k] = redactions.get(k, 0) + v
    published = {e["session"] for e in sessions}
    for e in sessions:
        if e.get("parent") and e["parent"] not in published:
            del e["parent"]
    if not sessions:
        shutil.rmtree(dest)
        return None, ALL_WITHHELD
    out = {"run": rid, "sessions": sessions,
           "stats": {"sessions": len(sessions), "chunks": sum(len(e["chunks"]) for e in sessions),
                     "rendered_bytes": sum(e["bytes"] for e in sessions), "cut": cut,
                     "redactions": dict(sorted(redactions.items()))}}
    if hidden:
        out["withheld"] = {"sessions": withheld, "reason": WITHHELD_WHY if (withheld or cut) else None}
    (dest / "index.json").write_text(json.dumps(out, indent=1))
    return out, None


def secret_hits(text, ident):
    """Categories of secret shapes in text: redact_check.py's hard patterns and identity, plus SPEC_SECRETS."""
    found = set()
    for cat, pat in redact_check.HARD:
        for m in pat.finditer(text):
            if cat == "email" and (redact_check.DOC_DOMAINS.search(m.group(1)) or redact_check.FILE_DOMAIN.match(m.group(1))):
                continue
            if cat == "secret_near_keyword" and (not re.search(r"\d", m.group(1)) or redact_check.path_like(m.group(1))):
                continue
            found.add(cat)
    for pat in ident:
        if pat.search(text):
            found.add("identity")
    for cat, pat in SPEC_SECRETS:
        if pat.search(text):
            found.add(cat)
    return found


def spec_files(spec, base, ident):
    """The suite's shippable files: {bundle path: text}, the paths held back, the commit."""
    listed = subprocess.run(["git", "-C", str(spec), "ls-files"], capture_output=True, text=True, check=True).stdout.split()
    commit = subprocess.run(["git", "-C", str(spec), "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                            check=True).stdout.strip()
    files, withheld = {}, []
    for rel in sorted(listed):
        if not (rel.startswith(SPEC_DIRS) or "/" not in rel):
            continue
        try:
            text = (spec / rel).read_text()
        except UnicodeDecodeError:
            withheld.append({"path": rel, "why": "not text"})
            continue
        hits = secret_hits(text, ident)
        if LOCAL.search(text):
            hits.add("a repo-local path")
        if hits:
            withheld.append({"path": rel, "why": "matches " + ", ".join(sorted(hits))})
            continue
        files[f"{base}/spec/{rel}"] = text
    return files, withheld, commit


def local_strings(x, where):
    """Every string in x that names a repo-local path, with where it sits."""
    if isinstance(x, dict):
        return [p for k, v in x.items() for p in local_strings(v, f"{where}.{k}")]
    if isinstance(x, list):
        return [p for i, v in enumerate(x) for p in local_strings(v, f"{where}[{i}]")]
    if isinstance(x, str) and where.endswith(".transcripts.index") and TRANSCRIPT_INDEX.match(x):
        return []  # the one sanctioned transcripts/ path: the run's transcript index, inside the bundle
    if isinstance(x, str) and LOCAL.search(x):
        return [f"{where}: {LOCAL.search(x).group(0)!r}"]
    return []


def strings(x, where):
    if isinstance(x, dict):
        for k, v in x.items():
            yield from strings(v, f"{where}.{k}")
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from strings(v, f"{where}[{i}]")
    elif isinstance(x, str):
        yield where, x


def denied(text, deny, min_words=0):
    """(entry, its word count, the first 12 characters of the match) for each deny entry in text."""
    low = text.lower()
    out = []
    for phrase, n in deny:
        if n >= min_words:
            i = low.find(phrase)
            if i >= 0:
                out.append((phrase, n, text[i:i + 12]))
    return out


def history(run, subjects):
    out = []
    for leg in run["legs"]:
        label = leg_label(leg)
        before = None
        for i, w in enumerate(leg["walks"]):
            c = w["judge_commit"]
            what = ("first walk" if i == 0 else f"judge {c}: {subjects.get(c, 'judge change')}")
            if not w.get("counted", True):
                what += f" (not counted: {w['note']})" if w.get("note") else " (not counted)"
            out.append({"date": w["date"], "leg": label, "judge_commit": c, "what_changed": what,
                        "straight_before": before, "straight_after": w["straight"]})
            if w.get("counted", True):
                before = w["straight"]
    out.sort(key=lambda h: h["date"])
    return out


def bundle_run(d, hidden):
    """run.json as it ships: the legs' windows and the public-wording fields dropped; for a hidden eval the
    private text replaced by its public wording, or dropped where none was written."""
    r = {k: v for k, v in d.items() if k != "public"}
    pub = d.get("public") or {}
    if hidden:
        r["summary"] = pub.get("summary", d["summary"])
        r["findings"] = list(pub.get("findings", []))
        r["caveats"] = list(pub.get("caveats", []))
    legs = []
    for i, leg in enumerate(d["legs"]):
        leg = {k: v for k, v in leg.items() if k != "window"}
        results = []
        for s in leg["stage_results"]:
            s = dict(s)
            public_reason = s.pop("reason_public", None)
            if hidden:
                s["reason"] = public_reason
            results.append(s)
        leg["stage_results"] = results
        if hidden:
            leg["note"] = (pub.get("leg_notes") or [None] * len(d["legs"]))[i]
            notes = (pub.get("walk_notes") or [[None] * len(l["walks"]) for l in d["legs"]])[i]
            leg["walks"] = [dict(w, note=notes[wi]) for wi, w in enumerate(leg["walks"])]
        legs.append(leg)
    r["legs"] = legs
    return r


def manifest_for(now, data, evals, runs):
    return {"schema": 1, "generated_at": now,
            # The data file is published under a name that changes with its content (upload_site.sh copies
            # evals.json there), so a cache in front of the bucket can never serve an old one for a new manifest.
            "evals": {"path": f"evals-{hashlib.sha256(data).hexdigest()[:12]}.json",
                      "sha256": hashlib.sha256(data).hexdigest()},
            "counts": {"evals": len(evals), "runs": len(runs)}}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--with-answer-key", action="store_true", help="public evals only")
    ap.add_argument("--now", help="ISO time for manifest generated_at")
    ap.add_argument("--out", default=str(SITE), help="the bundle folder (default site/)")
    ap.add_argument("--hidden", action="append", default=[], metavar="EVAL", help="export EVAL as hidden")
    ap.add_argument("--spec", default=str(ROOT.parent / "base_crm_spec"), help="the base-crm judge repo")
    ap.add_argument("--auction-spec", default=str(ROOT.parent / "auction_spec"), help="the auction-build spec repo")
    ap.add_argument("--gate-report", metavar="FILE", help="the publish gate's findings as JSON (hashes, first 4 "
                    "characters and lengths only), e.g. to write waivers from")
    ap.add_argument("--redact-spec-fixtures", action=argparse.BooleanOptionalAction, default=True, help="(the default; --no-redact-spec-fixtures ships them) " "replace the judge suites' own test fixtures "
                    "(test users' passwords, phones, emails, test card nonces) with [fixture] in the copied suite files, "
                    "and add a note that the suite is not runnable as published")
    a = ap.parse_args()
    out_dir = pathlib.Path(a.out).resolve()

    unfinished = []
    for f in sorted(ROOT.glob("evals/runs/*/run.json")):
        d = json.loads(f.read_text())
        if d.get("schema") == 2 and NOT_YET in (d.get("null_reasons") or {}).values():
            unfinished.append(f.parent.name)
            print(f"in progress, left out: {f.parent.name}")
    finished = [str(f.parent) for f in sorted(ROOT.glob("evals/runs/*/run.json"))
                if json.loads(f.read_text()).get("schema") == 2 and f.parent.name not in unfinished]
    chk = subprocess.run([sys.executable, str(ROOT / "scripts" / "check.py"), *finished], capture_output=True, text=True)
    if chk.returncode != 0:
        sys.stdout.write(chk.stdout)
        sys.exit("check.py failed: nothing written")

    evals, runs, files, problems = [], [], {}, []
    inputs = set()  # files the bundle is built from, for generated_at
    v2 = {}
    for f in sorted(ROOT.glob("evals/runs/*/run.json")):
        d = json.loads(f.read_text())
        if d.get("schema") != 2 or f.parent.name in unfinished:
            continue
        if d.get("publish", True) is False:
            print(f"not published: {d['run_id']}: {d.get('publish_reason')}")
            continue
        v2.setdefault(d["eval"], []).append((f.parent, d))
        inputs.add(f)
    spec_dirs = {"base-crm": pathlib.Path(a.spec), "auction-build": pathlib.Path(a.auction_spec)}
    ident = redact_check.identity(None)
    people = redact.People(str(ROOT), [str(p) for p in spec_dirs.values()])
    deny = {}  # eval -> [(phrase lowercased, word count)]: built in memory from its private suite, never written
    run_eval = {}
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    stage = pathlib.Path(tempfile.mkdtemp(prefix=f".{out_dir.name}.staging-", dir=out_dir.parent))
    stage.chmod(0o755)
    transcripts = stage / "transcripts"
    transcripts.mkdir()
    try:
        for ef in sorted(ROOT.glob("specs/*/eval.json")):
            ev = json.loads(ef.read_text())
            if ev.get("kind") != "build":
                continue
            inputs.add(ef)
            slug = ev["eval"]
            hidden = slug in a.hidden or ev.get("spec_visibility") != "public"
            base = f"evals/{slug}"
            spec = spec_dirs.get(slug)
            drop = ("briefs", "journeys", "answer_key") + (("judge_assumptions", "judge_assumptions_from") if hidden else ())
            out = {k: v for k, v in ev.items() if k not in drop}
            out["spec_visibility"] = "hidden" if hidden else "public"
            briefs = []
            for b in ev["briefs"]:
                entry = {"version": b["version"], "words": b["words"], "changed": b.get("changed"), "text": None, "path": None}
                if b.get("file"):
                    entry["text"] = spec_words.brief_text(ROOT, b["file"])
                    inputs.add(ROOT / b["file"].partition("#")[0])
                    entry["path"] = f"{base}/brief-{b['version']}.md"
                    files[entry["path"]] = entry["text"]
                briefs.append(entry)
            out["briefs"] = briefs
            if spec is None or not (spec / "journeys").is_dir():
                problems.append(f"eval {slug}: its judge suite is not on disk")
                continue
            if hidden:
                try:
                    found = spec_words.expected(spec, spec_words.published_texts(ROOT, ev))
                except FileNotFoundError as e:
                    problems.append(f"eval {slug}: hidden, and {e}: cannot build the guard")
                    continue
                deny[slug] = found
                out["journeys"] = [{"id": j["slug"], "name": j["title"],
                                    "stages": [{"id": s["id"], "name": s["name"]} for s in j["stages"]]}
                                   for j in ev["journeys"]]
            else:
                journeys = []
                for j in ev["journeys"]:
                    src = spec / j["file"]
                    path = f"{base}/journeys/{pathlib.Path(j['file']).name}"
                    files[path] = src.read_text()
                    inputs.add(src)
                    journeys.append(dict({k: v for k, v in j.items() if k != "file"}, format="yaml", path=path))
                out["journeys"] = journeys
                copied, withheld, commit = spec_files(spec, base, ident)
                if a.redact_spec_fixtures:
                    fx = sorted(redact.spec_fixtures([str(spec)]), key=lambda v: (-len(v), v))
                    for path in copied:
                        for v in fx:
                            copied[path] = copied[path].replace(v, "[fixture]")
                    copied[f"{base}/spec/FIXTURES-REDACTED.md"] = FIXTURE_NOTE
                files.update(copied)
                inputs.update(spec / p[len(base) + 6:] for p in copied if not p.endswith("/FIXTURES-REDACTED.md"))
                out["spec"] = dict(out.get("spec", {}), commit=commit, files=sorted(copied), withheld=withheld)
                for w in withheld:
                    print(f"spec file held back: {slug}: {w['path']} ({w['why']})")
                if a.with_answer_key and ev.get("answer_key"):
                    path = f"{base}/answer-key.md"
                    files[path] = (ROOT / ev["answer_key"]["file"]).read_text()
                    inputs.add(ROOT / ev["answer_key"]["file"])
                    out["answer_key"] = {"path": path, "text": files[path]}
            subjects = {c["commit"]: c["what"] for c in ev.get("spec", {}).get("commits", [])}
            efn, _ec = publication(people)
            out = rewrite(out, efn)
            evals.append(out)
            for run_dir, d in v2.get(slug, []):
                r = bundle_run(d, hidden)
                run_eval[d["run_id"]] = slug
                r["app"] = {"repo": d["app"]["repo"]}  # app.path is a path in the evals repo, not in the bundle
                index, why = stage_transcripts(d, hidden, transcripts)
                t = dict(d["transcripts"], redacted=False, index=None, redactions=None)
                if index:
                    t.update(redacted=True, index=f"transcripts/{d['run_id']}/index.json",
                             redactions=sum(index["stats"]["redactions"].values()))
                else:
                    r["null_reasons"] = dict(r["null_reasons"], **{"transcripts.index": why})
                r["transcripts"] = t
                r["history"] = history(r, subjects)
                r["last_changed"] = max([d["date"]] + [h["date"] for h in r["history"]])
                rbase = f"{base}/runs/{d['run_id']}"
                fn, _rc = publication(people)  # one alias table per run: report, summary and record agree
                for name in ("report", "summary"):
                    text = fn((run_dir / f"{name}.md").read_text())
                    r[f"{name}_md"] = "" if name == "summary" and text.strip() == WRITEUP_NONE else text
                    files[f"{rbase}/{name}.md"] = text
                    inputs.add(run_dir / f"{name}.md")
                r["paths"] = {"summary": f"{rbase}/summary.md", "report": f"{rbase}/report.md"}
                r = rewrite({k: v for k, v in r.items() if k not in ("summary_md", "report_md")}, fn) | \
                    {"summary_md": r["summary_md"], "report_md": r["report_md"]}
                runs.append(r)

        # the site's ingest refuses a bundle with one bad record: verify everything first
        slugs = set()
        for e in evals:
            if not SLUG.match(str(e.get("eval"))):
                problems.append(f"eval {e.get('eval')!r}: bad slug")
            if not e.get("title"):
                problems.append(f"eval {e.get('eval')!r}: no title")
            slugs.add(e.get("eval"))
        seen = set()
        for r in runs:
            rid = r.get("run_id")
            for k in RUN_REQUIRED:
                if r.get(k) in (None, ""):
                    problems.append(f"run {rid}: no {k}")
            if not SLUG.match(str(rid)):
                problems.append(f"run {rid!r}: bad run_id")
            if rid in seen:
                problems.append(f"run {rid}: run_id twice")
            seen.add(rid)
            if r.get("eval") not in slugs:
                problems.append(f"run {rid}: eval {r.get('eval')!r} is not in evals")
            for k in ("date", "last_changed"):
                if not DATE.match(str(r.get(k))):
                    problems.append(f"run {rid}: {k} {r.get(k)!r} is not YYYY-MM-DD")
            if r.get("status") not in STATUS:
                problems.append(f"run {rid}: status {r.get('status')!r}")
        blob = json.dumps({"evals": evals, "runs": runs}, indent=2, ensure_ascii=False) + "\n"
        problems += local_strings({"evals": evals, "runs": runs}, "evals.json")
        for path, text in sorted(files.items()):
            if path.endswith("/answer-key.md"):
                continue  # the answer key is the file brief-and-answer-key.md itself, exported only on request
            problems += local_strings(text, path)

        # the hidden evals' guard, over everything that ships
        # (each eval's guard over its own record, files, runs and transcripts)
        for i, e in enumerate(evals):
            for where, s in strings(e, f"evals.json evals[{i}]"):
                for _p, _n, shown in denied(s, deny.get(e["eval"], [])):
                    problems.append(f"{where}: holds an expected phrase of a hidden spec ({shown!r}...)")
        for i, r in enumerate(runs):
            for where, s in strings(r, f"evals.json runs[{i}] ({r['run_id']})"):
                for _p, _n, shown in denied(s, deny.get(r["eval"], [])):
                    problems.append(f"{where}: holds an expected phrase of a hidden spec ({shown!r}...)")
        for path, text in sorted(files.items()):
            for _p, _n, shown in denied(text, deny.get(path.split("/")[1], [])):
                problems.append(f"{path}: holds an expected phrase of a hidden spec ({shown!r}...)")
        for f in sorted(transcripts.glob("*/*.jsonl")):
            phrases = deny.get(run_eval.get(f.parent.name), [])
            if not phrases:
                continue
            for n, line in enumerate(f.read_text().splitlines(), 1):
                text = "\n".join(s for _w, s in strings(json.loads(line), ""))
                for _p, words, shown in denied(text, phrases):
                    where = f"transcripts/{f.parent.name}/{f.name} line {n}"
                    if words >= REFUSE_WORDS:
                        problems.append(f"{where}: holds an expected phrase of a hidden spec ({shown!r}...)")
                    else:
                        print(f"review: {where}: a short expected phrase ({words} words, {shown!r}...)")
        for rdir in sorted(transcripts.iterdir()):
            chk = subprocess.run([sys.executable, str(ROOT / "scripts" / "redact_check.py"), "--quiet", "--raw",
                                  str(ROOT / "evals" / "runs" / rdir.name), str(rdir)], capture_output=True, text=True)
            if chk.returncode != 0:
                problems.append(f"transcripts/{rdir.name}: redact_check.py failed")
                sys.stdout.write("".join(x + "\n" for x in chk.stdout.splitlines() if x.startswith("HARD")))
        if problems:
            refuse(problems)

        # The whole bundle is written to the staging folder first; the publish gate scans it there, and only a clean
        # scan replaces the output folder. A refused bundle leaves the output folder exactly as it was.
        for path, text in sorted(files.items()):
            p = stage / path
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        data = blob.encode()
        (stage / "evals.json").write_bytes(data)
        newest = max((p.stat().st_mtime for p in inputs), default=0)
        now = a.now or datetime.datetime.fromtimestamp(newest, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        (stage / "manifest.json").write_text(json.dumps(manifest_for(now, data, evals, runs), indent=2) + "\n")
        report = ["--json", str(pathlib.Path(a.gate_report).resolve())] if a.gate_report else []
        gate = subprocess.run([sys.executable, str(ROOT / "scripts" / "publish_scan.py"), str(stage),
                               *gate_args([] if a.redact_spec_fixtures else spec_dirs.values()), *report],
                              capture_output=True, text=True)
        sys.stdout.write(gate.stdout + gate.stderr)
        if gate.returncode != 0:
            sys.exit(f"publish gate refused the bundle: {out_dir.name}/ left as it was")
        (stage / GATE_FILE).write_text(hashlib.sha256((stage / "manifest.json").read_bytes()).hexdigest() + "\n")
        old = None
        if out_dir.exists():
            old = out_dir.parent / f".{out_dir.name}.old-{stage.name.rsplit('-', 1)[-1]}"
            out_dir.rename(old)
        stage.rename(out_dir)
        if old:
            shutil.rmtree(old)
        tbytes = sum(p.stat().st_size for p in (out_dir / "transcripts").rglob("*") if p.is_file())
        print(f"{out_dir.name}/: {len(evals)} eval(s), {len(runs)} run(s), {len(files) + 2} files, "
              f"transcripts of {len(list((out_dir / 'transcripts').iterdir()))} run(s), {tbytes:,} bytes; "
              f"guard: {sum(map(len, deny.values()))} phrase(s) from {len(deny)} hidden eval(s); publish gate clean")
    finally:
        shutil.rmtree(stage, ignore_errors=True)


if __name__ == "__main__":
    main()
