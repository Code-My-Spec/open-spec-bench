#!/usr/bin/env python3
"""Independent leak check of rendered transcripts. Standard library only; shares no code with redact.py.

    python3 scripts/redact_check.py rendered/transcripts/<run_id> [--raw evals/runs/<run_id>] [--quiet]

scripts/export_site.py runs it on its copy of each run before the copy goes under site/transcripts/.

Scans every .jsonl/.json file under the folder line by line. Hard categories
(exit 1 when any is found): email, home or volume path, the operator's identity
(user name, full name, email local part, host name; derived at runtime from the
environment, git config and the raw run's own metadata), UUID, secret shapes,
private key block, query string. Review only (listed, exit unaffected):
high-entropy tokens of 24+ characters, public IPv4 addresses.

A finding is printed as file:line category and the first 4 characters and the
length of the match: never the match itself.
"""
import argparse
import collections
import glob
import json
import math
import os
import re
import socket
import subprocess
import sys

DOC_DOMAINS = re.compile(r"(?i)(\.test|\.example|\.invalid|\.localhost|^example\.(com|org|net)|^anthropic\.com|^github\.com)$")
# a file name, not a domain: one label and a file extension (an at sign before AGENTS.md read across an escaped newline, or before a name like b.ts)
FILE_DOMAIN = re.compile(r"(?i)^[\w-]+\.(?:md|ts|tsx|js|jsx|mjs|ex|exs|eex|heex|py|rs|json|jsonl|ya?ml|txt|html?|css|toml|lock|sh|"
                         r"rb|go|sql|svg|png)$")
HARD = [
    ("email", re.compile(r"[\w.%+-]+@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})")),
    ("path", re.compile(r"/(?:Users|Volumes|home)/[^\s\"'\\]")),
    ("uuid", re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")),
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*(PRIVATE KEY|KEY)-----")),
    ("age_key", re.compile(r"AGE-SECRET-KEY-|age1[0-9a-z]{50}")),
    # provider prefixes: a tail of 4 characters is enough (a short value leaks as surely as a long one)
    ("api_key", re.compile(r"(?<![A-Za-z0-9])(sk-[\w-]{4}|(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{4}|whsec_\w{4}"
                           r"|(?:sandbox-)?sq0[a-z]{3}-[\w-]{4}|EAAA[\w-]{4}|gh[pousr]_[A-Za-z0-9]{4}|github_pat_\w{4}"
                           r"|(?:AKIA|ASIA)[0-9A-Z]{4}|xox[abposr]-[\w-]{4}|xapp-[\w-]{4}|AIza[\w-]{4}|ya29\.[\w-]{4}"
                           r"|GOCSPX-[\w-]{4}|gl(?:pat|dt|ptt|rt)-[\w-]{4}|hv[sb]\.[\w-]{4}|npm_[A-Za-z0-9]{4}|pypi-AgE[\w-]{4}"
                           r"|do[opr]_v1_[a-f0-9]{4}|fo1_[\w-]{4}|fm[12][a-z]?_[\w+/=-]{4}|shp(?:at|ss|ca|pa)_\w{4}"
                           r"|SFMyNTY\.\w)")),
    ("jwt", re.compile(r"eyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{2,}")),
    ("secret_near_keyword", re.compile(r"(?i)(?:key|token|secret|password|passwd|authorization|bearer|cookie|session)"
                                       r"[\"'\s:=,]{1,6}([A-Za-z0-9+/=_-]{32,}|[0-9a-f]{32,})")),
    ("env_secret", re.compile(r"(?<![\w$])[A-Z][A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|DSN|DATABASE_URL|COOKIE|SALT|SIGNING)"
                              r"[A-Z0-9_]*=(?!\[secret\]|\$|\{|\")[^\s\"'`]{6,}")),
    ("query_string", re.compile(r"(?i)\b(?:https?|wss?)://[^\s?\"'<>]*\?(?!\[redacted\])[^\s\"'<>]+")),
    # credits read in dependencies: a copyright holder or a personal site left in
    ("credit", re.compile(r"(?i)(?:\bcopyright\b\s*(?:\(c\)|©)?|©|SPDX-FileCopyrightText:)\s*(?:\(c\)|©)?\s*"
                          r"\d{4}(?:\s*[-–,]\s*\d{2,4})*,?\s+(?:\(c\)\s*|©\s*)?(?!\[name\])(?!claude)([A-Z][a-z]+)")),
    ("personal_site", re.compile(r"(?i)(?<![\w.-])(?!\[handle\])([a-z0-9][a-z0-9-]{0,38})\.github\.io\b")),
    ("url_credentials", re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^\s/@:\"'\[]+:[^\s/@\"'\[]+@")),
]
try:  # organisations the allowlist keeps (rust-lang.github.io), read as data
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "name-allowlist.json")) as _fh:
        ORGS = {e["name"].lower() for e in json.load(_fh)}
except (OSError, ValueError):
    ORGS = set()
TOKEN = re.compile(r"(?<![A-Za-z0-9+/_-])[A-Za-z0-9+/_-]{24,}(?![A-Za-z0-9+/_-])")
IP = re.compile(r"(?<![\d.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?![\d.])")


def run(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def identity(raw):
    """Words that must never appear: derived here, independently of redact.py."""
    words = set()
    for v in (os.environ.get("USER"), os.environ.get("LOGNAME"), os.path.basename(os.path.expanduser("~")),
              run("git", "config", "user.name")):
        if v:
            words.add(v)
    e = run("git", "config", "user.email")
    own = e.split("@")[1].lower() if "@" in e else None
    if "@" in e:
        words.update({e, e.split("@")[0]})
    for h in (socket.gethostname(), run("scutil", "--get", "ComputerName"), run("scutil", "--get", "LocalHostName")):
        if h:
            h = re.sub(r"(?i)\.local$", "", h)
            words.update({h, h.replace(" ", "-")})
    if raw and os.path.isdir(raw):
        for f in glob.glob(os.path.join(raw, "**", "*.jsonl"), recursive=True):
            if "/app/" in f or "/source/" in f:
                continue
            with open(f, errors="replace") as fh:
                for i, line in enumerate(fh):
                    if '"cwd"' in line:
                        m = re.search(r'"cwd":\s*"/(?:Users|home)/([^/"]+)', line)
                        if m:
                            words.add(m.group(1))
                    if "@" not in line:
                        continue
                    # the signed-in account (Claude Code session context) and any address at the operator's own domain
                    for m in re.finditer(r"([\w.%+-]+)@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})", line):
                        before = line[max(0, m.start() - 40):m.start()].lower()
                        if (own and m.group(2).lower() == own) or "email address is" in before or "useremail" in before:
                            if not DOC_DOMAINS.search(m.group(2)):
                                words.update({m.group(0), m.group(1)})
    return [re.compile(re.escape(w), re.I) for w in sorted(words, key=len, reverse=True) if len(w) >= 3]


def strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for k, v in x.items():
            yield str(k)
            yield from strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from strings(v)


def path_like(tok):
    parts = tok.split("/")
    return len(parts) >= 3 and all(re.fullmatch(r"[A-Z]?[a-z0-9_.-]{0,100}", p) for p in parts)


def shannon(s):
    c = collections.Counter(s)
    return -sum(n / len(s) * math.log2(n / len(s)) for n in c.values())


def reviewable(tok):
    if re.fullmatch(r"[0-9a-f]{7,64}|[0-9A-F]{7,64}", tok):
        return False  # git commit hashes and sha digests
    if not (re.search(r"[A-Z]", tok) and re.search(r"[a-z]", tok) and re.search(r"\d", tok)):
        return False
    parts = tok.split("/")
    mixed = [p for p in parts if re.search(r"[A-Z]", p) and re.search(r"[a-z]", p) and re.search(r"\d", p)]
    if len(parts) >= 3 and not mixed:
        return False  # a file path or URL path
    return shannon(tok) > 3.8


def unescaped(s):
    """One level of backslash escaping removed (\\n a newline, \\" a quote, \\\\ one backslash, \\u00a0 its character)."""
    def one(m):
        e = m.group(1)
        return chr(int(e[1:], 16)) if len(e) == 5 else {"n": "\n", "t": "\t", "r": "\r"}.get(e, e)
    return re.sub(r"\\(u[0-9a-fA-F]{4}|.)", one, s, flags=re.S)


def show(s):
    return f"{s[:4]!r}…(len {len(s)})"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--raw", help="raw run folder to derive identity from (default: evals/runs/<run_id> in this repo)")
    ap.add_argument("--quiet", action="store_true", help="summarise the review category instead of listing it")
    a = ap.parse_args()
    folder = a.folder.rstrip("/")
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    raw = a.raw or os.path.join(repo, "evals", "runs", os.path.basename(folder))
    ident = identity(raw)
    hard, review = collections.Counter(), collections.Counter()
    hard_lines, review_lines = [], []
    files = sorted(glob.glob(os.path.join(folder, "**", "*.json*"), recursive=True))
    if not files:
        sys.exit(f"nothing rendered under {folder}")
    for f in files:
        rel = os.path.relpath(f, folder)
        with open(f, errors="replace") as fh:
            for n, line in enumerate(fh, 1):
                try:  # check the decoded strings (keys and values), so JSON escaping can neither hide nor fake a match
                    text = "\n".join(strings(json.loads(line))) if line.strip() else ""
                except ValueError:
                    text = line
                # JSON printed inside a string keeps its escapes: scan copies with one and two levels removed too
                forms, cur = [text], text
                for _ in range(2):
                    if "\\" not in cur:
                        break
                    cur = unescaped(cur)
                    forms.append(cur)
                text = "\n".join(forms)
                for cat, pat in HARD:
                    for m in pat.finditer(text):
                        if cat == "email" and (DOC_DOMAINS.search(m.group(1)) or FILE_DOMAIN.match(m.group(1))):
                            continue
                        if cat == "personal_site" and m.group(1).lower() in ORGS:
                            continue
                        if cat == "secret_near_keyword" and (not re.search(r"\d", m.group(1)) or path_like(m.group(1))):
                            continue
                        hard[cat] += 1
                        hard_lines.append(f"{rel}:{n} {cat} {show(m.group(0))}")
                for pat in ident:
                    for m in pat.finditer(text):
                        hard["identity"] += 1
                        hard_lines.append(f"{rel}:{n} identity (len {len(m.group(0))})")  # not even a prefix
                for m in TOKEN.finditer(text):
                    if reviewable(m.group(0)):
                        review_lines.append(f"{rel}:{n} high_entropy {show(m.group(0))}")
                for m in IP.finditer(text):
                    a4 = [int(x) for x in m.groups()]
                    if max(a4) > 255 or a4[0] in (0, 10, 127) or a4[0] >= 224 or (a4[0] == 172 and 16 <= a4[1] <= 31) \
                            or (a4[0] == 192 and a4[1] == 168):
                        continue
                    review_lines.append(f"{rel}:{n} public_ip {show(m.group(0))}")
    for l in set(review_lines):
        review[l.split()[1]] += 1
    name = os.path.basename(folder)
    for l in sorted(set(hard_lines)):
        print("HARD", l)
    if a.quiet:
        for l in sorted(set(review_lines))[:20]:
            print("REVIEW", l)
        if len(set(review_lines)) > 20:
            print(f"REVIEW … {len(set(review_lines)) - 20} more")
    else:
        for l in sorted(set(review_lines)):
            print("REVIEW", l)
    print(f"{name}: {len(files)} files; hard {dict(hard) or 0}; review {dict(review) or 0}")
    sys.exit(1 if hard else 0)


if __name__ == "__main__":
    main()
