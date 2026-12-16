#!/usr/bin/env python3
"""The publish gate: secrets and personal data in a bundle, before anything is published. Standard library only,
plus the gitleaks binary (required: without it the gate fails, it never skips).

    python3 scripts/publish_scan.py PATH [PATH ...] [--env-from DIR ...] [--known FILE_OR_DIR ...]
                                    [--people-from RUN_DIR ...] [--fixtures-from SPEC_DIR ...] [--fiction-from FILE ...]
                                    [--waivers FILE] [--json OUT]

PATH is a file or a folder; every file under a folder is scanned, whatever its extension (a binary file is
itself a finding: it cannot be read). Five layers:

  1. gitleaks (`gitleaks dir`, its own rule pack, no ignore file, no allow comments, no config from the
     scanned tree), over the files as they are and over a private mirror of their decoded strings.
  2. Built-in rules (RULES). Every provider-prefix rule matches on the prefix with a tail of 4 characters or
     more and nothing longer required: a short value is as much a leak as a long one. Secret kinds are hard;
     id kinds (application ids, publishable keys, card nonces, UUIDs, high-entropy tokens, public IPs) are
     review. Each line is scanned as it is, and for .json/.jsonl files as its decoded strings, and each of those
     with one and with two levels of backslash escaping removed, so `\\\\\\"KEY\\\\\\" => \\\\\\"value` is
     read as `"KEY" => "value"`.
  3. The operator's identity, derived at runtime (environment, git config, host names): never written out.
  4. Known values: literal values harvested from the runs' env and config files (--env-from; encrypted files
     are skipped, nothing is decrypted) and the raw values redact.py replaced (--known: rendered/known/).
     Each is matched raw, JSON-escaped and URL-encoded, and for a value of 16+ characters any 12-character
     piece of it, so a value is caught whatever its shape (known_class says how each kind is matched). Not
     matched, and counted: values under 8 characters, the words in KNOWN_EXCLUDED, values already holding a
     redaction, and what redact.py's context rules (a keyword before a value) took along that is a code
     identifier, a path, an interpolation or prose rather than a credential.
  5. Names (NameLayer): known real names (the operator's, every run's git authors and committers, raw transcripts'
     trailers and account metadata; --people-from) and the operator's other projects, anywhere; in prose, names a
     heuristic finds that are neither the eval's fiction (the bundle's briefs, journeys and suite files, and
     --fiction-from) nor on scripts/name-allowlist.json, and @handles of people.

Published test fixtures: a finding inside a shipped judge suite (evals/*/spec/) whose value is on that suite's own
fixtures list (--fixtures-from: its steps/, fixtures/ and world.ts) is exempt and listed in the notes.

Every unwaived finding fails the gate: hard and review alike. A finding is waived only by an entry of the
waivers file (default scripts/gate-waivers.json): {"rule", "sha256" of the exact match, "reason", "added"}.
There is no waiver by pattern or by file.

Findings print as file:line rule, the first 4 characters of the match and its length; identity, email and
home-path findings print the length only. Exit 0: clean. 1: open findings. 2: the scan could not run
(gitleaks missing or failing, a bad waivers file): the gate fails.
"""
import argparse
import collections
import hashlib
import ipaddress
import json
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_WAIVERS = os.path.join(HERE, "gate-waivers.json")
PRUNE = {".git", "node_modules", "_build", "deps", "target", ".venv", "venv", "__pycache__", ".elixir_ls"}

P = r"(?<![A-Za-z0-9])"  # a provider prefix starts a token: not inside a longer word
T = r"[A-Za-z0-9_-]{4,}"  # the tail: 4 characters or more, never a longer minimum

# (rule, class, pattern, value group). class "hard" for secret kinds, "review" for id kinds.
RULES = [
    # provider prefixes: secrets
    ("anthropic-key", "hard", P + r"sk-ant-" + T, 0),
    ("openai-key", "hard", P + r"sk-(?!ant-)(?:proj-|svcacct-|admin-)?" + T, 0),
    ("stripe-secret-key", "hard", P + r"(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{4,}", 0),
    ("stripe-webhook-secret", "hard", P + r"whsec_[A-Za-z0-9]{4,}", 0),
    ("square-access-token", "hard", P + r"(?:EAAA" + T + r"|(?:sandbox-)?sq0at[pb]-" + T + r")", 0),
    ("square-oauth-secret", "hard", P + r"(?:sandbox-)?sq0csp-" + T, 0),
    ("github-token", "hard", P + r"(?:gh[pousr]_[A-Za-z0-9]{4,}|github_pat_[A-Za-z0-9_]{4,})", 0),
    ("gitlab-token", "hard", P + r"gl(?:pat|dt|ptt|rt|cbt|soat)-" + T, 0),
    ("aws-access-key", "hard", P + r"(?:AKIA|ASIA)[0-9A-Z]{4,}", 0),
    ("slack-token", "hard", P + r"(?:xox[abposr]-|xapp-)" + T, 0),
    ("slack-webhook", "hard", r"hooks\.slack\.com/services/[A-Za-z0-9_/-]{4,}", 0),
    ("google-api-key", "hard", P + r"AIza" + T, 0),
    ("google-oauth-token", "hard", P + r"ya29\." + T, 0),
    ("google-oauth-secret", "hard", P + r"GOCSPX-" + T, 0),
    ("npm-token", "hard", P + r"npm_[A-Za-z0-9]{4,}", 0),
    ("pypi-token", "hard", P + r"pypi-AgE" + T, 0),
    ("huggingface-token", "hard", P + r"hf_[A-Za-z0-9]{4,}", 0),
    ("vault-token", "hard", P + r"hv[sb]\." + T, 0),
    ("sendgrid-key", "hard", P + r"SG\." + T, 0),
    ("digitalocean-token", "hard", P + r"do[opr]_v1_[A-Za-z0-9]{4,}", 0),
    ("fly-token", "hard", P + r"(?:fo1_|fm[12][a-z]?_)[A-Za-z0-9_+/=-]{4,}|FlyV1 [A-Za-z0-9_+/=,-]{4,}", 0),
    ("shopify-token", "hard", P + r"shp(?:at|ss|ca|pa)_[A-Za-z0-9]{4,}", 0),
    ("linear-key", "hard", P + r"lin_api_[A-Za-z0-9]{4,}", 0),
    ("postman-key", "hard", P + r"PMAK-" + T, 0),
    ("sentry-token", "hard", P + r"sntry[su]_[A-Za-z0-9=_-]{4,}", 0),
    ("grafana-token", "hard", P + r"(?:glc|glsa)_[A-Za-z0-9_]{4,}", 0),
    ("supabase-token", "hard", P + r"sbp_[A-Za-z0-9]{4,}", 0),
    ("doppler-token", "hard", P + r"dp\.(?:st|ct|sa|scim|audit)\." + T, 0),
    ("age-secret-key", "hard", r"AGE-SECRET-KEY-1[0-9A-Z]{4,}", 0),
    ("phoenix-signed-token", "hard", P + r"SFMyNTY\.[A-Za-z0-9_.=-]{4,}", 0),
    ("jwt", "hard", P + r"eyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{2,}", 0),
    ("private-key", "hard", r"-----BEGIN[A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----", 0),
    ("sops-data", "hard", r"ENC\[AES256_GCM,dat[a]:", 0),
    # provider prefixes: ids
    ("square-application-id", "review", P + r"(?:sandbox-)?sq0id[pb]-" + T, 0),
    ("square-card-nonce", "review", P + r"(?:cnon|ccof):" + T, 0),
    ("square-card-fingerprint", "review", P + r"sq-1-" + T, 0),
    ("stripe-publishable-key", "review", P + r"pk_(?:live|test)_[A-Za-z0-9]{4,}", 0),
    # a Stripe id's random tail always holds a digit (am_pm_names is a date format, not a payment method)
    ("stripe-object-id", "review", P + r"(?:acct|cus|pi|pm|seti|evt|cs_live|cs_test)_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{4,}", 0),
    # identifiers: never published raw (the renderer and export alias them)
    ("claude-tool-id", "review", r"(?<![A-Za-z0-9])(?:srv)?toolu_[A-Za-z0-9]{6,}", 0),
    ("liveview-dom-id", "review", r"(?<![A-Za-z0-9-])(?:m\d+-)?phx-(?=[\w-]*[A-Z])(?=[\w-]*\d)[A-Za-z0-9_-]{8,}", 0),
    ("working-copy-id", "review", r"interview-((?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{6,})(?![0-9A-Za-z])", 1),
    ("google-client-id", "review", r"\d{4,}-[a-z0-9]{4,}\.apps\.googleusercontent\.com", 0),
    # secrets without a prefix
    ("url-with-password", "hard", r"(?i)\b[a-z][a-z0-9+.-]*://([^\s:/@'\"`\\\[\]]+):([^\s@/'\"`\\]+)@([^\s/:'\"`\\?#]+)", 2),
    ("secret-keybase", "hard", r"(?i)secret_key_base\b\\*[\"']?\s*(?:=>|[:=,])\s*\\*[\"']?([A-Za-z0-9+/=_-]{8,})", 1),
    ("django-secret-key", "hard", r"\bSECRET_KEY\s*=\s*\\*[\"']((?!django-insecure-)[^\"'\s\\]{4,})", 1),
    ("authorization-header", "hard", r"(?i)\b(?:proxy-)?authorization\b[\\\"':\s]{1,8}(?:bearer|basic|token)\s+([A-Za-z0-9._~+/-]{4,}=*)", 1),
    ("env-secret", "hard", r"(?<![\w$])[A-Z][A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|DSN|SALT|CREDENTIALS?)[A-Z0-9_]*"
                           r"\s*=\s*\\*[\"']?([^\s\"'`\\;&|)]{4,})", 1),
    ("session-cookie", "hard", r"(?i)\b_[a-z0-9_]+_key=([A-Za-z0-9%/+=_.-]{20,})", 1),
    ("django-insecure-key", "review", r"\bSECRET_KEY\s*=\s*\\*[\"'](django-insecure-[^\"'\s\\]{4,})", 1),
    ("phoenix-salt", "review", r"(?i)\b(?:signing|encryption)_salt\b\\*[\"']?\s*(?:=>|[:=,])\s*\\*[\"']?([A-Za-z0-9+/=_-]{4,})", 1),
    ("bearer-token", "review", r"(?i)\bbearer\s+([A-Za-z0-9._~+/=-]{8,})", 1),
    ("generic-secret-assignment", "review",
     r"(?i)\b(?:api[_-]?key|client[_-]?secret|secret|token|password|passwd|pwd|access[_-]?key)\b\\*[\"']?\s*(?:=>|[:=])\s*"
     r"\\*[\"']([^\"'\s\\]{8,})\\*[\"']", 1),
    # personal data
    ("email", "hard", r"(?<![\\A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})\b", 0),
    ("home-path", "hard", r"/(?:Users|home)/([A-Za-z0-9._-]+)", 0),
    ("volume-path", "hard", r"/Volume[s]/[^/\s\"'`\\]", 0),
    ("phone", "hard", r"(?<![\w+.:/=#-])(?:(?:\+?1[ .-]?)?(?:\(\d{3}\)[ .-]?|[2-9]\d{2}[ .-])\d{3}[ .-]\d{4}"
                      r"|\+\d{1,3}(?:[ .-]?\(?\d{1,4}\)?){2,5})(?![\w.-]*\d)(?!\w)", 0),
    ("phone", "hard", r"(?i)\b(?:phone|tel|mobile|cell|fax|sms|whatsapp)\w*\\*[\"']?\s*(?:=>|[:=])?\s*\\*[\"']?(\+?\d{10,15})\b", 1),
    # credits read in dependencies: the holder, author or handle is the value
    ("copyright-holder", "hard", r"(?i)(?:(?:\b|(?<=\\[nrt]))copyright\b[ \t]*(?:\(c\)|©)?|©|(?:\b|(?<=\\[nrt]))SPDX-FileCopyrightText:)[ \t]*(?:\(c\)|©)?[ \t]*"
                                 r"(?:\d{4}(?:[ \t]*[-–,][ \t]*\d{2,4})*,?[ \t]+)(?:\(c\)[ \t]*|©[ \t]*)?"
                                 r"([A-Z][A-Za-z'’.-]+(?:[ \t]+[A-Z&][A-Za-z'’.,-]*){0,5})", 1),
    ("author-credit", "hard", r"(?:\b|(?<=\\[nrt]))(?i:signed-off-by|co-authored-by|reviewed-by|reported-by|acked-by|tested-by):[ \t]*"
                              r"([A-Z][A-Za-z'’.-]+(?:[ \t]+[A-Z][A-Za-z'’.-]+)*)[ \t]*<", 1),
    ("author-credit", "hard", r"(?:^|\n|(?<=\\n))(?:Author|Commit):[ \t]+([A-Za-z][A-Za-z'’.-]+(?:[ \t]+[A-Za-z][A-Za-z'’.-]+)*)[ \t]*<", 1),
    ("author-credit", "hard", r"@author[ \t]+([A-Z][A-Za-z'’.-]+(?:[ \t]+[A-Z][A-Za-z'’.-]+)*)", 1),
    ("author-credit", "hard", r"(?i:\b(?:authors?|maintainers?|contributors?))\\*[\"']?[ \t]*(?:=>|[:=])[ \t]*\[?[ \t]*\{?[ \t]*"
                              r"(?:name[ \t]*[:=][ \t]*)?\\*[\"']([A-Z][A-Za-z'’.-]+(?:[ \t]+[A-Z][A-Za-z'’.-]+)+)", 1),
    ("personal-url", "hard", r"(?i)(?<![\w.-])([a-z0-9][a-z0-9-]{0,38})\.github\.io\b", 1),
    ("personal-url", "hard", r"(?i)(?<![\w.-])(?:www\.)?(?:github\.com|gitlab\.com|twitter\.com|x\.com|hex\.pm/users|npmjs\.com/~)"
                             r"/?(?<=[/~])([A-Za-z0-9][A-Za-z0-9_.-]{0,38})(?![A-Za-z0-9_-])", 1),
    ("street-address", "hard", r"(?<![\w-])\d{1,5}[ \t]+(?:[NSEW]\.?[ \t]+)?(?:[A-Z][a-z]+[ \t]+){1,3}(?:Street|St|Avenue|Ave|"
                               r"Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|Way|Place|Pl|Terrace|Parkway|Pkwy|Highway|"
                               r"Hwy|Square|Sq|Circle|Cir|Crescent|Close|Row|Mews|Gardens)\b", 0),
    ("ipv4", "review", r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])", 0),
    ("uuid", "review", r"(?i)(?<![0-9a-f])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(?![0-9a-f])", 0),
    ("high-entropy", "review", r"(?<![A-Za-z0-9+/_-])[A-Za-z0-9+/_-]{24,}(?![A-Za-z0-9+/_-])", 0),
]
COMPILED = [(r, c, re.compile(p), g) for r, c, p, g in RULES]
QUIET = {"identity", "email", "home-path", "known-value:identity", "known-value:email", "name-known", "name-heuristic",
         "handle", "project-name", "street-address", "copyright-holder", "author-credit", "personal-url"}  # length only
# Names the allowlist keeps (products, organisations, personas); and URL path words that are not accounts.
try:
    with open(os.path.join(HERE, "name-allowlist.json")) as _fh:
        ALLOWED_NAMES = {e["name"].lower() for e in json.load(_fh)}
except (OSError, ValueError):
    ALLOWED_NAMES = set()
NOT_ACCOUNTS = {"orgs", "settings", "login", "features", "marketplace", "apps", "sponsors", "topics", "search", "about",
                "pricing", "enterprise", "security", "notifications", "explore", "new", "issues", "pulls", "site", "contact",
                "customer-stories", "readme", "collections", "trending", "events", "codespaces", "copilot", "home", "i",
                "intent", "share", "hashtag", "users", "packages", "package", "advisories", "user-attachments", "assets",
                "raw", "blob", "tree"}

SAFE_EMAIL_DOMAINS = re.compile(r"(?i)(?:\.test|\.example|\.invalid|\.localhost|\.local|^example\.(?:com|org|net)|"
                                r"^localhost)$")
SAFE_EMAILS = {"noreply@anthropic.com", "git@github.com"}
SAFE_HOME_USERS = {"runner", "user", "you", "me", "name", "username", "<user>", "~", "me", "your-name", "yourname",
                   "example", "someone", "foo", "app", "admin", "ubuntu", "root"}
STOCK_PASSWORDS = {"postgres", "password", "pass", "secret", "postgres_password", "root", "guest", "test", "dev"}
LOCAL_HOSTS = {"localhost", "127.0.0.1", "db", "postgres", "0.0.0.0", "host.docker.internal", "[::1]"}
PLACEHOLDER = re.compile(r"(?i)^(?:\[|\$|%|<|\{|\(|\*|\.\.\.|…|x{3,}|changeme|change_me|example|placeholder|your[_-]|"
                         r"redacted|dummy|fake|sample|none$|null$|nil$|false$|true$|todo|tbd|replace|env\b|system\.|"
                         r"os\.|process\.)")

INTERPOLATION = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*(?:[:?-][^}]*)?\}|\$[A-Z_][A-Z0-9_]*")
KNOWN_EXCLUDED = {"postgres", "password", "secret", "changeme", "test", "localhost", "dev"}
KNOWN_MIN, KNOWN_PIECE, KNOWN_PIECE_FROM = 8, 12, 16
# Kinds whose value is a secret by its own shape or by where it was harvested: matched whole and by 12-character
# pieces (of a prefixed token, pieces of its tail only: the provider's prefix is public).
KNOWN_SHAPED = {"token_prefix", "jwt", "private_key", "age_key", "sops", "url_userinfo", "oauth_code", "env-file",
                "settings-secret-key", "config-secret", "listed"}
# Kinds redact.py replaces by context (a keyword before a value), and harvested config values: often a code
# identifier, an env var's name, a path, a timestamp or prose that the rule took along. Those are not matched;
# the rest is matched whole, and a random-looking high_entropy token by pieces too.
KNOWN_CONTEXT = {"assignment", "keyword_value", "env_line", "header", "bearer", "high_entropy", "local_host",
                 "env-file", "settings-secret-key", "config-secret"}
# Matched only where the value ends (not inside a longer address or host name).
KNOWN_BOUNDED = {"email", "host", "local_host"}
PLACEHOLDER_IN = re.compile(r"\[(?:secret|redacted|email|user|name|host|ip)\]|\[id-\d+\]|~/app")
CODE_LIKE = re.compile(r"[a-z]+(?:[-_.:](?:[a-z]+|\d+))*|[A-Z][A-Z0-9_]*|:?[a-z_]+[!?]?"
                       r"|[A-Za-z_][A-Za-z_]*(?:\.[A-Za-z_][A-Za-z_]*)+[!?]?|(?:\.{1,2}/|/|~/)?(?:[a-z0-9_.@-]+/)+[a-z0-9_.@-]*"
                       r"|\d{4}-\d\d-\d\d(?:[T ][\d:.]+(?:Z|[+-]\d\d:?\d\d)?)?|[\d.,:]+")
PREFIX = re.compile(r"^(?:sandbox-)?(?:sk-ant-|sk-(?:proj-|svcacct-|admin-)?|(?:sk|pk|rk)_(?:live|test)_|whsec_|sq0[a-z]{3}-"
                    r"|EAAA|gh[pousr]_|github_pat_|AKIA|ASIA|gl[a-z]{2,4}-|xox[a-z]-|xapp-|AIza|ya29\.|GOCSPX-|pypi-AgE"
                    r"|npm_|hf_|hv[sb]\.|SG\.|do[opr]_v1_|fo1_|fm[12][a-z]?_|shp[a-z]{2}_|lin_api_|PMAK-|sntry[su]_|glc_"
                    r"|glsa_|sbp_|dp\.[a-z]+\.|SFMyNTY\.|age1|eyJ|AGE-SECRET-KEY-1|ccof:|cnon:)")


def known_class(kind, v):
    """How a known value is matched: "pieces" (whole and every 12-character piece), "whole", or "excluded: why"."""
    if len(v) < KNOWN_MIN:
        return "excluded: shorter than 8"
    if v.lower() in KNOWN_EXCLUDED:
        return "excluded: ordinary word"
    if PLACEHOLDER_IN.search(v):
        return "excluded: already holds a redaction (the value inside was recorded on its own)"
    if re.fullmatch(r"[^\s@]+@([^\s@]+)", v) and SAFE_EMAIL_DOMAINS.search(v.split("@")[1]):
        return "excluded: an address on a documentation or test domain (a fixture, not a secret)"
    cred = v.split("://")[-1].rsplit("@", 1)[0] if kind == "url_userinfo" and "@" in v else v
    if "$" in cred and not re.search(r"[A-Za-z0-9+/=_-]{4,}", INTERPOLATION.sub("", cred)):
        return "excluded: interpolations only (${VAR}, $VAR), no literal credential"
    if kind in KNOWN_CONTEXT:
        if re.search(r"\s", v) or re.search(r"[(){}<>\[\]]|::|#\{", v) or CODE_LIKE.fullmatch(v):
            return "excluded: an identifier, name, path, code, timestamp or prose taken along, not a credential"
        if kind == "high_entropy":
            return "pieces" if high_entropy(v) and len(v) >= KNOWN_PIECE_FROM else "whole"
    if kind in KNOWN_SHAPED and len(v) >= KNOWN_PIECE_FROM:
        return "pieces"
    return "whole"


def sha(s):
    return hashlib.sha256(s.encode("utf-8", "surrogatepass")).hexdigest()


def entropy(s):
    c = collections.Counter(s)
    return -sum(n / len(s) * math.log2(n / len(s)) for n in c.values())


def high_entropy(tok):
    """A random-looking token: mixed case and digits, not a hex digest, not a path, enough entropy."""
    if re.fullmatch(r"[0-9a-f]{7,128}|[0-9A-F]{7,128}", tok):
        return False  # git hashes and digests
    if not (re.search(r"[A-Z]", tok) and re.search(r"[a-z]", tok) and re.search(r"\d", tok)):
        return False
    if counting_run(tok):
        return False  # a hand-written test string (ABCDEFGH..., 0123456789)
    parts = tok.split("/")
    if len(parts) >= 2 and not any(re.search(r"[A-Z]", p) and re.search(r"[a-z]", p) and re.search(r"\d", p) for p in parts):
        return False  # a path or a URL's path: no segment mixes upper, lower and digits (hexdocs.pm/app/0.1.0/AppWeb)
    if re.fullmatch(r"[a-z]*(?:[A-Z][a-z]+|\d{1,4})+", tok):
        return False  # CamelCase
    if tok.count("/") * 12 > len(tok) or tok.count("_") * 8 > len(tok) or tok.count("-") * 8 > len(tok):
        return False  # paths, snake_case and kebab-case identifiers
    if re.match(r"sha(?:1|256|384|512)-", tok):
        return False  # a subresource-integrity digest (package-lock.json)
    if wordy(tok):
        return False  # words and numbers joined by separators: DATABASE_PATH=app_dev_12345, 10-plan-the-thing/01-PLAN
    return entropy(tok) > 3.8


def counting_run(tok, n=8):
    """n characters in a row each one more than the last."""
    k = 1
    for i in range(1, len(tok)):
        k = k + 1 if tok[i].isalnum() and tok[i - 1].isalnum() and ord(tok[i]) - ord(tok[i - 1]) == 1 else 1
        if k >= n:
            return True
    return False


def wordy(tok):
    """Two or more segments, each a word (lower, UPPER or Capitalised) or a number: an identifier, not a token."""
    segs = [x for x in re.split(r"[-_/=.:+]", tok) if x]
    return len(segs) >= 2 and all(re.fullmatch(r"[a-z]+|[A-Z]+|[A-Z][a-z]+|\d+|[A-Za-z]{1,2}\d{1,3}", x) for x in segs)


def random_parts(v):
    """The parts of a high-entropy value that are themselves random-looking (a path's or an assignment's words
    dropped): the only parts whose 12-character pieces mean anything."""
    return [x for x in re.split(r"[/=\s]+", v) if len(x) >= KNOWN_PIECE and high_entropy(x)]


# A word naming what a four-part number is an address of: such a number is never read as a version.
ADDRESS_WORDS = {"ip", "ipv4", "ips", "host", "hostname", "address", "addr", "server", "dns", "gateway", "from", "to",
                 "at", "via", "connect", "connected", "ping", "remote", "peer", "proxy", "client", "nameserver", "inet"}


def version_context(before):
    """True when the text before a four-part number names a product and its version ("Rails 8.1.4.1", "v8.1.4.1",
    "Chrome/120.0.6099.109"): a capitalised name, then a space or slash and an optional v, not an address word."""
    if re.search(r"(?<![A-Za-z0-9])v$", before):
        return True
    m = re.search(r"(?<![\w.-])([A-Z][A-Za-z0-9+]*)[ /]v?$", before)
    return bool(m) and m.group(1).lower() not in ADDRESS_WORDS


def allowed(rule, m, value):
    """True when a match is a documented placeholder, fiction or a local default rather than a finding."""
    if rule == "email":
        return m.group(0).lower() in SAFE_EMAILS or bool(SAFE_EMAIL_DOMAINS.search(m.group(1)))
    if rule == "home-path":
        return m.group(1).lower() in SAFE_HOME_USERS
    if rule == "ipv4":
        try:
            ip = ipaddress.ip_address(m.group(0))
        except ValueError:
            return True  # a version number such as 1.2.3.400
        return not ip.is_global or version_context(m.string[:m.start()])
    if rule == "url-with-password":
        return PLACEHOLDER.match(m.group(2)) is not None or (
            m.group(2).lower() in STOCK_PASSWORDS and m.group(3).lower() in LOCAL_HOSTS)
    if rule == "high-entropy":
        return not high_entropy(value)
    if rule in ("copyright-holder", "author-credit"):
        return value.lower().startswith(("claude", "notice", "holder", "owner", "license", "the copyright", "year", "yyyy"))
    if rule == "personal-url":
        return value.lower() in ALLOWED_NAMES or value.lower() in NOT_ACCOUNTS
    if rule == "phone":
        return not 10 <= len(re.sub(r"\D", "", value)) <= 15
    if rule == "bearer-token":
        return not re.search(r"\d", value) or PLACEHOLDER.match(value) is not None
    if rule in ("secret-keybase", "phoenix-salt"):
        if re.fullmatch(r"[a-z_][a-z0-9_]*", value) and not re.search(r"\d", value):
            return True  # a variable's name (secret_key_base: secret_key_base), not a value
        if m.string[m.end():m.end() + 1] in (".", "("):
            return True  # code: Endpoint.config(:secret_key_base), System.get_env(...)
    if rule in ("env-secret", "generic-secret-assignment", "secret-keybase", "django-secret-key", "authorization-header",
                "phoenix-salt"):
        return PLACEHOLDER.match(value) is not None
    return False


def unescape(s):
    """One level of backslash escaping removed: \\n is a newline, \\" a quote, \\\\ one backslash."""
    def rep(m):
        c = m.group(1)
        if c[0] == "u" and len(c) == 5:
            try:
                return chr(int(c[1:], 16))
            except ValueError:
                return c
        return {"n": "\n", "t": "\t", "r": "\r"}.get(c, c)
    return re.sub(r"\\(u[0-9a-fA-F]{4}|.)", rep, s, flags=re.S)


def strings_of(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for k, v in x.items():
            yield str(k)
            yield from strings_of(v)
    elif isinstance(x, list):
        for v in x:
            yield from strings_of(v)


JSON_STRING = re.compile(r'"(?:[^"\\\n]|\\.)*"')


def texts_of(line, is_json):
    """The forms one line is read in: as it is; its decoded JSON strings; each with one and two escape levels removed."""
    base = [line]
    if is_json:
        try:
            base += list(strings_of(json.loads(line)))
        except ValueError:
            for lit in JSON_STRING.findall(line):
                try:
                    base.append(json.loads(lit))
                except ValueError:
                    pass
    out, seen = [], set()
    for t in base:
        forms = [t]
        if "\\" in t:
            u1 = unescape(t)
            forms.append(u1)
            if "\\" in u1:
                forms.append(unescape(u1))
        for f in forms:
            if f not in seen:
                seen.add(f)
                out.append(f)
    return out


def run(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10, cwd=HERE).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def identity():
    """The operator's names, emails and hosts, derived here. Never written anywhere."""
    words = set()
    for v in (os.environ.get("USER"), os.environ.get("LOGNAME"), os.path.basename(os.path.expanduser("~")),
              run("git", "config", "user.name")):
        if v:
            words.add(v)
    e = run("git", "config", "user.email")
    if "@" in e:
        words.update({e, e.split("@")[0]})
    for h in (socket.gethostname(), run("scutil", "--get", "ComputerName"), run("scutil", "--get", "LocalHostName"),
              run("scutil", "--get", "HostName")):
        if h:
            h = re.sub(r"(?i)\.local$", "", h)
            words.update({h, h.replace(" ", "-"), h.replace("’", "").replace("'", "").replace(" ", "-")})
    return sorted({w for w in words if len(w) >= 3}, key=len, reverse=True)


# ---------- known values

SECRET_NAME = re.compile(r"(?i)(?:KEY|SECRET|TOKEN|PASS|PWD|DSN|SALT|CREDENTIAL|PRIVATE|SIGNING|AUTH|APPLICATION_ID)")
EXS_NAME_RX = re.compile(r"(?i)\b(\w*(?:secret|salt|_key|key_|token|password|passwd|credential|application_id)\w*)"
                        r"\s*(?::|=>|=)\s*\"([^\"\n]+)\"")
ENV_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(\"[^\"\n]*\"|'[^'\n]*'|[^#\n]*)")
URL_PASS_RX = re.compile(r"://[^\s:/@]+:([^\s@/]+)@")


def encrypted(name, text):
    return ".enc." in name or name.endswith(".enc") or "ENC[AES256_GCM" in text or re.search(r"(?m)^\s*\"?sops\"?\s*:", text)


def harvest_env(dirs):
    """Literal secret values from env and config files under DIRS. Encrypted (sops) files are skipped, never
    decrypted. Returns ([(kind, value)], {skipped encrypted files, files read})."""
    vals, stats = set(), collections.Counter()
    for d in dirs:
        for root, sub, names in os.walk(d):
            sub[:] = [x for x in sub if x not in PRUNE]
            parent = os.path.basename(root)
            for n in names:
                envish = n == ".env" or n.startswith(".env") or n.endswith(".env")
                conf = parent == "config" and (".secret" in n or n.endswith(".exs"))
                settings = n == "settings.py"
                if not (envish or conf or settings):
                    continue
                path = os.path.join(root, n)
                try:
                    with open(path, errors="replace") as fh:
                        text = fh.read(2_000_000)
                except OSError:
                    continue
                if encrypted(n, text):
                    stats["encrypted files skipped"] += 1
                    continue
                stats["files read"] += 1
                if envish or (conf and ".secret" in n and not n.endswith(".exs")):
                    for line in text.splitlines():
                        m = ENV_LINE.match(line)
                        if not m:
                            continue
                        v = m.group(2).strip().strip("\"'")
                        if SECRET_NAME.search(m.group(1)):
                            vals.add(("env-file", v))
                        for u in URL_PASS_RX.finditer(v):
                            vals.add(("env-file", u.group(1)))
                if settings:
                    for m in re.finditer(r"(?m)^\s*SECRET_KEY\s*=\s*['\"]([^'\"\n]+)['\"]", text):
                        vals.add(("settings-secret-key", m.group(1)))
                if conf:
                    for m in EXS_NAME_RX.finditer(text):
                        vals.add(("config-secret", m.group(2)))
                    for u in URL_PASS_RX.finditer(text):
                        vals.add(("config-secret", u.group(1)))
    return sorted(v for v in vals if v[1]), stats


def read_known(paths):
    """Known values from files of `kind<TAB>value` lines (or bare values), or folders of such files."""
    out = set()
    for p in paths:
        files = [p] if os.path.isfile(p) else sorted(
            os.path.join(r, n) for r, _, ns in os.walk(p) for n in ns
            if n.endswith(".txt") and n != "names.txt") if os.path.isdir(p) else []  # names.txt: a name scanner's input
        for f in files:
            with open(f, encoding="utf-8", errors="surrogateescape") as fh:
                for line in fh:
                    line = line.rstrip("\n")
                    if not line or line.startswith("#"):
                        continue
                    kind, tab, value = line.partition("\t")
                    if not tab:
                        kind, value = "listed", line
                    out.add((kind, json.loads(value) if value.startswith('"') else value))
    return sorted(out)


class Known:
    """Matches known values in text: raw, JSON-escaped, URL-encoded, and 12-character pieces of 16+ values.
    An 8-gram index finds the candidate values of a line, so a line holding none costs one set operation."""

    def __init__(self, pairs):
        self.excluded = collections.Counter()
        self.values = []  # (kind, value, variants lowercased, pieces lowercased)
        seen = {}
        rank = {"pieces": 0, "whole": 1}
        for kind, v in pairs:
            how = known_class(kind, v)
            if how.startswith("excluded"):
                self.excluded[how[len("excluded: "):]] += 1
                continue
            if v not in seen or rank[how] < rank[seen[v][1]]:
                seen[v] = (kind, how)
        self.index = collections.defaultdict(set)
        for i, (v, (kind, how)) in enumerate(sorted(seen.items())):
            forms = {v, json.dumps(v)[1:-1], json.dumps(json.dumps(v)[1:-1])[1:-1], urllib.parse.quote(v, safe=""),
                     urllib.parse.quote_plus(v)}
            forms = {f.lower() for f in forms}
            pieces = set()
            if how == "pieces":
                parts = random_parts(v) if kind == "high_entropy" else [PREFIX.sub("", v)]
                for part in parts:
                    for f in (part.lower(), json.dumps(part)[1:-1].lower()):
                        pieces.update(x for x in (f[j:j + KNOWN_PIECE] for j in range(len(f) - KNOWN_PIECE + 1))
                                      if entropy(x) >= 3.0)  # "aaaaaaaaaaaa" or "abababababab" is no evidence
            self.values.append((kind, v, forms, pieces))
            for f in forms | pieces:
                for j in range(len(f) - 7):
                    self.index[f[j:j + 8]].add(i)

    @staticmethod
    def _at(low, f, bounded):
        if not bounded:
            return f in low
        i = low.find(f)
        while i >= 0:
            if not re.match(r"[a-z0-9.-]", low[i + len(f):i + len(f) + 1]):
                return True
            i = low.find(f, i + 1)
        return False

    def find(self, text):
        low = text.lower()
        grams = {low[j:j + 8] for j in range(len(low) - 7)}
        cands = set()
        for g in grams & self.index.keys():
            cands |= self.index[g]
        hits = []
        pieces = None
        for i in sorted(cands):
            kind, v, forms, vp = self.values[i]
            if any(self._at(low, f, kind in KNOWN_BOUNDED) for f in forms):
                hits.append((kind, v))
                continue
            if vp:
                if pieces is None:
                    pieces = {low[j:j + KNOWN_PIECE] for j in range(len(low) - KNOWN_PIECE + 1)}
                if not pieces.isdisjoint(vp):
                    hits.append((kind, v))
        return hits


# ---------- scanning

def finding(path, line, rule, cls, match):
    return {"file": path, "line": line, "rule": rule, "class": cls, "sha256": sha(match),
            "head": "" if rule in QUIET else match[:4], "length": len(match)}


def files_under(paths):
    """(absolute path, path to print) for every file; chunks that only repeat their whole-session file are paired."""
    for p in paths:
        p = os.path.abspath(p)
        if os.path.isfile(p):
            yield p, os.path.basename(p)
            continue
        for root, dirs, names in os.walk(p):
            dirs[:] = sorted(d for d in dirs if d not in (".git",))
            for n in sorted(names):
                f = os.path.join(root, n)
                yield f, os.path.relpath(f, p)


def repeated_chunks(files):
    """Chunk files <sNN>/NNNN.jsonl whose concatenation is byte for byte <sNN>.jsonl: their lines are the whole
    file's lines, scanned there once."""
    by_dir = collections.defaultdict(list)
    for f, _ in files:
        if re.fullmatch(r"\d{4}\.jsonl", os.path.basename(f)):
            by_dir[os.path.dirname(f)].append(f)
    skip = set()
    for d, chunks in by_dir.items():
        whole = d + ".jsonl"
        if not os.path.isfile(whole):
            continue
        with open(whole, "rb") as fh:
            want = fh.read()
        got = b"".join(open(c, "rb").read() for c in sorted(chunks))
        if got == want:
            skip.update(chunks)
    return skip


def scan_file(path, shown, idents, known, out):
    with open(path, "rb") as fh:
        data = fh.read()
    if b"\0" in data[:8192]:
        out.append(finding(shown, 0, "unreadable-binary", "hard", shown))
        return
    text = data.decode("utf-8", errors="replace")
    is_json = path.endswith((".json", ".jsonl"))
    for ln, line in enumerate(text.splitlines(), 1):
        for rule, cls, value in line_findings(line, is_json, idents, known):
            out.append(finding(shown, ln, rule, cls, value))


def line_findings(line, is_json=False, idents=(), known=None):
    """(rule, class, value) for one line, read in every form texts_of gives: layers 2, 3 and 4."""
    out, seen = [], set()
    for t in texts_of(line, is_json):
        for rule, cls, rx, g in COMPILED:
            for m in rx.finditer(t):
                value = m.group(g)  # the secret part: what is hashed, measured and waived
                if (rule, value) in seen or allowed(rule, m, value):
                    continue
                seen.add((rule, value))
                out.append((rule, cls, value))
        low = t.lower()
        for w in idents:
            if w.lower() in low and ("identity", w) not in seen:
                seen.add(("identity", w))
                out.append(("identity", "hard", w))
        if known is not None:
            for kind, v in known.find(t):
                if ("known", v) not in seen:
                    seen.add(("known", v))
                    out.append(("known-value:" + kind, "hard", v))
    return out


def gitleaks_config_files(paths):
    bad = []
    for p in paths:
        for root, dirs, names in os.walk(p):
            for n in names:
                if n in (".gitleaks.toml", ".gitleaksignore", "gitleaks.toml"):
                    bad.append(os.path.relpath(os.path.join(root, n), p))
    return bad


def scan_gitleaks(targets, scratch):
    """gitleaks over each target folder or file. Returns findings; raises RuntimeError when it cannot run."""
    exe = shutil.which("gitleaks")
    if not exe:
        raise RuntimeError("gitleaks is not installed: the gate cannot run (brew install gitleaks)")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GITLEAKS_")}
    ignore_dir = tempfile.mkdtemp(dir=scratch)
    out = []
    for i, (target, mapper) in enumerate(targets):
        rep = os.path.join(scratch, f"gitleaks-{i}.json")
        cmd = [exe, "dir", target, "--report-format", "json", "--report-path", rep, "--no-banner", "--exit-code", "0",
               "--ignore-gitleaks-allow", "--gitleaks-ignore-path", ignore_dir, "--log-level", "error", "--redact=0"]
        r = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=ignore_dir)
        if r.returncode != 0:
            raise RuntimeError(f"gitleaks failed (exit {r.returncode}): {r.stderr.strip()[:300]}")
        try:
            with open(rep) as fh:
                found = json.load(fh) or []
        except (OSError, ValueError) as e:
            raise RuntimeError(f"gitleaks wrote no readable report: {e}")
        finally:
            if os.path.exists(rep):
                os.unlink(rep)
        for f in found:
            secret = f.get("Secret") or f.get("Match") or ""
            shown, line = mapper(f.get("File") or "", f.get("StartLine") or 0)
            out.append(finding(shown, line, "gitleaks:" + str(f.get("RuleID", "?")), "hard", secret))
    return out


def decoded_mirror(files, skip, scratch):
    """A private mirror of every JSON file's decoded strings (one and two escape levels removed too), for gitleaks.
    Returns (folder, mapper from a mirror file and line back to the bundle's file and line)."""
    mdir = os.path.join(scratch, "mirror")
    os.makedirs(mdir)
    lines_of = {}
    for n, (path, shown) in enumerate(files):
        if path in skip or not path.endswith((".json", ".jsonl")):
            continue
        name = f"{n:06d}.txt"
        back = []
        with open(path, encoding="utf-8", errors="replace") as fh, open(os.path.join(mdir, name), "w") as w:
            for ln, line in enumerate(fh, 1):
                for t in texts_of(line.rstrip("\n"), True)[1:]:
                    for part in t.split("\n"):
                        w.write(part + "\n")
                        back.append(ln)
        lines_of[name] = (shown, back)

    def mapper(f, line):
        shown, back = lines_of.get(os.path.basename(f), (f, []))
        return shown, back[line - 1] if 0 < line <= len(back) else line
    return mdir, mapper


def load_waivers(path):
    if not path or not os.path.exists(path):
        return {}
    try:
        with open(path) as fh:
            data = json.load(fh)
    except (OSError, ValueError) as e:
        raise RuntimeError(f"waivers file unreadable: {e}")
    if not isinstance(data, list):
        raise RuntimeError("waivers: a JSON list of {rule, sha256, reason, added}")
    out = {}
    for i, w in enumerate(data):
        if not (isinstance(w, dict) and set(w) == {"rule", "sha256", "reason", "added"}):
            raise RuntimeError(f"waiver {i}: exactly rule, sha256, reason, added")
        if not re.fullmatch(r"[0-9a-f]{64}", str(w["sha256"])) or not str(w["reason"]).strip() \
                or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(w["added"])) or re.search(r"[*?\[\]]", w["rule"]):
            raise RuntimeError(f"waiver {i}: sha256 must be 64 hex, reason written, added YYYY-MM-DD, rule a name")
        out[(w["rule"], w["sha256"])] = w["reason"]
    return out


def describe(f):
    head = f"{f['head']!r}…" if f["head"] else ""
    return f"{f['file']}:{f['line']} {f['rule']} {head}(len {f['length']})"


# ---------- layer 5: names. Written apart from redact.py's name layer (shared word lists only), so it is a second look.

sys.path.insert(0, HERE)
import names_data as ND  # noqa: E402

ALLOWLIST = os.path.join(HERE, "name-allowlist.json")
WORDS = re.compile(r"[A-Za-z][A-Za-z'’-]*")
CAP = re.compile(r"[A-Z][a-z]+(?:[-'’][A-Z][a-z]+)?$")
SMALL = {"the", "a", "an", "and", "or", "of", "in", "on", "at", "to", "for", "with", "by", "from", "is", "was", "as",
         "but", "if", "then", "so", "not", "no", "yes", "it", "this", "that", "we", "i", "you", "he", "she"}
NOT_A_PERSON = re.compile(r"(?i)claude|anthropic|\[bot\]|\bbot\b|github|actions?\b|dependabot|renovate|noreply|codemyspec|"
                          r"code.my.spec|spex|runner|^root$|^admin$|^user$|^unknown$|^test|^eval snapshot$")
CODE_BLOCK = re.compile(r"```.*?(?:```|$)|~~~.*?(?:~~~|$)|`[^`\n]*`|<(?:code|pre)>.*?</(?:code|pre)>", re.S)
NOT_HANDLES = {"moduledoc", "doc", "spec", "impl", "type", "typep", "opaque", "typedoc", "callback", "macrocallback",
               "behaviour", "behavior", "derive", "tag", "moduletag", "describetag", "enforce_keys", "primary_key",
               "foreign_key_type", "schema_prefix", "timestamps_opts", "required", "optional", "pytest", "property",
               "staticmethod", "classmethod", "dataclass", "app", "router", "endpoint", "media", "import", "apply",
               "tailwind", "layer", "keyframes", "font", "param", "returns", "return", "example", "deprecated", "todo",
               "see", "here", "channel", "everyone", "latest", "next", "types", "component", "injectable", "test",
               "override", "plugin", "source", "theme", "utility", "variant", "custom", "config", "inner_block", "flash",
               "form", "field", "rest", "socket", "conn", "streams", "current_user", "current_scope", "page_title",
               "live_action", "myself", "me", "you", "all", "main", "dev", "beta", "canary", "rc", "agent", "claude",
               "mention", "file", "path", "url", "id", "name", "html", "click", "submit", "change", "event"}
PROSE_INPUT_KEYS = {"prompt", "description", "message", "question", "questions", "header", "subject", "body", "title",
                    "text", "summary", "notes", "note", "reason", "answer", "answers", "activeForm", "label", "comment"}
PROSE_TOOLS = {"Task", "Agent", "SendMessage", "AskUserQuestion", "WebFetch", "WebSearch"}
SPEC_PATH = re.compile(r"(?:^|/)evals/[^/]+/spec/")


def given(w):
    return w.lower() in ND.GIVEN_NAMES and w.lower() not in ND.STOPWORDS


def repo_folders(d):
    """A run's git work folders: app/, source/ and each of copies/*, source/*, plant/*."""
    subs = ["app", "source"]
    for x in ("copies", "source", "plant"):
        if os.path.isdir(os.path.join(d, x)):
            subs += [os.path.join(x, y) for y in sorted(os.listdir(os.path.join(d, x)))]
    return [(s, os.path.join(d, s)) for s in subs if os.path.exists(os.path.join(d, s, ".git"))]


def raw_files(d):
    out = []
    for root, dirs, names in os.walk(os.path.join(d, "transcripts")):
        dirs[:] = [x for x in dirs if x not in PRUNE]
        out += [os.path.join(root, n) for n in names if n.endswith(".jsonl")]
    return sorted(out)


def known_names(people_from=()):
    """The operator's and every run's git people's names, and the names in raw transcripts' trailers and account
    metadata: each full name and its parts (3+ letters, not a common word). Derived here, never written out."""
    names = set()

    def add(n):
        n = " ".join(str(n).split())
        if len(n) < 3 or "@" in n or NOT_A_PERSON.search(n):
            return
        if n.lower() not in ND.STOPWORDS:
            names.add(n)
        names.update(p for p in re.findall(r"[A-Za-z][A-Za-z'’-]*[A-Za-z]", n) if len(p) >= 3 and p.lower() not in ND.STOPWORDS)

    for cmd in (("git", "config", "user.name"), ("git", "config", "--global", "user.name"), ("id", "-F")):
        add(run(*cmd))
    trailer = re.compile(r"(?i)(?:co-authored|signed-off|reviewed|reported|helped)-by\s*:\s*([^<\n\\\"]{2,80}?)\s*<")
    account = re.compile(r"\\*\"(?:organi[sz]ation_?[Nn]ame|orgName|accountName|account_name|userDisplayName|"
                         r"accountDisplayName)\\*\"\s*:\s*\\*\"([^\"\\]{2,80})")
    for d in people_from:
        for _s, g in repo_folders(d):
            for line in run("git", "-C", g, "log", "--all", "--format=%an%n%cn").splitlines():
                add(line)
        for f in raw_files(d):
            with open(f, errors="replace") as fh:
                for line in fh:
                    low = line[:200000].lower()
                    if "-by" in low:
                        for m in trailer.finditer(line):
                            add(m.group(1))
                    if "name" in low:
                        for m in account.finditer(line):
                            add(m.group(1))
    return names


def other_projects(people_from=(), allow=()):
    """Names of the operator's other projects and repositories: folders under a code folder in the raw transcripts'
    paths, and git remotes of the runs' work copies, minus each run's own app and the eval's own names."""
    found, own = set(), set()
    seg = re.compile(r"(?:/(?:Users|home)/[^/\"'\s\\]+|/Volume[s]/[^/\"'\\]+)/(?:[^/\"'\s\\]+/)*?(?:github|code|src|projects|"
                     r"repos|work|dev)/([A-Za-z0-9_.-]{3,80})")
    cms = re.compile(r"\\*\"(?:project_name|projectName|project_slug|active_project)\\*\"\s*:\s*\\*\"([^\"\\]{2,80})")
    for d in people_from:
        own.add(os.path.basename(d))
        for sub, g in repo_folders(d):
            names = set()
            for line in run("git", "-C", g, "remote", "-v").splitlines():
                m = re.search(r"[:/]([^/:\s]+)/([^/\s]+?)(?:\.git)?(?:\s|$)", line)
                if m:
                    names.update(m.groups())
            if sub == "app":
                own |= names | {os.path.basename(os.path.realpath(g))}
            else:
                found |= names
        for f in raw_files(d):
            with open(f, errors="replace") as fh:
                for line in fh:
                    if "/github/" in line or "/code/" in line or "/projects/" in line or "/repos/" in line:
                        found.update(m.group(1) for m in seg.finditer(line))
                    if "project" in line:
                        found.update(m.group(1) for m in cms.finditer(line))
    generic = {"github", "code", "src", "source", "projects", "project", "repos", "repo", "work", "worktrees", "worktree",
               "tmp", "temp", "var", "private", "home", "users", "volumes", "documents", "desktop", "downloads", "library",
               "caches", "cache", "claude", "config", "app", "apps", "spec", "specs", "plant", "copies", "runs",
               "transcripts", "sessions", "scratchpad", "node_modules", "deps", "build", "dist", "lib", "test", "tests",
               "plugins", "marketplaces", "workflow", "evals"}
    allow = {a.lower() for a in allow}
    out = set()
    for p in found - own:
        b = p.lower()
        if len(b) < 4 or b in generic or b in ND.STOPWORDS or b[0] in ".-" or "." in b or b in allow \
                or b.replace("-", " ") in allow or re.fullmatch(r"[\d.v-]+", b) \
                or re.match(r"(?:drill|plant|codemyspec|code[-_]my[-_]spec|base[-_]crm|auction|evals?|crm)(?:$|[-_])", b):
            continue
        out.add(p)
    return out


def word_rx(words, ignore_case=True):
    words = sorted({w for w in words if w}, key=lambda w: (-len(w), w))
    if not words:
        return None
    return re.compile(("(?i)" if ignore_case else "") + r"(?<![A-Za-z0-9])(?:" + "|".join(map(re.escape, words)) +
                      r")(?![A-Za-z0-9])")


def project_forms(p):
    parts = [x for x in re.split(r"[-_ .]+", p) if x]
    return {p} | ({"_".join(parts), "-".join(parts), " ".join(parts), "".join(parts)} if len(parts) > 1 else set())


def names_in(text):
    """(start, end, how) of each name-like span in prose: given name + surname, honorific + name, greeting + name,
    a given name's possessive, a given name mid-sentence, a firstname.lastname address's local part."""
    hits = []
    toks = [(m.start(), m.end(), m.group(0)) for m in WORDS.finditer(text)]
    skip_to = -1
    for i, (a, b, w) in enumerate(toks):
        if a < skip_to:
            continue
        base = re.sub(r"['’]s$", "", w)
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        gap = text[b:nxt[0]] if nxt else ""
        prev = toks[i - 1] if i else None
        if a and text[a - 1] in "._/@$:#-\\":
            continue  # inside a dotted module, a path, a handle or a key
        nbase = re.sub(r"['’]s$", "", nxt[2]) if nxt else ""
        if nxt and gap in (" ", "\t") and CAP.match(w) and given(w) and CAP.match(nbase) \
                and nbase.lower() not in ND.NOT_SURNAME and nbase.lower() not in SMALL \
                and not re.match(r"[\w@/(]", text[nxt[1]:nxt[1] + 1]):
            hits.append((a, a + len(w) + len(gap) + len(nbase), "pair"))
            skip_to = nxt[1]
            continue
        if w in ND.HONORIFICS and nxt and re.fullmatch(r"\.?[ \t]+", gap) and CAP.match(nxt[2]):
            hits.append((nxt[0], nxt[1], "honorific"))
            skip_to = nxt[1]
            continue
        greeting = w in ND.GREETINGS or (prev is not None and f"{prev[2]} {w}" in ND.GREETINGS)
        if greeting and nxt and re.fullmatch(r"[ \t,:]+", gap) and CAP.match(nbase):
            start = prev[0] if (prev is not None and f"{prev[2]} {w}" in ND.GREETINGS) else a
            lead = text[text.rfind("\n", 0, start) + 1:start]
            if (re.fullmatch(r"[ \t>*_-]*", lead) or re.search(r"[.!?>]\s*$", lead)) and nbase.lower() not in ND.STOPWORDS \
                    and nbase.lower() not in SMALL and nbase.lower() not in ND.NOT_SURNAME:
                hits.append((nxt[0], nxt[0] + len(nbase), "greeting"))
                skip_to = nxt[1]
                continue
        if w != base and CAP.match(base) and given(base):
            hits.append((a, a + len(base), "possessive"))
            continue
        if CAP.match(w) and given(w) and prev is not None and text[prev[1]:a] in (" ", ", ") and \
                (prev[2][:1].islower() or prev[2][-1:].isdigit() or text[prev[1]:a] == ", ") and \
                not re.match(r"[.(@/\[{-]\w|\w", text[b:b + 2]):
            hits.append((a, b, "given"))
    for m in re.finditer(r"(?<![\w.%+-])([a-z]+)[._]([a-z]{2,})(?=@[A-Za-z0-9-]+\.)", text):
        if given(m.group(1)):
            hits.append((m.start(), m.end(), "email-local"))
    return hits


class NameLayer:
    """Known real names (hard everywhere), other projects (hard everywhere), and in prose: heuristic names not on the
    allowlist or in the eval's fiction, and @handles of people."""

    def __init__(self, people_from=(), bundle_paths=(), allowlist=ALLOWLIST, extra_known=(), fiction_files=()):
        with open(allowlist) as fh:
            entries = json.load(fh)
        for i, e in enumerate(entries):
            if not (isinstance(e, dict) and set(e) == {"name", "kind", "reason"} and str(e["reason"]).strip()
                    and e["kind"] in ("persona", "product", "place", "other")):
                raise RuntimeError(f"name allowlist entry {i}: exactly name, kind (persona|product|place|other), reason")
        self.allow_full = {e["name"].lower() for e in entries}
        self.allow_words = {e["name"].lower() for e in entries if " " not in e["name"]} | {
            w.lower() for e in entries if " " in e["name"] and e["kind"] in ("persona", "other")
            for w in re.findall(r"[A-Za-z]+", e["name"])}
        self.known = {k for k in known_names(people_from) | set(extra_known) if k.lower() not in self.allow_full}
        self.known_low = {k.lower() for k in self.known}
        self.rx_known = word_rx(self.known)
        projects = other_projects(people_from, self.allow_full)
        self.rx_projects = word_rx({f for p in projects for f in project_forms(p) if len(f) >= 4})
        self.fiction = (self._fiction(bundle_paths) | self._fiction_of(fiction_files)) - self.known_low
        self.counts = {"known names": len(self.known), "projects": len(projects), "fiction": len(self.fiction),
                       "allowlist": len(entries)}
        self.hits = collections.Counter()

    def _fiction(self, paths):
        """Names in the bundle's own briefs, journeys and the judge suite's steps, tests, world and fixtures."""
        out = set()
        for p in paths:
            for root, _d, names in os.walk(p):
                for n in names:
                    f = os.path.join(root, n)
                    rel = f.replace(os.sep, "/")
                    if not (re.search(r"/evals/[^/]+/brief-[^/]+\.md$", rel) or re.search(r"/evals/[^/]+/journeys/", rel)
                            or re.search(r"/evals/[^/]+/spec/(?:journeys|steps|tests|fixtures)/", rel)
                            or rel.endswith("/spec/world.ts")):
                        continue
                    out |= self._fiction_of([f])
        return out

    @staticmethod
    def _fiction_of(files):
        out = set()
        for f in files:
            try:
                with open(f, encoding="utf-8") as fh:
                    text = fh.read()
            except (UnicodeDecodeError, OSError):
                continue
            for a, b, _h in names_in(text):
                out.update(x.lower() for x in re.findall(r"[A-Za-z]+", text[a:b]) if len(x) > 1)
            for m in re.finditer(r"(?<![\w.-])([A-Z][a-z]+)(?:[ \t]+([A-Z][a-z]+))?", text):
                if given(m.group(1)):
                    out.update(x.lower() for x in m.groups() if x)
            for m in re.finditer(r"([A-Za-z]+)[._]?([A-Za-z]*)@[\w-]+\.(?:test|example|invalid)\b", text):
                if given(m.group(1)):
                    out.update(x.lower() for x in m.groups() if x)
        return out

    def ok(self, name):
        toks = [t.lower() for t in re.findall(r"[A-Za-z]+", name) if len(t) > 1]
        if any(t in self.known_low for t in toks):
            return False
        low = " ".join(name.lower().split())
        return low in self.allow_full or all(t in self.fiction or t in self.allow_words for t in toks)

    def everywhere(self, text):
        out = []
        if self.rx_known:
            out += [("name-known", m.group(0)) for m in self.rx_known.finditer(text)]
        if self.rx_projects:
            out += [("project-name", m.group(0)) for m in self.rx_projects.finditer(text)]
        return out

    def prose(self, text):
        out, i, parts = [], 0, []
        for m in CODE_BLOCK.finditer(text):
            parts.append(text[i:m.start()])
            i = m.end()
        parts.append(text[i:])
        for part in parts:
            for a, b, _how in names_in(part):
                v = part[a:b]
                self.hits["found"] += 1
                if not self.ok(v):
                    out.append(("name-heuristic", v))
                else:
                    self.hits["allowed"] += 1
            for m in re.finditer(r"(?<![\w@./+:\\-])@([A-Za-z][A-Za-z0-9-]{1,38})(?![\w@/(=:-])(?!\.\w)", part):
                line = part[part.rfind("\n", 0, m.start()) + 1:(part.find("\n", m.end()) + 1 or len(part) + 1) - 1]
                if re.search(r"[{}=<>|;\\\[\]]|\bdo\b|\bdef\b|->|::|\bend\b|\(\s*@|@\w+[?(\[]|\w\(", line):
                    continue  # a line of code: assigns and attributes, not people
                h = m.group(1)
                if part[max(0, m.start() - 4):m.start()].lower() == "the " or re.match(r"\s+assigns?\b", part[m.end():]):
                    continue  # a template assign named in prose
                if h.lower() in NOT_HANDLES or h.lower() in ND.STOPWORDS or h.lower() in self.allow_full \
                        or (h.islower() and h in ND.NOT_SURNAME):
                    continue
                out.append(("handle", h))
        return out


def prose_of_events(lines):
    """(line number, prose text) of a transcript file's events: owner and assistant text, prose tool inputs, a commit
    command, and the results of prose tools, markdown reads and git logs (each result paired with its call)."""
    pending = []
    for n, line in enumerate(lines, 1):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        if e.get("role") in ("owner", "assistant") and isinstance(e.get("text"), str):
            yield n, e["text"]
        for c in e.get("tool_calls") or []:
            inp = c.get("input") if isinstance(c.get("input"), dict) else {}
            pending.append((c.get("name"), inp))
            md = str(inp.get("file_path") or inp.get("path") or "").lower().endswith((".md", ".markdown", ".txt"))
            for k, v in inp.items():
                if isinstance(v, (dict, list)):
                    v = "\n".join(strings_of(v))
                if not isinstance(v, str):
                    continue
                if k in PROSE_INPUT_KEYS or (md and k in ("content", "new_string", "old_string", "edits")) \
                        or (k == "command" and "git commit" in v):
                    yield n, v
        if e.get("role") == "tool":
            inp = {}
            for i, (cn, ci) in enumerate(pending):
                if cn == e.get("name"):
                    inp = pending.pop(i)[1]
                    break
            name = str(e.get("name") or "")
            path = str(inp.get("file_path") or inp.get("path") or "").lower()
            if name in PROSE_TOOLS or name.startswith("mcp__") or path.endswith((".md", ".markdown", ".txt")) or \
                    re.search(r"\bgit\s+(?:log|show|commit)\b", str(inp.get("command") or "")):
                if isinstance(e.get("text"), str):
                    yield n, e["text"]


def strings_of_line(line):
    """The JSON strings on one line of indented JSON."""
    out = []
    for x in JSON_STRING.findall(line):
        try:
            out.append(json.loads(x))
        except ValueError:
            pass
    return out


RUN_ID = re.compile(r"^\d{4}-\d\d-\d\d-[a-z0-9]+(?:-[a-z0-9]+)*$", re.I)


def name_findings(path, shown, layer, out):
    """Layer 5 over one file: known names and projects on every line; the heuristic over its prose."""
    with open(path, "rb") as fh:
        data = fh.read()
    if b"\0" in data[:8192]:
        return
    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()
    seen = set()

    # a project the run is named after is in its own id, which every path of the run already publishes
    own_ids = [c.lower() for c in re.split(r"[/\\]", shown) if RUN_ID.match(c)]

    def add(ln, rule, v):
        if rule == "project-name" and any(re.search(r"(?:^|-)" + re.escape(re.sub(r"[\s_.]+", "-", v.lower())) + r"(?:-|$)", c)
                                          for c in own_ids):
            return
        if (ln, rule, v) not in seen:
            seen.add((ln, rule, v))
            out.append(finding(shown, ln, rule, "hard", v))
    is_json = path.endswith((".json", ".jsonl"))
    for ln, line in enumerate(lines, 1):
        for t in texts_of(line, is_json):
            for rule, v in layer.everywhere(t):
                add(ln, rule, v)
    if path.endswith(".md"):
        for rule, v in layer.prose(text):
            ln = next((i for i, line in enumerate(lines, 1) if v in line), 0)
            add(ln, rule, v)
    elif path.endswith(".jsonl"):
        for ln, t in prose_of_events(lines):
            for rule, v in layer.prose(t):
                add(ln, rule, v)
    elif os.path.basename(path) == "evals.json":
        for ln, line in enumerate(lines, 1):
            for t in strings_of_line(line):
                if len(t.split()) >= 3:
                    for rule, v in layer.prose(t):
                        add(ln, rule, v)


# ---------- published test fixtures: the judge suite's own synthetic data, exempt only where the suite ships

def spec_fixture_values(spec_dirs):
    """{value: kind} from each suite's steps/, fixtures/ and world.ts: test users' passwords, phones and emails, and
    the payment provider's public test card nonces. Derived here, separately from redact.py's list."""
    out = {}
    lit = re.compile(r"'([^'\\\n]*)'|\"([^\"\\\n]*)\"|`([^`\\]*)`")
    for sd in spec_dirs:
        files = []
        for sub in ("steps", "fixtures"):
            for root, _d, names in os.walk(os.path.join(sd, sub)):
                files += [os.path.join(root, n) for n in names]
        if os.path.isfile(os.path.join(sd, "world.ts")):
            files.append(os.path.join(sd, "world.ts"))
        for f in sorted(files):
            try:
                with open(f, encoding="utf-8") as fh:
                    code = fh.read()
            except (UnicodeDecodeError, OSError):
                continue
            for m in re.finditer(r"(?i)pass(?:word)?\w*\s*[:=]\s*['\"`]([^'\"`\s]{6,})['\"`]", code):
                out[m.group(1)] = "password"
            for m in re.finditer(r"(?i)(?:fill|type)\w*\([^)]*pass\w*[^)]*,\s*['\"`]([^'\"`\s]{6,})['\"`]", code):
                out[m.group(1)] = "password"
            for m in lit.finditer(code):
                v = next(g for g in m.groups() if g is not None)
                if re.fullmatch(r"(?:cnon|ccof):[\w-]{4,}", v):
                    out[v] = "card nonce"
                elif re.fullmatch(r"\+?[\d ().-]{10,20}", v) and 10 <= len(re.sub(r"\D", "", v)) <= 15:
                    out[v] = "phone"
                elif re.fullmatch(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", v):
                    out[v] = "email"
    return out


def scan(paths, env_from=(), known_paths=(), waivers_path=DEFAULT_WAIVERS, log=print, people_from=(), fixtures_from=(),
         names=True, fiction_from=()):
    """Runs every layer. Returns (open findings, waived findings, notes). Raises RuntimeError if it cannot run."""
    waivers = load_waivers(waivers_path)
    bad = gitleaks_config_files([p for p in paths if os.path.isdir(p)])
    pairs, stats = harvest_env(env_from)
    harvested = len(pairs)
    pairs += read_known(known_paths)
    known = Known(pairs)
    notes = [f"known values: {harvested} from env/config files ({dict(stats)}), {len(pairs) - harvested} from "
             f"redaction side files; {len(known.values)} matched, excluded {dict(known.excluded) or 0}"]
    files = list(files_under(paths))
    skip = repeated_chunks(files)
    if skip:
        notes.append(f"{len(skip)} chunk file(s) repeat their whole-session file byte for byte: scanned once there")
    findings = [finding(b, 0, "gitleaks-config-in-bundle", "hard", b) for b in bad]
    idents = identity()
    layer = NameLayer(people_from, [p for p in paths if os.path.isdir(p)], fiction_files=fiction_from) if names else None
    if layer is not None:
        notes.append("names: " + ", ".join(f"{k} {v}" for k, v in layer.counts.items()))
    for path, shown in files:
        if path not in skip:
            scan_file(path, shown, idents, known, findings)
            if layer is not None:
                name_findings(path, shown, layer, findings)
    if layer is not None:
        notes.append(f"names in prose: {layer.hits['found']} found by the heuristic, {layer.hits['allowed']} of them "
                     f"the eval's fiction or on the allowlist")
    scratch = tempfile.mkdtemp(prefix="publish-scan-")
    os.chmod(scratch, 0o700)
    try:
        targets = []
        for p in paths:
            ap = os.path.abspath(p)
            root = ap if os.path.isdir(ap) else os.path.dirname(ap)
            targets.append((ap, lambda f, line, root=root: (os.path.relpath(f, root) if os.path.isabs(f) else f, line)))
        mdir, mapper = decoded_mirror(files, skip, scratch)
        targets.append((mdir, mapper))
        findings += scan_gitleaks(targets, scratch)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    uniq = {}
    for f in findings:
        uniq.setdefault((f["file"], f["line"], f["rule"], f["sha256"]), f)
    findings = sorted(uniq.values(), key=lambda f: (f["class"] != "hard", f["rule"], f["file"], f["line"]))
    # Published test fixtures: a judge suite's own synthetic data, exempt only inside the suite's shipped files and
    # only when the value is on that suite's fixtures list. Each one is listed, for the owner to rule on.
    fixture = {sha(v): k for v, k in spec_fixture_values(fixtures_from).items()}
    exempt = [f for f in findings if SPEC_PATH.search(f["file"]) and f["sha256"] in fixture]
    findings = [f for f in findings if f not in exempt]
    for f in exempt:
        notes.append(f"published test fixture ({fixture[f['sha256']]}): {f['file']}:{f['line']} {f['rule']} (len {f['length']})")
    open_ = [f for f in findings if (f["rule"], f["sha256"]) not in waivers]
    waived = [f for f in findings if (f["rule"], f["sha256"]) in waivers]
    used = {(f["rule"], f["sha256"]) for f in waived}
    unused = len(set(waivers) - used)
    if unused:
        notes.append(f"{unused} waiver(s) matched nothing in this scan")
    return open_, waived, notes


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--env-from", action="append", default=[], metavar="DIR",
                    help="a run's app/, copies/, plant/ or source/: literal values of its env and config files")
    ap.add_argument("--known", action="append", default=[], metavar="FILE_OR_DIR",
                    help="known values, `kind<TAB>value` per line (rendered/known/)")
    ap.add_argument("--people-from", action="append", default=[], metavar="RUN_DIR",
                    help="a run folder: its git histories' and raw transcripts' names, and the projects its metadata names")
    ap.add_argument("--fixtures-from", action="append", default=[], metavar="SPEC_DIR",
                    help="a judge suite: its own test fixtures are exempt where the suite ships (evals/*/spec/)")
    ap.add_argument("--fiction-from", action="append", default=[], metavar="FILE",
                    help="a brief or judge-suite file whose names are the eval's fiction (the bundle's own are read anyway)")
    ap.add_argument("--no-names", action="store_true", help="skip layer 5 (names, projects, handles)")
    ap.add_argument("--waivers", default=DEFAULT_WAIVERS)
    ap.add_argument("--json", help="write the findings here (sha256, first 4 characters and length; never a value)")
    ap.add_argument("--limit", type=int, default=400, help="print at most this many findings")
    a = ap.parse_args(argv)
    try:
        open_, waived, notes = scan(a.paths, a.env_from, a.known, a.waivers, people_from=a.people_from,
                                    fixtures_from=a.fixtures_from, names=not a.no_names, fiction_from=a.fiction_from)
    except RuntimeError as e:
        print(f"publish gate: cannot run: {e}")
        return 2
    for n in notes:
        print("note:", n)
    for f in open_[:a.limit]:
        print(("HARD " if f["class"] == "hard" else "REVIEW ") + describe(f))
    if len(open_) > a.limit:
        print(f"… {len(open_) - a.limit} more")
    by = collections.Counter((f["class"], f["rule"]) for f in open_)
    if a.json:
        with open(a.json, "w") as fh:
            json.dump({"open": open_, "waived": len(waived), "notes": notes}, fh, indent=1)
    summary = ", ".join(f"{c} {r} {n}" for (c, r), n in sorted(by.items())) or "none"
    print(f"publish gate: {len(open_)} open finding(s) [{summary}], {len(waived)} waived: "
          + ("REFUSED" if open_ else "clean"))
    return 1 if open_ else 0


if __name__ == "__main__":
    sys.exit(main())
