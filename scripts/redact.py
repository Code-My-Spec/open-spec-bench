#!/usr/bin/env python3
"""Render a run's Claude Code session transcripts into a small, publishable form. Standard library only.

    python3 scripts/redact.py evals/runs/<run_id> [evals/runs/<run_id> ...] [--out DIR] [--spec SPEC_DIR ...]

Allowlist rendering: each session becomes JSONL events carrying only
t (seconds since the session's first record), role (owner | assistant | tool),
and per role: owner text; assistant model, text, tool_calls [{name, input}], usage;
tool name, ok, chars, text. Thinking blocks, ids, cwd, versions, metadata records
and everything else in the raw record are never read into the output.

Every emitted string then goes through pattern redaction (secrets, emails, home
and volume paths, the operator's identity, host names, UUIDs, query strings).
The operator's identity is derived at runtime (environment, git config, the raw
transcripts' own metadata) and is never written anywhere but the private side file below.

Then the name layer (People, harvested once for all the runs given, never written to a tracked file): ids aliased
per session, card ids and the judge suites' test passwords, phones, street addresses, known real names, other
projects, and in prose (owner and assistant text, prose tool inputs and results) the names a heuristic finds that
are not the eval's fiction or on scripts/name-allowlist.json, and @handles of people. Names and projects replaced
go, privately, to OUT/../known/<run_id>.review.json (mode 600) for the reviewer's summary only.

Every raw value it replaces is also written, privately, to OUT/../known/<run_id>.txt (mode 600, under
rendered/, ignored by git) so the publish gate (scripts/publish_scan.py --known) can look for each value
anywhere in the bundle, whatever its shape. Provider-prefix rules need a tail of only 4 characters, and the
rules read through escaped quotes (\\", \\\\\\", => \\") of JSON printed inside a string.

Writes OUT/<run_id>/<sNN>.jsonl (whole session), OUT/<run_id>/<sNN>/NNNN.jsonl
(chunks of at most 1 MB) and OUT/<run_id>/index.json. OUT defaults to
rendered/transcripts, a private folder git ignores: nothing here goes under site/.
scripts/export_site.py copies a run from there into site/transcripts/ only after
scripts/redact_check.py passes on it. Index paths are relative to OUT's parent; each
session also records its first and last record's time (start, end: UTC) and its own
redaction counts, which export uses to place a session in the run's legs.
"""
import argparse
import collections
import datetime as dt
import glob
import json
import math
import os
import re
import shutil
import socket
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from report import is_session, root_of  # noqa: E402
import names_data as ND  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
ALLOWLIST = os.path.join(HERE, "name-allowlist.json")

CHUNK = 1_000_000
INPUT_MAX = 2000
RESULT_HEAD, RESULT_TAIL = 1000, 500
OWNER_HEAD, OWNER_TAIL = 6000, 2000  # owner prompts can be whole replayed transcripts (Alloy backends)
WINDOW = 20_000  # longer strings are redacted in head/tail windows only, since only those are emitted

DOC_EMAIL = re.compile(r"(?i)(@(?:[\w-]+\.)*(?:test|example|invalid|localhost)$|@example\.(?:com|org|net)$|"
                       r"^noreply@anthropic\.com$|^git@github\.com$)")
# Never a file name (\n@AGENTS.md read across an escaped separator, or an at sign before a name like b.ts).
FILE_TLD = r"(?:md|ts|tsx|js|jsx|mjs|ex|exs|eex|heex|py|rs|json|jsonl|ya?ml|txt|html?|css|toml|lock|sh|rb|go|sql|svg|png)"
# Not after a backslash: in JSON text "\n@transaction.atomic" is a newline and a Python decorator, not an address.
EMAIL = re.compile(r"(?<!\\)[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
FILE_NAME_AT = re.compile(r"(?i)@[A-Za-z0-9_-]+\." + FILE_TLD + r"$")  # one label and a file extension: a file name
# Start-of-token: not after a word character, or right after an escape (\n, \t) of a JSON string printed inside a string.
B = r"(?:(?<![A-Za-z0-9_])|(?<=\\[nrt]))"
UUID = re.compile(r"(?i)(?<![0-9a-f])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?![0-9a-f])")
KW = r"(?:key|token|secret|passw(?:or)?d|pwd|dsn|database_url|cookie|salt|signing|credential|auth)"
KW_UP = r"(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|PASS|PWD|DSN|DATABASE_URL|COOKIE|SALT|SIGNING|CREDENTIAL|AUTH|PRIVATE)"

QUOTE = r"(\\*[\"'])"  # a quote, escaped any number of times (JSON printed inside a string, and again)
T = r"[A-Za-z0-9_-]{4,}"  # a provider prefix's tail: 4 characters or more, never a longer minimum


# a file path: segments of lowercase words, digits, dots, dashes and underscores (no segment mixes case and digits)
PATH_LIKE = re.compile(r"(?:\.{1,2}/|/)?(?:[a-z0-9_.-]+/)+[a-z0-9_.-]*")


def has_upper_and_digit(v):
    return bool(re.search(r"[A-Z]", v) and re.search(r"\d", v))


# (kind, pattern, replacement, group holding the value replaced, condition on that value or None); applied in order.
SECRET_RULES = [
    ("private_key", re.compile(r"-----BEGIN[A-Z0-9 ]*(?:PRIVATE KEY|KEY|CERTIFICATE)[A-Z ]*-----.*?(?:-----END[A-Z0-9 ]*-----|$)",
                               re.S), "[secret]", 0, None),
    ("sops", re.compile(r"ENC\[[A-Z0-9_]+,data:[^\]]*\]"), "[secret]", 0, None),
    ("url_userinfo", re.compile(r"(?i)([a-z][a-z0-9+.-]*://)([^\s/@:\"'`\\]+:[^\s/@\"'`\\]*)@"), r"\1[secret]@", 2, None),
    ("token_prefix", re.compile(
        B + r"(?:sk-ant-" + T + r"|sk-(?:proj-|svcacct-|admin-)?" + T + r"|(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{4,}"
        r"|whsec_[A-Za-z0-9]{4,}|(?:sandbox-)?sq0(?:atp|atb|csp|idp|idb)-" + T + r"|EAAA" + T +
        r"|gh[pousr]_[A-Za-z0-9]{4,}|github_pat_[A-Za-z0-9_]{4,}|(?:AKIA|ASIA)[0-9A-Z]{4,}|gl(?:pat|dt|ptt|rt|cbt|soat)-" + T +
        r"|(?:xox[abposr]-|xapp-)" + T + r"|AIza" + T + r"|ya29\." + T + r"|GOCSPX-" + T + r"|pypi-AgE" + T + r"|npm_[A-Za-z0-9]{4,}|hf_[A-Za-z0-9]{4,}" +
        r"|hv[sb]\." + T + r"|SG\." + T + r"(?:\." + T + r")?|do[opr]_v1_[A-Za-z0-9]{4,}|fo1_" + T +
        r"|fm[12][a-z]?_[A-Za-z0-9_+/=-]{4,}|shp(?:at|ss|ca|pa)_[A-Za-z0-9]{4,}|lin_api_[A-Za-z0-9]{4,}|PMAK-" + T +
        r"|sntry[su]_[A-Za-z0-9=_-]{4,}|(?:glc|glsa)_[A-Za-z0-9_]{4,}|sbp_[A-Za-z0-9]{4,}|dp\.(?:st|ct|sa|scim|audit)\." + T +
        r"|SFMyNTY\.[A-Za-z0-9_.=-]+|age1[0-9a-z]{4,})"), "[secret]", 0, None),
    ("token_prefix", re.compile(B + r"hooks\.slack\.com/services/[A-Za-z0-9_/-]{4,}"), "[secret]", 0, None),
    ("age_key", re.compile(r"AGE-SECRET-KEY-1[0-9A-Z]+"), "[secret]", 0, None),
    ("jwt", re.compile(B + r"eyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{2,}"), "[secret]", 0, None),
    # payment-provider data: random card-on-file ids and nonces (the documented lowercase test values stay)
    ("payment_id", re.compile(B + r"(?:ccof|cnon):([A-Za-z0-9_-]{4,})"), "[secret]", 0,
     lambda v: has_upper_and_digit(v.split(":", 1)[1])),
    ("payment_id", re.compile(r"(?i)(\b(?:order|location|customer|payment|merchant|card|refund|invoice|subscription|"
                              r"source|application)_?id\b\\*[\"']?\s*(?:=>|[:=])\s*\\*[\"']?)([A-Za-z0-9:_-]{4,})"),
     r"\1[secret]", 2, has_upper_and_digit),
    ("oauth_code", re.compile(r"(?i)" + B + r"((?:user[_ ]?code|device[_ ]?code|verification code|one[- ]time code|enter (?:the )?code)"
                              r"[\\\"'\s:=]{1,8})([A-Z0-9]{4,}(?:-[A-Z0-9]{4,})*)"), r"\1[secret]", 2, None),
    ("header", re.compile(r"(?i)" + B + r"((?:proxy-)?authorization|set-cookie|cookie|x-api-key|api-key|x-auth-token)(\s*:\s*)"
                          r"([^\r\n\"'\\]+)"), r"\1\2[secret]", 3, None),
    ("bearer", re.compile(r"(?i)" + B + r"(bearer|basic)\s+(?!\[secret\])([A-Za-z0-9._~+/=-]{8,})"), r"\1 [secret]", 2,
     lambda v: not re.fullmatch(r"[A-Za-z][a-z]+(?:[-.][a-z]+)*\.?", v)),  # "basic authentication" is prose, not a token
    ("env_line", re.compile(r"(?:(?<![\w$])|(?<=\\[nrt]))((?:export\s+)?[A-Z][A-Z0-9_]*" + KW_UP + r"[A-Z0-9_]*\s*=\s*)"
                            r"(?![$\[{])((\\*)\"(?:(?!\3\")[^\n])*\3\"|(\\*)'(?:(?!\4')[^\n])*\4'|[^\s\"'`;&|)\\]+)"),
     r"\1[secret]", 2, None),
    ("env_line", re.compile(r"(?m)^(\s*[A-Z][A-Z0-9_]*" + KW_UP + r"[A-Z0-9_]*:[ \t]+)(?![$\[{|>])(\S[^\n]*)"), r"\1[secret]", 2,
     None),
    ("assignment", re.compile(r"(?i)(\b(?:secret_key_base|signing_salt|encryption_salt)\b[\\\"':=>,\s]{1,12}?)" + QUOTE +
                              r"(?!\[secret\]\2)((?:(?!\2)[^\n]){1,400}?)\2"), r"\1\2[secret]\2", 3, None),
    ("assignment", re.compile(r"(?i)(\b[\w.-]*" + KW + r"[\w.-]*(?:\\*[\"'])?\s*(?:=>|:|=)\s*)" + QUOTE + r"(?!\[secret\]\2)(?!\$\{)"
                              r"((?:(?!\2)[^\n]){1,400}?)\2"), r"\1\2[secret]\2", 3, None),
    ("keyword_value", re.compile(r"(?i)(" + B + r"(?:api[_-]?key|access[_-]?key|key|token|secret|password|passwd|authorization|bearer|"
                                 r"cookie|session|signature|salt|credential)s?\b[\\\"'\s:=,]{1,8})"
                                 r"(?=[A-Za-z0-9+/=_.-]{20,})(?=[^\s]*\d)([A-Za-z0-9+/=_.-]{20,})"), r"\1[secret]", 2,
     lambda v: not PATH_LIKE.fullmatch(v)),
]
URL_QUERY = re.compile(r"(?i)((?:https?|wss?|ftp)://[^\s?#\"'<>`)\]]+)\?(?!\[redacted\])([^\s#\"'<>`)\]]*)")
URL_FRAG = re.compile(r"(?i)((?:https?|wss?)://[^\s#\"'<>`)\]]+)#([^\s\"'<>`)\]]*=[^\s\"'<>`)\]]*)")
LONG_TOK_RX = re.compile(r"(?<![A-Za-z0-9+/=_-])[A-Za-z0-9+/=_-]{24,}(?![A-Za-z0-9+/=_-])")
LOCAL_HOST = re.compile(r"(?i)" + B + r"[a-z0-9][a-z0-9-]*\.local\b(?![.\w/-])")
IPV4 = re.compile(r"(?<![\d.])((?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\.(?:25[0-5]|2[0-4]\d|1?\d?\d)){3})(?![\d.])")
HOME_PATH = re.compile(r"/(?:Users|home)/[^/\s\"'`:]+")
VOLUME_PATH = re.compile(r"/Volume[s]/[^/\s\"'`:]+")
# The machine's temp folder (macOS names it after the user) and a mktemp folder in it, whose random name reads as a secret.
TEMP_PATH = re.compile(r"(?:/private)?/var/folders/[^/\s\"'`:]+/[^/\s\"'`:]+/T(?:/tmp\.[A-Za-z0-9]+)?")


def entropy(s):
    c = collections.Counter(s)
    return -sum(n / len(s) * math.log2(n / len(s)) for n in c.values())


def sequential(tok):
    """A run of 8 characters counting up (abcdefgh, 01234567): a hand-written test string, not a random token."""
    run = 1
    for a, b in zip(tok, tok[1:]):
        run = run + 1 if ord(b) == ord(a) + 1 and a.isalnum() and b.isalnum() else 1
        if run >= 8:
            return True
    return False


def high_entropy(tok):
    if not (re.search(r"[A-Z]", tok) and re.search(r"[a-z]", tok) and re.search(r"\d", tok)):
        return False
    if sequential(tok):
        return False
    segs = tok.split("/")
    if len(segs) >= 2 and not any(re.search(r"[A-Z]", x) and re.search(r"[a-z]", x) and re.search(r"\d", x) for x in segs):
        return False  # a path: no segment mixes upper, lower and digits (hexdocs.pm/app/0.1.0/AppWeb.Live)
    if re.fullmatch(r"[a-z]*(?:[A-Z][a-z]{2,}|\d{1,4})+", tok):
        return False  # a CamelCase identifier
    if tok.count("/") * 12 > len(tok) or tok.count("_") * 8 > len(tok) or tok.count("-") * 8 > len(tok):
        return False  # paths, snake_case and kebab-case identifiers
    return entropy(tok) >= (4.0 if len(tok) >= 32 else 4.2)


def is_public_ip(ip):
    a = [int(x) for x in ip.split(".")]
    return not (a[0] in (0, 10, 127) or a[0] >= 224 or (a[0] == 172 and 16 <= a[1] <= 31) or (a[0] == 192 and a[1] == 168)
                or (a[0] == 169 and a[1] == 254) or (a[0] == 100 and 64 <= a[1] <= 127))


def sh(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


class Identity:
    """The operator's names, emails, hosts and volumes, derived at runtime. Never written out."""

    def __init__(self, files):
        self.users, self.names, self.locals, self.emails, self.hosts, self.volumes = set(), set(), set(), set(), set(), set()
        for u in (os.environ.get("USER"), os.environ.get("LOGNAME"), os.path.basename(os.path.expanduser("~"))):
            if u:
                self.users.add(u)
        email = sh("git", "config", "user.email")
        if "@" in email:
            self.emails.add(email)
        name = sh("git", "config", "user.name")
        if name:
            self.names.add(name)
        for h in (socket.gethostname(), sh("scutil", "--get", "ComputerName"), sh("scutil", "--get", "LocalHostName"),
                  sh("scutil", "--get", "HostName")):
            if h:
                h = re.sub(r"(?i)\.local$", "", h)
                self.hosts.update({h, h.replace(" ", "-"), h.replace("’", "").replace("'", "").replace(" ", "-")})
        if os.path.isdir("/Volumes"):
            self.volumes.update(v for v in os.listdir("/Volumes") if not v.startswith("."))
        for f in files:
            self._scan(f)
        for e in self.emails:
            self.locals.add(e.split("@")[0])
        self.users = {u for u in self.users if len(u) >= 3}
        self.locals = {u for u in self.locals if len(u) >= 3}
        self.hosts = {h for h in self.hosts if len(h) >= 3}

    def _scan(self, f):
        with open(f, errors="replace") as fh:
            for line in fh:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(d, dict):
                    continue
                cwd = d.get("cwd")
                if isinstance(cwd, str):
                    m = re.match(r"/(?:Users|home)/([^/]+)", cwd)
                    if m:
                        self.users.add(m.group(1))
                    m = re.match(r"/Volume[s]/([^/]+)", cwd)
                    if m:
                        self.volumes.add(m.group(1))
                if d.get("type") in ("user", "assistant") or "@" not in line:
                    continue
                # Claude Code states the signed-in account's email in its session context.
                for m in re.finditer(r"(?:user'?s email(?: address)? is|\"userEmail\"\s*:\s*\"[^\"@]*?)\s*(" + EMAIL.pattern + ")", line):
                    if not DOC_EMAIL.search(m.group(1)):
                        self.emails.add(m.group(1))


# ---------- the name layer: known real names, other projects, the fiction allowlist, and names found in prose

NAME_PARTS = re.compile(r"[A-Za-z][A-Za-z'’-]*[A-Za-z]")
NOT_PERSON = re.compile(r"(?i)claude|anthropic|\[bot\]|\bbot\b|github|actions?\b|dependabot|renovate|noreply|codemyspec|"
                        r"code.my.spec|spex|runner|^root$|^admin$|^user$|^unknown$|^test|^eval snapshot$")


def name_parts(name):
    """A full name's parts worth matching on their own: 3+ letters, not a common English word."""
    return {p for p in NAME_PARTS.findall(name) if len(p) >= 3 and p.lower() not in ND.STOPWORDS}


def allow_tokens(entries):
    """Single words allowed on their own: one-word entries, and each word of a persona's or business's full name."""
    out = set()
    for e in entries:
        if " " not in e["name"]:
            out.add(e["name"].lower())
        elif e["kind"] in ("persona", "other"):
            out.update(t.lower() for t in NAME_PARTS.findall(e["name"]))
    return out


def load_allowlist(path=ALLOWLIST):
    with open(path) as fh:
        data = json.load(fh)
    for i, e in enumerate(data):
        if not (isinstance(e, dict) and set(e) == {"name", "kind", "reason"} and e["kind"] in
                ("persona", "product", "place", "other") and str(e["reason"]).strip() and str(e["name"]).strip()):
            raise ValueError(f"name-allowlist.json entry {i}: exactly name, kind (persona|product|place|other), reason")
    return data


# Names in prose. TOK is one capitalised word; a name is never inside code (callers pass prose with code taken out).
TOK = r"[A-Z][a-z]+(?:[-'’][A-Z][a-z]+)?"
SURNAME = r"(?:Mc[A-Z][a-z]+|O['’][A-Z][a-z]+|" + TOK + r")"
FUNCTION_WORDS = {"the", "a", "an", "and", "or", "of", "in", "on", "at", "to", "for", "with", "by", "from", "is", "was",
                  "as", "but", "if", "then", "so", "not", "no", "yes", "it", "this", "that", "we", "i", "you", "he", "she"}
RX_PAIR = re.compile(r"(?<![\w.@/$:#-])(" + TOK + r")[ \t]+(" + SURNAME + r")(?![\w@/(])")
RX_HONORIFIC = re.compile(r"(?<![\w.])(?:" + "|".join(ND.HONORIFICS) + r")\.?[ \t]+(" + TOK + r"(?:[ \t]+" + SURNAME +
                          r")?)(?![\w@/(])")
RX_GREETING = re.compile(r"(?m)(?:^|(?<=[.!?>]\s)|(?<=[.!?>]))[ \t>*_-]*(?:" + "|".join(re.escape(g) for g in ND.GREETINGS) +
                         r")[ \t,:]+(" + TOK + r"(?:[ \t]+" + SURNAME + r")?)(?=[\s,.!:;)]|$)")
RX_POSSESSIVE = re.compile(r"(?<![\w.@/$:#-])(" + TOK + r")(?=['’]s\b)")
RX_MIDSENTENCE = re.compile(r"(?<=[a-z0-9,;)] )(" + TOK + r")(?![\w.@/(\[{-]*[\w(])")
RX_EMAIL_LOCAL = re.compile(r"(?<![\w.%+-])([a-z]+)[._]([a-z]+)(?=@[A-Za-z0-9-]+\.)")
CODE_SPAN = re.compile(r"```.*?(?:```|$)|~~~.*?(?:~~~|$)|`[^`\n]*`|<(?:code|pre)>.*?</(?:code|pre)>", re.S)


def is_given(w):
    w = w.lower()
    return w in ND.GIVEN_NAMES and w not in ND.STOPWORDS


def find_names(text):
    """[(start, end, rule)]: spans of text that look like a person's name. text is prose with code removed."""
    out = []
    for m in RX_PAIR.finditer(text):
        a, b = m.group(1), m.group(2)
        if is_given(a) and b.lower() not in ND.NOT_SURNAME and b.lower() not in FUNCTION_WORDS:
            out.append((m.start(), m.end(), "pair"))
    for m in RX_HONORIFIC.finditer(text):
        out.append((m.start(1), m.end(1), "honorific"))
    for m in RX_GREETING.finditer(text):
        w = m.group(1).split()[0]
        if w.lower() not in ND.STOPWORDS and w.lower() not in FUNCTION_WORDS and w.lower() not in ND.NOT_SURNAME:
            out.append((m.start(1), m.end(1), "greeting"))
    for m in RX_POSSESSIVE.finditer(text):
        if is_given(m.group(1)):
            out.append((m.start(1), m.end(1), "possessive"))
    for m in RX_MIDSENTENCE.finditer(text):
        if is_given(m.group(1)):
            out.append((m.start(1), m.end(1), "given"))
    for m in RX_EMAIL_LOCAL.finditer(text):
        if is_given(m.group(1)) and len(m.group(2)) >= 2:
            out.append((m.start(), m.end(), "email_local"))
    out.sort(key=lambda x: (x[0], -x[1]))
    merged = []
    for s, e, r in out:  # overlapping spans: the earliest, longest wins
        if merged and s < merged[-1][1]:
            continue
        merged.append((s, e, r))
    return merged


def prose_parts(text):
    """[(start, end)] of text outside code: fenced blocks, inline code and <code>/<pre> are left out."""
    parts, i = [], 0
    for m in CODE_SPAN.finditer(text):
        if m.start() > i:
            parts.append((i, m.start()))
        i = m.end()
    if i < len(text):
        parts.append((i, len(text)))
    return parts


def word_alternation(words, case=False):
    """One regex matching any of words whole (not inside a longer word of letters or digits), case ignored unless case."""
    words = sorted({w for w in words if w}, key=lambda w: (-len(w), w))
    if not words:
        return None
    # whole word, also right after an escape (\n, \t) of JSON printed inside a string
    return re.compile(("" if case else "(?i)") + r"(?:(?<![A-Za-z0-9])|(?<=\\[nrt]))(?:" +
                      "|".join(re.escape(w) for w in words) + r")(?![A-Za-z0-9])")


def project_variants(name):
    """acme_widgets -> acme_widgets, acme-widgets, acme widgets, acmewidgets, AcmeWidgets (matched case-insensitively)."""
    parts = [p for p in re.split(r"[-_ .]+", name) if p]
    out = {name}
    if len(parts) > 1:
        out.update({"_".join(parts), "-".join(parts), " ".join(parts), "".join(parts)})
    return out


GENERIC_DIRS = {"github", "code", "src", "source", "projects", "project", "repos", "repo", "work", "worktrees", "worktree",
                "tmp", "temp", "var", "private", "home", "users", "volumes", "documents", "desktop", "downloads", "library",
                "caches", "cache", "claude", "config", "app", "apps", "spec", "specs", "plant", "copies", "runs", "transcripts",
                "sessions", "scratchpad", "node_modules", "deps", "build", "dist", "lib", "test", "tests", "plugins",
                "marketplaces", "workflow", "evals"}
OWN_NAME = re.compile(r"(?i)^(?:drill|plant|codemyspec|code[-_]my[-_]spec|base[-_]crm|auction|evals?|crm)(?:$|[-_])")
SEGMENT = re.compile(r"(?:/(?:Users|home)/[^/\"'\s\\]+|/Volume[s]/[^/\"'\\]+)/(?:[^/\"'\s\\]+/)*?(?:github|code|src|projects|repos|"
                     r"work|dev)/([A-Za-z0-9_.-]{3,80})")
# The signed-in account's names, where Claude Code's session metadata records them (no generic displayName: agents'
# own tools use that key for phases and stages).
DISPLAY = re.compile(r"\\*\"(?:organi[sz]ation_?[Nn]ame|orgName|accountName|account_name|userDisplayName|accountDisplayName)"
                     r"\\*\"\s*:\s*\\*\"([^\"\\]{2,80})")
TRAILER = re.compile(r"(?i)(?:co-authored-by|signed-off-by|reviewed-by|reported-by|helped-by)\s*:\s*([^<\n\\\"]{2,80}?)\s*<")
CMS_PROJECT = re.compile(r"\\*\"(?:project_name|projectName|project_slug|active_project)\\*\"\s*:\s*\\*\"([^\"\\]{2,80})")


def git_people(d):
    """(names, emails) of every author and committer in the git history of folder d."""
    out = sh("git", "-C", d, "log", "--all", "--format=%an%x09%ae%x09%cn%x09%ce")
    names, emails = set(), set()
    for line in out.splitlines():
        f = line.split("\t")
        if len(f) == 4:
            names.update({f[0], f[2]})
            emails.update({f[1], f[3]})
    return names, emails


def git_remote_names(d):
    out = set()
    for line in sh("git", "-C", d, "remote", "-v").splitlines():
        p = line.split()
        if len(p) >= 2:
            m = re.search(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?$", p[1])
            if m:
                out.update({m.group(1), m.group(2)})
    return out


def run_dirs(repo=REPO):
    return sorted(os.path.dirname(f) for f in glob.glob(os.path.join(repo, "evals", "runs", "*", "run.json")))


def fiction_sources(repo=REPO, spec_dirs=None):
    """The public briefs and the judge suites' journeys, steps, tests, world and fixtures: the eval's own fiction."""
    files = []
    for ef in sorted(glob.glob(os.path.join(repo, "specs", "*", "eval.json"))):
        with open(ef) as fh:
            ev = json.load(fh)
        for b in ev.get("briefs", []):
            if b.get("file"):
                files.append(os.path.join(repo, b["file"].partition("#")[0]))
    for sd in spec_dirs if spec_dirs is not None else default_spec_dirs(repo):
        for sub in ("journeys", "steps", "tests", "fixtures"):
            files += sorted(glob.glob(os.path.join(sd, sub, "**", "*.*"), recursive=True))
        if os.path.exists(os.path.join(sd, "world.ts")):
            files.append(os.path.join(sd, "world.ts"))
    return [f for f in files if os.path.isfile(f) and not f.endswith((".png", ".jpg", ".gif", ".webp"))]


def default_spec_dirs(repo=REPO):
    return [os.path.join(os.path.dirname(repo), "base_crm_spec"), os.path.join(os.path.dirname(repo), "auction_spec")]


STRING_LIT = re.compile(r"'((?:\\.|[^'\\\n])*)'|\"((?:\\.|[^\"\\\n])*)\"|`((?:\\.|[^`\\])*)`")
FIXTURE_PASS_RX = re.compile(r"(?i)pass(?:word)?\w*\s*[:=]\s*['\"`]([^'\"`\s]{6,})['\"`]|"
                              r"(?:fill|type)\w*\([^)]*pass\w*[^)]*,\s*['\"`]([^'\"`\s]{6,})['\"`]")


def spec_fixtures(spec_dirs=None, repo=REPO):
    """{value: kind}: the judge suites' own synthetic test data (users' passwords, phones, emails and the payment
    provider's public test card nonces), read from their steps/, fixtures/ and world.ts. Short by construction."""
    out = {}
    for sd in spec_dirs if spec_dirs is not None else default_spec_dirs(repo):
        files = sorted(glob.glob(os.path.join(sd, "steps", "**", "*.ts"), recursive=True))
        files += sorted(glob.glob(os.path.join(sd, "fixtures", "**", "*.*"), recursive=True))
        if os.path.exists(os.path.join(sd, "world.ts")):
            files.append(os.path.join(sd, "world.ts"))
        for f in files:
            try:
                with open(f) as fh:
                    code = fh.read()
            except (UnicodeDecodeError, OSError):
                continue
            for m in FIXTURE_PASS_RX.finditer(code):
                out[m.group(1) or m.group(2)] = "password"
            for m in STRING_LIT.finditer(code):
                s = next(g for g in m.groups() if g is not None)
                if re.fullmatch(r"(?:cnon|ccof):[\w-]{4,}", s):
                    out[s] = "card_nonce"
                elif any(p.fullmatch(s) for p in PHONES):
                    out[s] = "phone"
                elif re.fullmatch(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", s):
                    out[s] = "email"
    return out


class People:
    """Known real names, other projects' names and the fiction allowlist, all harvested at runtime and never written
    to a tracked file. Built once for all runs (a project seen in one run's metadata is redacted in every run)."""

    def __init__(self, repo=REPO, spec_dirs=None, runs=None, extra_names=()):
        self.repo = repo
        self.known, self.emails, self.users = set(), set(), set()
        self.credited = set()  # copyright holders and authors found in dependency text while rendering
        self.projects, self.own = set(), set()
        self.allow = load_allowlist()
        self.allow_full = {e["name"].lower() for e in self.allow}
        self.allow_tokens = allow_tokens(self.allow)
        self.orgs = {e["name"].lower() for e in self.allow if e["reason"].startswith("GitHub organisation")}
        self.fiction = set()
        self.stats = collections.Counter()
        self._harvest(runs if runs is not None else run_dirs(repo), extra_names)
        self._fiction(spec_dirs)
        self.fixtures = spec_fixtures(spec_dirs, repo)
        self._compile()

    @classmethod
    def synthetic(cls, known=(), projects=(), fiction=(), fixtures=None):
        """People without the harvest, for tests: the given names, projects, fiction and fixtures only."""
        p = cls.__new__(cls)
        p.repo, p.known, p.emails, p.users, p.own = REPO, set(), set(), set(), set()
        p.allow = load_allowlist()
        p.allow_full = {e["name"].lower() for e in p.allow}
        p.allow_tokens = allow_tokens(p.allow)
        p.credited = set()
        p.orgs = {e["name"].lower() for e in p.allow if e["reason"].startswith("GitHub organisation")}
        p.stats = collections.Counter()
        for n in known:
            p._add_name(n, "test")
        p.projects = set(projects)
        p.fiction = {f.lower() for f in fiction}
        p.fixtures = dict(fixtures or {})
        p._compile()
        return p

    def _add_name(self, n, how):
        n = " ".join(str(n).split())
        if len(n) < 3 or "@" in n:
            return
        if NOT_PERSON.search(n) or n.lower() in self.allow_full:
            self.stats["not a person: " + how] += 1
            return
        self.stats[how] += 1
        if n.lower() not in ND.STOPWORDS:
            self.known.add(n)
        self.known.update(name_parts(n))

    def _harvest(self, runs, extra):
        for n in (sh("git", "config", "user.name"), sh("git", "config", "--global", "user.name"), sh("id", "-F"), *extra):
            if n:
                self._add_name(n, "operator")
        for u in (os.environ.get("USER"), os.environ.get("LOGNAME"), os.path.basename(os.path.expanduser("~"))):
            if u and len(u) >= 3:
                self.users.add(u)
        own_remotes = set()
        for run in runs:
            self.own.add(os.path.basename(run))
            folders = [os.path.join(run, "app")] + sorted(glob.glob(os.path.join(run, "copies", "*"))) + \
                sorted(glob.glob(os.path.join(run, "source", "*"))) + [os.path.join(run, "source")] + \
                sorted(glob.glob(os.path.join(run, "plant", "*")))
            for d in folders:
                if not os.path.isdir(os.path.join(d, ".git")) and not os.path.isfile(os.path.join(d, ".git")):
                    continue
                names, emails = git_people(d)
                for n in names:
                    self._add_name(n, "git")
                self.emails.update(e for e in emails if "@" in e and not DOC_EMAIL.search(e))
                rem = git_remote_names(d)
                if d.endswith(os.sep + "app"):
                    own_remotes |= rem
                    self.own.add(os.path.basename(os.path.realpath(d)))
                else:
                    self.projects |= rem
            for f in glob.glob(os.path.join(run, "transcripts", "**", "*.jsonl"), recursive=True):
                self._scan_raw(f)
        self.own |= own_remotes
        self.projects = {p for p in self.projects - self.own if self._project_ok(p)}
        for e in self.emails:
            loc = e.split("@")[0]
            if len(loc) >= 3:
                self.users.add(loc)

    def _scan_raw(self, f):
        with open(f, errors="replace") as fh:
            for line in fh:
                if "/github/" in line or "/code/" in line or "/projects/" in line or "/repos/" in line:
                    for m in SEGMENT.finditer(line):
                        self.projects.add(m.group(1))
                if '"cwd"' in line:
                    m = re.search(r'"cwd":\s*"/(?:Users|home)/([^/"]+)', line)
                    if m:
                        self.users.add(m.group(1))
                low = line[:200000].lower()
                if "-by" in low:
                    for m in TRAILER.finditer(line):
                        self._add_name(m.group(1), "trailer")
                if "name" in low:
                    for m in DISPLAY.finditer(line):
                        self._add_name(m.group(1), "account")
                if "project" in low:
                    for m in CMS_PROJECT.finditer(line):
                        self.projects.add(m.group(1))

    def _project_ok(self, p):
        base = p.lower()
        if len(base) < 4 or base in GENERIC_DIRS or base in ND.STOPWORDS or OWN_NAME.match(base) or base[0] in ".-" \
                or "." in base:
            return False  # a file, a dotted cache folder, or Claude Code's encoded folder name for a path
        if base in self.allow_full or base.replace("-", " ") in self.allow_full or re.fullmatch(r"[\d.v-]+", base):
            return False
        if re.search(r"\.(?:md|json|jsonl|txt|ts|js|ex|exs|py|rs|toml|ya?ml|log|lock|sh|html)$", base):
            return False
        return True

    def _fiction(self, spec_dirs):
        for f in fiction_sources(self.repo, spec_dirs):
            with open(f, errors="replace") as fh:
                text = fh.read()
            for s, e, _r in find_names(text):
                self.fiction.update(t.lower() for t in NAME_PARTS.findall(text[s:e]))
            for m in re.finditer(r"(?<![\w.-])" + TOK + r"(?:[ \t]+" + SURNAME + r")?", text):
                toks = m.group(0).split()
                if is_given(toks[0]):
                    self.fiction.update(t.lower() for t in toks)
            for m in re.finditer(r"([A-Za-z]+)[._]?([A-Za-z]*)@[\w-]+\.(?:test|example|invalid)\b", text):
                if is_given(m.group(1)):
                    self.fiction.update(x.lower() for x in m.groups() if x)
        known_low = {k.lower() for k in self.known}
        self.fiction -= known_low

    def _compile(self):
        self.known_low = {k.lower() for k in self.known}
        self.rx_known = word_alternation(self.known)
        variants = set()
        for p in self.projects:
            variants |= {v for v in project_variants(p) if len(v) >= 4}
        self.rx_projects = word_alternation(variants)

    def allowed(self, name):
        """True when a name found in prose is fiction, a product or another allowlisted entry, and not a known name."""
        low = " ".join(name.lower().split())
        toks = [t.lower() for t in NAME_PARTS.findall(name)] or [low]
        if any(t in self.known_low for t in toks):
            return False
        if low in self.allow_full:
            return True
        return all(t in self.fiction or t in self.allow_tokens for t in toks)


# Phone numbers in any common form: North American (555 too), international with a +, and digits after a phone keyword.
PHONES = [
    re.compile(r"(?:\+?1[ .-]?)?\(\d{3}\)[ .-]?\d{3}[ .-]\d{4}"),
    re.compile(r"(?:\+?1[ .-])?[2-9]\d{2}[ .-]\d{3}[ .-]\d{4}"),
    re.compile(r"\+\d{1,3}(?:[ .-]?\(?\d{1,4}\)?){2,5}"),
]
PHONE_RX = re.compile(r"(?<![\w+.:/=#-])(?:" + "|".join(p.pattern for p in PHONES) + r")(?![\w.-]*\d)(?![\w])")
PHONE_KW = re.compile(r"(?i)(\b(?:phone|tel|mobile|cell|fax|sms|whatsapp)\w*\\*[\"']?\s*(?:=>|[:=])?\s*\\*[\"']?)(\+?\d{10,15})\b")
ADDRESS = re.compile(r"(?<![\w-])\d{1,5}[ \t]+(?:[NSEW]\.?[ \t]+)?(?:[A-Z][a-z]+[ \t]+){1,3}(?:Street|St|Avenue|Ave|Road|Rd|"
                     r"Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|Way|Place|Pl|Terrace|Parkway|Pkwy|Highway|Hwy|Square|Sq|"
                     r"Circle|Cir|Crescent|Close|Row|Mews|Gardens)\b\.?(?:,?[ \t]+(?:Apt|Suite|Unit|Flat|#)\.?[ \t]*\w+)?")
CODE_ATTRS = {"moduledoc", "doc", "spec", "impl", "type", "typep", "opaque", "typedoc", "callback", "macrocallback",
              "behaviour", "behavior", "derive", "tag", "moduletag", "describetag", "enforce_keys", "primary_key",
              "foreign_key_type", "schema_prefix", "timestamps_opts", "required", "optional", "pytest", "property",
              "staticmethod", "classmethod", "dataclass", "app", "router", "endpoint", "media", "import", "apply",
              "tailwind", "layer", "keyframes", "font", "param", "returns", "return", "example", "deprecated", "todo",
              "see", "here", "channel", "everyone", "latest", "next", "types", "component", "injectable", "test",
              "override", "plugin", "source", "theme", "utility", "variant", "custom", "config", "inner_block",
              "flash", "form", "field", "rest", "socket", "conn", "streams", "current_user", "current_scope", "page_title",
              "live_action", "myself", "me", "you", "all", "main", "dev", "beta", "canary", "rc", "agent", "claude",
              "mention", "file", "path", "url", "id", "name", "html", "click", "submit", "change", "event"}
CODE_LINE = re.compile(r"[{}=<>|;\\\[\]]|\bdo\b|\bdef\b|->|::|\bend\b|\(\s*@|@\w+[?(\[]|\w\(")
HANDLE = re.compile(r"(?<![\w@./+:\\-])@([A-Za-z][A-Za-z0-9-]{1,38})(?![\w@/(=:-])(?!\.\w)")
TOOL_ID = re.compile(r"(?<![A-Za-z0-9])(?:srv)?toolu_[A-Za-z0-9]{6,}")
# A LiveView DOM id: phx- and a random tail; the tail of an m<N>- id needs no digit of its own (m11-phx-GHkQ...).
PHX_ID = re.compile(r"(?<![A-Za-z0-9-])(?:m\d+-phx-(?=[A-Za-z0-9_-]*[A-Z])|phx-(?=[A-Za-z0-9_-]*[A-Z])(?=[A-Za-z0-9_-]*\d))"
                    r"[A-Za-z0-9_-]{8,}")
INTERVIEW_ID = re.compile(r"(?<=interview-)(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{6,}(?![0-9A-Za-z])")
# Credits an agent reads in dependencies: copyright holders, author metadata, commit trailers, personal-site URLs.
YEARS = r"(?:\d{4}(?:\s*[-–,]\s*\d{2,4})*,?\s+)"
COPYRIGHT = re.compile(r"(?i)((?:\b|(?<=\\[nrt]))copyright\s*(?:\(c\)|©)\s*" + YEARS + r"?|(?:\b|(?<=\\[nrt]))copyright\s+" + YEARS + r"(?:\(c\)\s*|©\s*)?|"
                       r"©\s*" + YEARS + r"?|(?:\b|(?<=\\[nrt]))SPDX-FileCopyrightText:\s*(?:\(c\)\s*|©\s*)?" + YEARS + r"?)"
                       r"(?!\[name\])([A-Za-z][^\n\\\"'<>`|]{0,80}?)(?=\s*(?:<|\(|\\[nrt\"]|[\"'`|]|\.?\s*$|\.\s|\n|$))")
TRAILER_NAME = re.compile(r"(?i)((?:\b|(?<=\\[nrt]))(?:signed-off-by|co-authored-by|reviewed-by|reported-by|helped-by|acked-by|tested-by):[ \t]*)"
                          r"(?!\[name\])(?!claude\b)([^<\n\\\"]{1,80}?)(?=[ \t]*(?:<|\\[nrt\"]|\n|$))")
GITLOG_NAME = re.compile(r"((?:^|(?<=\n)|(?<=\\n))(?:Author|Commit):[ \t]+)(?!\[name\])(?!Claude\b)([^<\n\\]{1,80}?)(?=[ \t]*<)")
AT_AUTHOR = re.compile(r"(@author[ \t]+)(?!\[name\])([A-Z][^\n\\<*\"]{1,60}?)(?=[ \t]*(?:<|\\[nrt]|\*/|\n|$))")
AUTHOR_KV_RX = re.compile(r"(?i)(\b(?:authors?|maintainers?|contributors?)\\*[\"']?[ \t]*(?:=>|[:=])[ \t]*)([^\n]{1,300}?)(?=\\n|\n|$)")
QUOTED = re.compile(r"(\\*[\"'])([^\"'\\\n]{2,80})(\1)")
NAMEISH = re.compile(r"[A-Z][\w'’.-]*(?:[ \t]+[A-Z][\w'’.-]*)*(?:[ \t]*<[^>\s]*>)?")
GH_PAGES = re.compile(r"(?i)(?<![\w.-])([a-z0-9][a-z0-9-]{0,38})(\.github\.io)\b")
PROFILE = re.compile(r"(?i)(?<![\w.-])((?:www\.)?(?:github\.com|gitlab\.com|twitter\.com|x\.com|hex\.pm/users|npmjs\.com/~)/?)"
                     r"(?<=[/~])(?!\[handle\])([A-Za-z0-9][A-Za-z0-9_.-]{0,38})(?![A-Za-z0-9_-])")
GH_RESERVED = {"orgs", "settings", "login", "features", "marketplace", "apps", "sponsors", "topics", "search", "about",
               "pricing", "enterprise", "security", "notifications", "explore", "new", "issues", "pulls", "site",
               "contact", "customer-stories", "readme", "collections", "trending", "events", "codespaces", "copilot",
               "home", "i", "intent", "share", "hashtag", "users", "packages", "package", "advisories", "user-attachments",
               "assets", "raw", "blob", "tree"}
CARD = re.compile(B + r"(?:cnon|ccof):[A-Za-z0-9_-]{3,}")


# Tool input keys whose values are prose (an agent's brief, a question, a message, a commit or issue text).
PROSE_KEYS = {"prompt", "description", "message", "question", "questions", "header", "subject", "body", "title", "text",
              "summary", "notes", "note", "reason", "answer", "answers", "activeForm", "label", "comment"}
MD_KEYS = {"content", "new_string", "old_string", "edits"}


class Redactor:
    def __init__(self, ident, app_roots, counts, known=None, people=None, review=None):
        self.counts = counts
        self.known = known if known is not None else set()  # (kind, raw value replaced): the private side file
        self.people = people
        self.review = review if review is not None else collections.Counter()  # (kind, value): rendered/_review only
        self.found = set()  # names found in prose, replaced again wherever else they appear in the run
        self.ids = {}
        self.fixture_rx = None
        if people is not None:
            secrets = [v for v, k in people.fixtures.items() if k in ("password",) and len(v) >= 6]
            if secrets:
                self.fixture_rx = re.compile("|".join(re.escape(v) for v in sorted(secrets, key=lambda v: (-len(v), v))))
        lits = []  # (kind, literal, replacement), longest first
        for r in app_roots:
            lits.append(("app_path", r, "~/app"))
        for v in ident.volumes:
            for form in (v, v.replace(" ", "\\ "), v.replace(" ", "%20")):
                lits.append(("path", "/Volumes/" + form, "~"))
            lits.append(("path", "-Volumes-" + re.sub(r"[^A-Za-z0-9]", "-", v), "~"))
        for u in ident.users:
            lits.append(("path", "-Users-" + u, "~"))
        for e in ident.emails:
            lits.append(("email", e, "[email]"))
        for n in ident.names:
            lits.append(("identity", n, "[name]"))
        for u in ident.users | ident.locals:
            lits.append(("identity", u, "[user]"))
        for h in ident.hosts:
            lits.append(("host", h, "[host]"))
        lits.sort(key=lambda x: -len(x[1]))
        self.paths = [(k, re.compile(r"(?<![\w.-])" + re.escape(s) if k == "app_path" else re.escape(s)), rep)
                      for k, s, rep in lits if k in ("app_path", "path")]
        self.literals = [(k, re.compile(re.escape(s), re.I), rep) for k, s, rep in lits if k not in ("app_path", "path")]

    def _keep(self, kind, value):
        value = value.strip("\\\"'`") if value else value  # the value itself, not the quotes it stood in
        if value:
            self.known.add((kind, value))

    def _sub(self, kind, pat, rep, s, group=0, cond=None):
        def one(m):
            v = m.group(group)
            if cond is not None and not cond(v):
                return m.group(0)
            self.counts[kind] += 1
            self._keep(kind, v)
            return m.expand(rep)
        return pat.sub(one, s)

    def _uuid(self, m):
        k = m.group(0).lower()
        if k not in self.ids:
            self.ids[k] = f"[id-{len(self.ids) + 1}]"
        self.counts["uuid"] += 1
        self._keep("uuid", m.group(0))
        return self.ids[k]

    def _alias(self, kind):
        def one(m):
            k = m.group(0)
            if k not in self.ids:
                self.ids[k] = f"[id-{len(self.ids) + 1}]"
            self.counts[kind] += 1
            self._keep(kind, k)
            return self.ids[k]
        return one

    def _phone(self, m):
        if not 10 <= len(re.sub(r"\D", "", m.group(0))) <= 15:
            return m.group(0)
        self.counts["phone"] += 1
        self._keep("phone", m.group(0))
        return "[phone]"

    def _name(self, kind, value):
        self.counts[kind] += 1
        self.review[(kind, value)] += 1
        if kind == "credit" and self.people is not None:
            self.people.credited.add(value)

    def _known_name(self, m):
        self._name("known_name", m.group(0))
        return "[name]"

    def _project(self, m):
        self._name("project", m.group(0))
        return "[project]"

    def _handle(self, m):
        h = m.group(1)
        before, after = m.string[max(0, m.start() - 4):m.start()], m.string[m.end():m.end() + 8]
        if before.lower() == "the " or re.match(r"\s+assigns?\b", after):
            return m.group(0)  # "the @auction assign": a template assign named in prose
        if h.lower() in CODE_ATTRS or h.lower() in ND.STOPWORDS or (self.people and h.lower() in self.people.allow_full) \
                or re.fullmatch(r"[a-z]+", h) and h in ND.NOT_SURNAME:
            return m.group(0)
        self._name("handle", h)
        return "[handle]"

    def _org_ok(self, h):
        p = self.people
        return h.lower() in GH_RESERVED or (p is not None and (h.lower() in p.allow_full or h.lower() in p.orgs))

    def credits(self, s):
        """Copyright holders, author metadata, commit trailers and personal-site URLs: the holder or handle goes,
        the words and years stay. Claude on its attribution line stays."""
        if not s:
            return s

        def holder(m):
            v = m.group(2).strip()
            if not v or v.lower().startswith(("claude", "[name]", "notice", "and ", "the copyright", "holder", "owner",
                                              "year", "<year>", "[year]", "yyyy", "license", "info")):
                return m.group(0)
            self._name("credit", v)
            return m.group(1) + "[name]"
        s = COPYRIGHT.sub(holder, s)
        s = TRAILER_NAME.sub(holder, s)
        s = GITLOG_NAME.sub(holder, s)
        s = AT_AUTHOR.sub(holder, s)

        def author(m):
            val = m.group(2)
            new = QUOTED.sub(lambda q: q.group(1) + "[name]" + q.group(3) if NAMEISH.fullmatch(q.group(2).strip())
                             and not q.group(2).lower().startswith("claude") and not (self.people and q.group(2).lower()
                                                                                     in self.people.allow_full) else q.group(0), val)
            if new == val and NAMEISH.fullmatch(val.strip().rstrip(",")) and " " in val.strip() \
                    and not val.lower().startswith("claude"):
                new = "[name]"
            if new != val:
                self._name("credit", val)
            return m.group(1) + new
        s = AUTHOR_KV_RX.sub(author, s)

        def pages(m):
            if self._org_ok(m.group(1)):
                return m.group(0)
            self._name("handle", m.group(1))
            return "[handle]" + m.group(2)
        s = GH_PAGES.sub(pages, s)

        def profile(m):
            if self._org_ok(m.group(2)):
                return m.group(0)
            self._name("handle", m.group(2))
            return m.group(1) + "[handle]"
        return PROFILE.sub(profile, s)

    def handles(self, s):
        """@handle mentions of people on prose lines (a line with code punctuation holds assigns and attributes)."""
        if "@" not in s:
            return s
        out = []
        for line in s.split("\n"):
            if "@" in line and not CODE_LINE.search(line):
                line = HANDLE.sub(self._handle, line)
            out.append(line)
        return "\n".join(out)

    def names_in_prose(self, s):
        """Names found by find_names in the prose parts of s (code left alone), minus the allowlist: [name]."""
        if not s or not re.search(r"[A-Z]|@", s):
            return s
        out, last = [], 0
        for a, b in prose_parts(s):
            part = s[a:b]
            spans = []
            for x, y, r in find_names(part):
                if self.people and self.people.allowed(part[x:y]):
                    self.review[("allowed_" + r, part[x:y])] += 1  # kept: fiction or allowlist (review counts only)
                else:
                    spans.append((x, y, r))
            pieces, i = [], 0
            for x, y, r in spans:
                pieces.append(part[i:x])
                v = part[x:y]
                self.found.add(v)
                self._name("name_" + r, v)
                pieces.append("[name]")
                i = y
            pieces.append(part[i:])
            out.append(s[last:a])
            out.append(self.handles("".join(pieces)))
            last = b
        out.append(s[last:])
        return "".join(out)

    def personal(self, s, prose=False):
        """The name layer and the identifiers: ids aliased, card ids and fixture passwords, phones, addresses, known
        real names, other projects, and in prose the names and @handles a heuristic finds."""
        if not s:
            return s
        s = TOOL_ID.sub(self._alias("tool_id"), s)
        s = PHX_ID.sub(self._alias("dom_id"), s)
        s = INTERVIEW_ID.sub(self._alias("copy_id"), s)
        s = self._sub("card_id", CARD, "[secret]", s)
        if self.fixture_rx is not None:
            s = self._sub("fixture_secret", self.fixture_rx, "[secret]", s)
        s = self._sub("phone", PHONE_KW, r"\1[phone]", s, 2)
        s = PHONE_RX.sub(self._phone, s)
        s = self._sub("address", ADDRESS, "[address]", s)
        s = self.credits(s)
        p = self.people
        if p is not None and p.rx_known is not None:
            s = p.rx_known.sub(self._known_name, s)
        if p is not None and p.rx_projects is not None:
            s = p.rx_projects.sub(self._project, s)

        def local(m):
            v = m.group(0)
            if not is_given(m.group(1)) or (p is not None and p.allowed(m.group(1) + " " + m.group(2))):
                return v
            self._name("name_email_local", v)
            return "[name]"
        s = RX_EMAIL_LOCAL.sub(local, s)
        if prose:
            s = self.names_in_prose(s)
        return s

    def _email(self, m):
        if DOC_EMAIL.search(m.group(0)) or FILE_NAME_AT.search(m.group(0)):
            return m.group(0)
        self.counts["email"] += 1
        self._keep("email", m.group(0))
        return "[email]"

    def _long(self, m):
        if high_entropy(m.group(0)):
            self.counts["high_entropy"] += 1
            self._keep("high_entropy", m.group(0))
            return "[secret]"
        return m.group(0)

    def _ip(self, m):
        if is_public_ip(m.group(1)):
            self.counts["ip"] += 1
            self._keep("ip", m.group(1))
            return "[ip]"
        return m.group(0)

    def text(self, s, prose=False):
        if not s:
            return s
        s = self._sub("url_query", URL_QUERY, r"\1?[redacted]", s, 2)
        s = self._sub("url_query", URL_FRAG, r"\1#[redacted]", s, 2)
        s = UUID.sub(self._uuid, s)
        s = TOOL_ID.sub(self._alias("tool_id"), s)  # before the long-token rule would call them secrets
        s = PHX_ID.sub(self._alias("dom_id"), s)
        s = INTERVIEW_ID.sub(self._alias("copy_id"), s)
        for kind, pat, rep in self.paths:
            s = self._sub(kind, pat, rep, s)
        s = self._sub("path", TEMP_PATH, "$TMPDIR", s)
        s = self._sub("path", HOME_PATH, "~", s)
        s = self._sub("path", VOLUME_PATH, "~", s)
        for kind, pat, rep, group, cond in SECRET_RULES:
            s = self._sub(kind, pat, rep, s, group, cond)
        s = LONG_TOK_RX.sub(self._long, s)
        s = EMAIL.sub(self._email, s)
        for kind, pat, rep in self.literals:
            s = self._sub(kind, pat, rep, s)
        s = self._sub("local_host", LOCAL_HOST, "[host]", s)
        s = IPV4.sub(self._ip, s)
        return self.personal(s, prose)

    def clip(self, s, head, tail, prose=False):
        """Redact then shorten to head + marker + tail. A long string is redacted in windows only, and
        the token cut at each window's inner edge is dropped, so no half-secret survives."""
        n = len(s)
        if n <= head + tail:
            return self.text(s, prose)
        if n > 2 * WINDOW:
            h, t = s[:WINDOW], s[-WINDOW:]
            h = re.sub(r"\S*$", "", h)
            t = re.sub(r"^\S*", "", t)
            h, t = self.text(h, prose), self.text(t, prose)
        else:
            r = self.text(s, prose)
            h, t = r, r
            if len(r) <= head + tail:
                return r
        # A token cut by the shortening is dropped whole: half of an allowed address (one on a .test domain cut to .te) reads as a real one.
        hh = re.sub(r"\S*$", "", h[:head]) if len(h) > head and not h[head].isspace() else h[:head]
        tt = (re.sub(r"^\S*", "", t[-tail:]) if len(t) > tail and not t[-tail - 1].isspace() else t[-tail:]) if tail else ""
        return hh + f"\n…[{n - head - tail:,} chars omitted]…\n" + tt

    def value(self, v, prose=False, md=False):
        """A tool input value: strings clipped to INPUT_MAX, structure kept, keys redacted too. Prose (PROSE_KEYS, and a
        markdown file's content) also goes through the name heuristics."""
        if isinstance(v, str):
            return self.clip(v, INPUT_MAX, 0, prose)
        if isinstance(v, dict):
            md = md or str(v.get("file_path") or v.get("path") or "").lower().endswith((".md", ".markdown", ".txt"))
            return {self.text(str(k)): self.value(x, prose or k in PROSE_KEYS or (md and k in MD_KEYS) or
                                                  (k == "command" and isinstance(x, str) and "git commit" in x), md)
                    for k, x in v.items()}
        if isinstance(v, list):
            return [self.value(x, prose, md) for x in v]
        if isinstance(v, (int, float, bool)) or v is None:
            return v
        return self.clip(str(v), INPUT_MAX, 0)


def ts(s):
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return None


def blocks_text(c):
    if isinstance(c, str):
        return c
    out = []
    for b in c or []:
        if isinstance(b, dict):
            if b.get("type") == "text":
                out.append(b.get("text") or "")
            elif b.get("type") == "image":
                out.append("[image]")
        elif isinstance(b, str):
            out.append(b)
    return "\n".join(out)


def read_session(path):
    """Raw records -> (first epoch, events with raw strings, cwd). Only allowlisted fields are copied."""
    events, names, inputs, first, cwds = [], {}, {}, None, collections.Counter()
    cur = None  # assistant event being assembled, keyed by message id
    for line in open(path, errors="replace"):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if not isinstance(d, dict) or d.get("type") not in ("user", "assistant"):
            continue
        t = ts(d.get("timestamp"))
        if t is None:
            continue
        if first is None:
            first = t
        if isinstance(d.get("cwd"), str):
            cwds[d["cwd"]] += 1
        m = d.get("message")
        if not isinstance(m, dict):
            continue
        rel = round(t - first, 1)
        if d["type"] == "assistant":
            if m.get("model") == "<synthetic>":
                continue
            mid = m.get("id") or d.get("requestId") or d.get("uuid")
            if cur is None or cur["_id"] != mid:
                cur = {"_id": mid, "t": rel, "role": "assistant", "model": m.get("model"), "text": [], "tool_calls": [],
                       "usage": None, "_out": -1}
                events.append(cur)
            for b in m.get("content") or []:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "text" and b.get("text"):
                    cur["text"].append(b["text"])
                elif b.get("type") == "tool_use":
                    names[b.get("id")] = b.get("name")
                    inputs[b.get("id")] = b.get("input")
                    cur["tool_calls"].append({"name": b.get("name"), "input": b.get("input")})
            u = m.get("usage")
            if isinstance(u, dict) and (u.get("output_tokens") or 0) > cur["_out"]:
                cur["_out"] = u.get("output_tokens") or 0
                cur["usage"] = {"input": u.get("input_tokens") or 0, "output": u.get("output_tokens") or 0,
                                "cache_read": u.get("cache_read_input_tokens") or 0,
                                "cache_write": u.get("cache_creation_input_tokens") or 0}
            continue
        cur = None
        if d.get("isMeta") or d.get("isCompactSummary"):
            continue
        c = m.get("content")
        if isinstance(c, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
            for b in c:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    events.append({"t": rel, "role": "tool", "name": names.get(b.get("tool_use_id")) or "unknown",
                                   "ok": not b.get("is_error"), "text": blocks_text(b.get("content")),
                                   "_input": inputs.get(b.get("tool_use_id"))})
            continue
        text = blocks_text(c)
        if text.strip():
            events.append({"t": rel, "role": "owner", "text": text})
    cwd = cwds.most_common(1)[0][0] if cwds else None
    return first, events, cwd


def result_is_prose(name, inp):
    """A tool result that is prose: a subagent's report, a markdown or text file read, git's log of commit messages."""
    name = str(name or "")
    if name in ("Task", "Agent", "SendMessage", "AskUserQuestion", "WebFetch", "WebSearch") or name.startswith("mcp__"):
        return True
    inp = inp if isinstance(inp, dict) else {}
    path = str(inp.get("file_path") or inp.get("path") or "").lower()
    if path.endswith((".md", ".markdown", ".txt")):
        return True
    cmd = str(inp.get("command") or "")
    return bool(re.search(r"\bgit\s+(?:log|show|commit)\b", cmd))


def render(ev, red):
    if ev["role"] == "owner":
        return {"t": ev["t"], "role": "owner", "text": red.clip(ev["text"], OWNER_HEAD, OWNER_TAIL, True)}
    if ev["role"] == "tool":
        prose = result_is_prose(ev["name"], ev.get("_input"))
        return {"t": ev["t"], "role": "tool", "name": red.text(str(ev["name"])), "ok": bool(ev["ok"]),
                "chars": len(ev["text"]), "text": red.clip(ev["text"], RESULT_HEAD, RESULT_TAIL, prose)}
    out = {"t": ev["t"], "role": "assistant", "model": red.text(str(ev["model"] or ""))}
    if ev["text"]:
        out["text"] = red.text("\n\n".join(ev["text"]), True)
    if ev["tool_calls"]:
        out["tool_calls"] = [{"name": red.text(str(c["name"])), "input": red.value(c["input"])} for c in ev["tool_calls"]]
    if ev["usage"]:
        out["usage"] = ev["usage"]
    return out


def label_of(path, events, cwd, root, red):
    meta = re.sub(r"\.jsonl$", ".meta.json", path)
    if os.path.exists(meta):
        try:
            m = json.load(open(meta))
            lab = "agent: " + (m.get("agentType") or "subagent")
            if m.get("description"):
                lab += " / " + str(m["description"])[:80]
            return red.text(lab, True)
        except ValueError:
            pass
    for e in events:
        if e["role"] == "owner":
            m = re.search(r"<command-name>/?([\w:.-]+)</command-name>", e["text"])
            if m:
                return red.text(m.group(1))
            if e["text"].startswith("You are acting as the model backend for Alloy"):
                break
            break
    if cwd and root and cwd != root and cwd.startswith(root):
        return red.text(cwd[len(root):].lstrip("-_/").replace("_", "-") or "main")
    return "build" if cwd == root else "main"


def app_roots(cwds):
    roots = collections.Counter()
    for c in cwds:
        if not c:
            continue
        r = min((o for o in cwds if o and c.startswith(o)), key=len)
        roots[r] += 1
    return [roots.most_common(1)[0][0]] if roots else []


def find_sessions(run):
    files, sroot = [], root_of(run)[0]
    pats = [os.path.join(sroot, "**", "*.jsonl"), os.path.join(run, "plant", "**", "*.jsonl")]
    for p in pats:
        files += glob.glob(p, recursive=True)
    return sorted({f for f in files if is_session(f)})


def utc(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def write_jsonl(path, events):
    with open(path, "w") as f:
        for e in events:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")


# Kinds whose replaced values are replaced again wherever else they appear in the run (pass 2). Context rules
# (a keyword before a value) also take along code, paths and prose: those are left alone (code_like).
AGAIN = {"token_prefix", "jwt", "payment_id", "url_userinfo", "oauth_code", "high_entropy", "private_key", "age_key",
         "assignment", "keyword_value", "env_line", "header", "bearer", "copy_id", "url_query"}
AGAIN_AS = {"copy_id": "[id]"}  # what pass 2 writes in place of a value of this kind; "[secret]" otherwise
AGAIN_CONTEXT = {"assignment", "keyword_value", "env_line", "header", "bearer"}
CODE_LIKE = re.compile(r"[a-z]+(?:[-_.:](?:[a-z]+|\d+))*|[A-Z][A-Z0-9_]*|:?[a-z_]+[!?]?"
                       r"|[A-Za-z_][A-Za-z_]*(?:\.[A-Za-z_][A-Za-z_]*)+[!?]?|(?:\.{1,2}/|/|~/)?(?:[a-z0-9_.@-]+/)+[a-z0-9_.@-]*"
                       r"|\d{4}-\d\d-\d\d(?:[T ][\d:.]+(?:Z|[+-]\d\d:?\d\d)?)?|[\d.,:]+")
INTERPOLATION = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*(?:[:?-][^}]*)?\}|\$[A-Z_][A-Z0-9_]*")
PLACEHOLDERS = re.compile(r"\[(?:secret|redacted|email|user|name|host|ip|phone|address|project|handle|fixture)\]|\[id-\d+\]|~/app")


def substitutable(kind, v):
    if kind not in AGAIN or len(v) < 8 or PLACEHOLDERS.search(v):
        return False
    if DOC_EMAIL.search(v) and "@" in v:
        return False  # a fixture address on a test or documentation domain: the eval's fiction
    if not re.search(r"[A-Za-z0-9+/=_-]{4,}", INTERPOLATION.sub("", v.split("://")[-1].rsplit("@", 1)[0])):
        return False  # interpolations only (${PGPASSWORD}): no literal value
    if kind in AGAIN_CONTEXT or kind == "high_entropy":
        if re.search(r"\s", v) or re.search(r"[(){}<>\[\]]|::|#\{", v) or CODE_LIKE.fullmatch(v):
            return False
    return True


def substitute(x, values, counts):
    """values: (raw value, replacement) pairs, longest first. A working-copy id is replaced in any letter case too,
    since the tools camelize it into module names (interview-ceae... becomes InterviewCeae...)."""
    if isinstance(x, str):
        for v, rep in values:
            if rep == AGAIN_AS["copy_id"]:
                x, n = re.subn(re.escape(v), rep, x, flags=re.I)
                counts["known_value"] += n
            elif v in x:
                counts["known_value"] += x.count(v)
                x = x.replace(v, rep)
        return x
    if isinstance(x, dict):
        return {k: substitute(v, values, counts) for k, v in x.items()}
    if isinstance(x, list):
        return [substitute(v, values, counts) for v in x]
    return x


def other_known(site, run_id):
    """(kind, value) pairs from the other runs' private side files under site/known/ (names.txt is not one)."""
    out = set()
    d = os.path.join(site, "known")
    for f in sorted(glob.glob(os.path.join(d, "*.txt"))):
        if os.path.basename(f) in ("names.txt", run_id + ".txt"):
            continue
        with open(f, encoding="utf-8", errors="surrogateescape") as fh:
            for line in fh:
                kind, tab, v = line.rstrip("\n").partition("\t")
                if tab and v:
                    out.add((kind, json.loads(v) if v.startswith('"') else v))
    return out


def write_known(path, known):
    """The raw values this rendering replaced, one `kind<TAB>"json value"` per line, for the publish gate
    (scripts/publish_scan.py --known). Private: mode 600 in a 700 folder under rendered/, which git ignores."""
    d = os.path.dirname(path)
    os.makedirs(d, mode=0o700, exist_ok=True)
    os.chmod(d, 0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        for kind, v in sorted(known):
            fh.write(kind + "\t" + json.dumps(v, ensure_ascii=False) + "\n")


def substitute_names(x, rx, counts):
    """Names found in prose anywhere in the run, replaced again wherever else they appear (code and tool output too)."""
    if isinstance(x, str):
        def one(m):
            counts["name_again"] += 1
            return "[name]"
        return rx.sub(one, x)
    if isinstance(x, dict):
        return {k: substitute_names(v, rx, counts) for k, v in x.items()}
    if isinstance(x, list):
        return [substitute_names(v, rx, counts) for v in x]
    return x


def write_private(path, data):
    d = os.path.dirname(path)
    os.makedirs(d, mode=0o700, exist_ok=True)
    os.chmod(d, 0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, sort_keys=True)


def render_run(run, out, people):
    run = os.path.abspath(run.rstrip("/"))
    run_id = os.path.basename(run)
    site = os.path.dirname(out)
    files = find_sessions(run)
    if not files:
        sys.exit(f"no Claude Code sessions under {run_id}")
    ident = Identity(files)
    counts = collections.Counter()
    review = collections.Counter()

    raw = []
    for f in files:
        first, events, cwd = read_session(f)
        if first is not None and events:
            raw.append((first, f, events, cwd))
    raw.sort(key=lambda x: (x[0], x[1]))
    roots = app_roots([x[3] for x in raw])
    root = roots[0] if roots else None

    dest = os.path.join(out, run_id)
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    os.makedirs(dest)
    slugs = {}
    for i, (_, f, _, _) in enumerate(raw, 1):
        slugs[f] = f"s{i:02d}" if len(raw) < 100 else f"s{i:03d}"
    sessions = []
    known = set()
    found = set()
    # pass 1: render every session, collecting every raw value replaced
    done = []
    for first, f, events, cwd in raw:
        mine = collections.Counter()
        red = Redactor(ident, roots, mine, known, people, review)
        rendered = [render(e, red) for e in events]
        done.append((first, f, events, cwd, mine, rendered, label_of(f, events, cwd, root, red)))
        found |= red.found
    # pass 2: a secret value replaced in one place is replaced wherever else it appears in the run's rendering, and so
    # is a name found in prose
    # and so is a value another run's rendering replaced (its side file), wherever it turns up in this one
    again = {v: AGAIN_AS.get(k, "[secret]") for k, v in other_known(site, run_id) | known if substitutable(k, v)}
    again = sorted(again.items(), key=lambda x: (-len(x[0]), x[0]))
    names_rx = word_alternation({v for v in found if len(v) >= 3 and "[" not in v}, case=True)
    for first, f, events, cwd, mine, rendered, label in done:
        if again:
            rendered[:] = [substitute(e, again, mine) for e in rendered]
            label = substitute(label, again, mine)
        if names_rx is not None:
            rendered[:] = [substitute_names(e, names_rx, mine) for e in rendered]
            label = substitute_names(label, names_rx, mine)
        slug = slugs[f]
        whole = os.path.join(dest, slug + ".jsonl")
        write_jsonl(whole, rendered)
        os.makedirs(os.path.join(dest, slug))
        chunks, buf, size = [], [], 0
        for e in rendered:
            line = (json.dumps(e, ensure_ascii=False) + "\n").encode()
            if buf and size + len(line) > CHUNK:
                chunks.append(buf)
                buf, size = [], 0
            buf.append(line)
            size += len(line)
        if buf:
            chunks.append(buf)
        paths = []
        for n, c in enumerate(chunks, 1):
            p = os.path.join(dest, slug, f"{n:04d}.jsonl")
            with open(p, "wb") as fh:
                fh.writelines(c)
            paths.append(os.path.relpath(p, site))
        entry = {"session": slug, "label": label,
                 "date": dt.datetime.fromtimestamp(first, dt.timezone.utc).strftime("%Y-%m-%d"),
                 "turns": sum(1 for e in rendered if e["role"] == "owner"), "events": len(rendered),
                 "bytes": os.path.getsize(whole), "chunks": paths, "whole": os.path.relpath(whole, site)}
        counts.update(mine)
        entry["redactions"] = dict(sorted(mine.items()))
        entry["start"] = utc(first)
        entry["end"] = utc(first + max(e["t"] for e in rendered))
        if "/subagents/" in f:
            parent = os.path.dirname(os.path.dirname(f)) + ".jsonl"
            if parent in slugs:
                entry["parent"] = slugs[parent]
        sessions.append(entry)
    raw_bytes = sum(os.path.getsize(f) for f in files)
    index = {"run": run_id, "sessions": sessions,
             "stats": {"raw_bytes": raw_bytes, "rendered_bytes": sum(s["bytes"] for s in sessions),
                       "sessions": len(sessions), "chunks": sum(len(s["chunks"]) for s in sessions),
                       "redactions": dict(sorted(counts.items()))}}
    with open(os.path.join(dest, "index.json"), "w") as fh:
        json.dump(index, fh, indent=1)
    write_known(os.path.join(site, "known", run_id + ".txt"), known)
    # names and projects replaced, for the reviewer's summary only (first letter and length): never under site/
    write_private(os.path.join(site, "known", run_id + ".review.json"),
                  [[k, v, n] for (k, v), n in sorted(review.items())])
    st = index["stats"]
    print(f"{run_id}: {st['sessions']} sessions, {st['chunks']} chunks, raw {raw_bytes:,} B -> rendered "
          f"{st['rendered_bytes']:,} B; redactions {sum(counts.values()):,}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", metavar="run")
    ap.add_argument("--out", default=None)
    ap.add_argument("--spec", action="append", default=None, metavar="DIR",
                    help="a judge suite whose fixtures and journeys are the eval's fiction (default: both spec repos)")
    a = ap.parse_args()
    out = os.path.abspath(a.out or os.path.join(REPO, "rendered", "transcripts"))
    people = People(REPO, a.spec)
    print(f"name layer: {len(people.known)} known names and parts, {len(people.projects)} other projects, "
          f"{len(people.fiction)} fiction names, {len(people.allow)} allowlist entries, {len(people.fixtures)} spec fixtures")
    for run in a.runs:
        render_run(run, out, people)
    write_names(os.path.join(os.path.dirname(out), "known", "names.txt"), people)


def allowed_words():
    """Lower-cased names on the tracked allowlist (products, personas), for telling a project from a person."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "name-allowlist.json"), encoding="utf-8") as fh:
        return {e["name"].lower() for e in json.load(fh)}


def write_names(path, people):
    """The real-names list, one per line (private, mode 600), for an independent name scanner: known real names and
    their parts, and the people credited in dependency text the runs read (copyright holders, authors)."""
    names = set(people.known)
    for v in people.credited:
        for q in re.findall(r"[\"']([^\"']+)[\"']", v) or [v]:
            q = re.sub(r"<[^>]*>|\([^)]*\)|\S+@\S+", " ", q)
            q = re.sub(r"(?i)\b(?:and|contributors?|authors?|inc|llc|ltd|et al|all rights reserved)\b\.?", " ", q)
            for part in re.split(r"[,;&/]+", q):
                part = " ".join(part.split()).strip(" .-")
                # A credit can name a project, not a person ("ash contributors"): a single word must be 4+
                # characters and not a product on the allowlist to count as a name.
                if not re.search(r"[A-Za-z]", part):
                    continue
                if " " not in part and (len(part) < 4 or part.lower() in allowed_words()):
                    continue
                names.add(part)
    d = os.path.dirname(path)
    os.makedirs(d, mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("".join(n + "\n" for n in sorted(names, key=str.lower)))
    print(f"real-names list: {len(names)} entries in {os.path.relpath(path, REPO)}")


if __name__ == "__main__":
    main()
