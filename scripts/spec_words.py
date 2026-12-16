"""The expected words of a judge suite, read from the private spec repo at run time. Standard library only.

expected(spec_dir, published) returns the strings a hidden eval must never publish: phrases the
journey files' done_when lines expect the app to show, and the string literals of tests/, steps/
and world.ts that are 3 or more words or distinctive (a digit, @, $, &, or a capitalised word after
the first). Regexes with alternatives are the judge's lenient matchers of generic words and are
skipped. Anything that also appears in `published` (the brief, journey and stage names) is skipped.
The list lives in memory only: callers must never write it anywhere.
"""
import pathlib
import re

TRIGGER = re.compile(r"\b(?:says|say|shows|show|reads|read|sees|see|told|tells them|with|headed|offers|offer|lists|"
                     r"asks for|saying|named|refused with|heading)\s+(?=[A-Z$])")
CUT = re.compile(r"[;]|, | and (?=[a-z])| or (?=[a-z])| in place of | which | when | while ")
STRING = re.compile(r"'((?:\\.|[^'\\\n])*)'|\"((?:\\.|[^\"\\\n])*)\"|`((?:\\.|[^`\\])*)`")
REGEX = re.compile(r"(?<=[(,=:\[!&|?{};])\s*/((?:\\.|\[[^\]\n]*\]|[^/\\\n\[])+)/[dgimsuy]*")
WORD = re.compile(r"[A-Za-z0-9$&@'’]+")
CODE = re.compile(r"[{}<>=/\\()\[\]]|\.(?:ts|js|mjs|json|yml)\b|^[\w.-]+$(?<=[_.])|^[@.:]|^[^\s]*:[^\s]")


def words(s):
    return WORD.findall(s)


def distinctive(s):
    w = words(s)
    if len(w) >= 3:
        return True
    if not w:
        return False
    if len(w) == 1:
        return "@" in s
    return bool(re.search(r"[\d@$&]", s)) or any(x[:1].isupper() for x in w[1:])


def plain_regex(src):
    """A fixed-phrase regex as text, or None when it is a lenient matcher (alternatives, groups, quantifiers)."""
    if "|" in src or "(" in src:
        return None
    s = re.sub(r"\\[sb][*+?]?|\^|\$$", " ", src)
    s = re.sub(r"\[([^\]])[^\]]*\]", r"\1", s)
    s = re.sub(r"\\(.)", r"\1", s)
    if re.search(r"[*+?{}]", s):
        return None
    return " ".join(s.split())


def strip_comments(code):
    code = re.sub(r"/\*.*?\*/", " ", code, flags=re.S)
    return re.sub(r"(?m)(^|\s)//.*$", r"\1", code)


def literals(code):
    code = strip_comments(code)
    for m in STRING.finditer(code):
        s = next(g for g in m.groups() if g is not None)
        for part in re.split(r"\$\{[^}]*\}", s):
            yield part.replace("\\'", "'").replace('\\"', '"').strip()
    for m in REGEX.finditer(code):
        p = plain_regex(m.group(1))
        if p:
            yield p


def done_when_phrases(text):
    for m in TRIGGER.finditer(text):
        seg = CUT.split(text[m.end():], 1)[0].strip().rstrip(".:")
        if seg:
            yield seg
    for clause in text.split(";"):
        if len(words(clause)) >= 8:
            yield clause.strip()


def journey_texts(spec):
    for f in sorted((spec / "journeys").glob("*.yml")):
        for line in f.read_text().splitlines():
            m = re.match(r"^\s*(done_when):\s*(.*)$", line)
            if m:
                yield m.group(2).strip().strip('"')


def code_files(spec):
    files = sorted((spec / "tests").glob("*.ts")) + sorted((spec / "steps").glob("*.ts"))
    if (spec / "world.ts").exists():
        files.append(spec / "world.ts")
    return files


def expected(spec, published=()):
    """[(phrase lowercased, word count)] longest first; raises FileNotFoundError when the spec is missing."""
    spec = pathlib.Path(spec)
    if not (spec / "journeys").is_dir() or not (spec / "tests").is_dir():
        raise FileNotFoundError(f"no judge suite at {spec.name}")
    pub = " \n ".join(p.lower() for p in published)
    found = set()
    for dw in journey_texts(spec):
        found.update(done_when_phrases(dw))
    for f in code_files(spec):
        for s in literals(f.read_text()):
            if s and not CODE.search(s):
                found.add(s)
    out = {}
    for s in found:
        s = " ".join(s.split())
        low = s.lower()
        if len(low) < 4 or not distinctive(s) or low in pub:
            continue
        out[low] = len(words(s))
    return sorted(out.items(), key=lambda kv: (-len(kv[0]), kv[0]))


def brief_text(root, ev_file):
    """The brief alone: the "## The brief" section of the answer-key file, or the body of a brief file."""
    path, _, anchor = ev_file.partition("#")
    text = (pathlib.Path(root) / path).read_text()
    if anchor == "the-brief":
        return text.split("## The brief", 1)[1].split("\n## ", 1)[0].strip() + "\n"
    return (text.split("\n---\n", 1)[1] if "\n---\n" in text else text).strip() + "\n"


def published_texts(root, ev):
    """What a hidden eval still publishes: every kept brief, and the journeys' and stages' ids and names."""
    out = [brief_text(root, b["file"]) for b in ev["briefs"] if b.get("file")]
    for j in ev["journeys"]:
        out += [j["slug"], j["title"]] + [x for s in j["stages"] for x in (s["id"], s["name"])]
    return out
