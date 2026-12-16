# Schema: run.json v2, eval.json, and the site bundle

> **In this repository:** run records are at `evals/runs/<run_id>/` (where this page says `runs/<run_id>/`),
> each eval's `eval.json` is at `specs/<app>/eval.json` (`specs/base-crm/`, `specs/auction/` for auction-build),
> and the published records in `evals/runs/` are the site bundle's: `run.json` (the record as exported, its
> `report_md` moved to `report.md` beside it) and `transcript/` (the exported, redacted transcript: `index.json` and
> one `sNN.jsonl` a session; the index's paths are the bundle's, `transcripts/<run_id>/...`, and the chunked copies
> it lists are not kept, as they repeat the whole-session files byte for byte). This page
> also describes the private source repository's tooling; `scripts/migrate_v2.py`, `scripts/upload_site.sh` and
> `scripts/run_readme.py` are not in this repository.

For whoever builds the website against `site/`. Every number has a source,
named in the run's `numbers_from`. `null` means the run's files do not say;
every `null` has an entry in the run's `null_reasons` (two exceptions below).
`scripts/check.py` enforces all of this; `scripts/export_site.py` refuses to
write a bundle until it passes.

The build evals' runs (base-crm, auction-build) are v2. Other runs are still v1
(README) and are not in the bundle. A v2 run with `"publish": false` stays in the
repo, is checked like any other, and is left out of the bundle.

## The bundle (`site/`)

    site/manifest.json
    site/evals.json
    site/evals/<eval>/brief-<version>.md          the brief text only
    site/evals/<eval>/answer-key.md               public evals, only when exported with --with-answer-key
    site/evals/<eval>/journeys/<journey>.yml      public evals: the judge's journey files, copied as they are
    site/evals/<eval>/spec/<path>                 public evals: the judge suite's own files (below)
    site/evals/<eval>/runs/<run_id>/summary.md
    site/evals/<eval>/runs/<run_id>/report.md
    site/transcripts/<run_id>/index.json, <sNN>.jsonl, <sNN>/NNNN.jsonl
    site/.gate-passed                                the sha256 of manifest.json; never uploaded (below)

Everything under `site/` is fetched from a public bucket, so all of it must be
publishable, not only what a page displays. Every `path` in `manifest.json` and
`evals.json` is relative to `site/`, and so is a leg's `input.file` when it
names a brief (`evals/base-crm/brief-v4.md`). eval.json's own `file` fields are
dropped on export. `export_site.py --out DIR` writes the same bundle elsewhere
(a scratch check), and `--hidden EVAL` exports that eval as hidden whatever its
eval.json says.

### The publish gate

Export writes the whole bundle to a staging folder beside `site/` and runs
`scripts/publish_scan.py` over all of it (transcripts, `evals.json`, briefs,
journeys, the suite's files, summaries and reports). Any open finding refuses the
bundle and leaves `site/` exactly as it was; a clean scan writes `.gate-passed`
(the lowercase hex sha256 of `manifest.json`) and then replaces `site/` whole, so
nothing export did not write survives in it. `scripts/upload_site.sh` refuses,
dry run included, unless `.gate-passed` matches `manifest.json`. Its layers:

1. gitleaks over the files and over their decoded strings (no ignore file, no
   allow comments, no config taken from the bundle; a missing gitleaks fails the gate).
2. Built-in rules. Every provider prefix (Square, Stripe, GitHub, AWS, Slack,
   Google, GitLab, npm, Anthropic, OpenAI, Vault, Fly, ...) matches with a tail of 4
   characters or more: secret kinds are hard, id kinds (application ids,
   publishable keys, card nonces, UUIDs, high-entropy tokens, public IPs, phone
   numbers) review. Each line is read as it is, as its decoded JSON strings, and
   with one and two levels of backslash escaping removed. A four-part number after
   a capitalised product name or a `v` (`Rails 8.1.4.1`) is a version, not an
   address, unless that word is an address word (`Server`, `Host`, `to`, ...).
3. The operator's identity (user, name, email, host names), derived at runtime.
4. Known values: literal values from every run's env and config files (`.env*`,
   `*.env`, `envs/`, `config/*.secret*`, `settings.py` SECRET_KEY, `config/*.exs`
   secret_key_base, salts and secret keys; encrypted files such as `*.enc.env`
   skipped, nothing decrypted) and every raw value `scripts/redact.py` replaced
   (`rendered/known/<run_id>.txt`, mode 600, ignored by git). Matched raw,
   JSON-escaped and URL-encoded, and by any 12-character piece of a 16+ character
   secret. Values under 8 characters, a few ordinary words, values already holding
   a redaction, and what a context rule (a keyword before a value) took along that
   is an identifier, path, timestamp, code or prose are not matched, nor an address
   on a test or documentation domain (a fixture) or a credential made only of
   interpolations (`${PGPASSWORD}`); the gate prints how many.

5. Names (written apart from the renderer's name layer; they share only the word
   lists in `scripts/names_data.py` and `scripts/name-allowlist.json`). Known real
   names, hard anywhere in the bundle, whole word, case ignored: `git config
   user.name`, the account's full name (`id -F`), every author and committer in
   each run's `app/`, `copies/*`, `source/*` and `plant/*` git history, names in
   `Co-Authored-By:`/`Signed-off-by:` trailers and account metadata of the raw
   transcripts (`Claude`, bots, the loop's own identity and the generator-snapshot hook's `eval snapshot` are not people), each
   full name and its parts of 3+ letters that are not common words. Other projects
   (`project-name`, hard anywhere, except in a file of the run whose own id names it): folders under a code folder in the raw
   transcripts' paths and the runs' work copies' git remotes, minus each run's own
   app, the eval's own names and the allowlist. In prose only (owner and assistant
   text, prose tool inputs, commit commands, the results of subagents, markdown
   reads and git logs; `.md` files; `evals.json` strings of 3+ words; code spans
   left out): `name-heuristic` (a given name and a surname, an honorific or a
   greeting and a name, a given name's possessive, a given name mid-sentence, a
   firstname.lastname address) unless every part is the eval's fiction (names in
   the bundle's briefs, journeys and the suite's steps, tests, world and fixtures)
   or on the allowlist; `handle` (an `@name` on a line of prose, not a package scope
   or a code attribute). Phones in any form, street addresses and credits an
   agent read in a dependency (`copyright-holder`: the holder in a `Copyright
   (c) <years>`, `©` or `SPDX-FileCopyrightText:` line; `author-credit`:
   `author(s)`/`maintainers`/`contributors` values, `@author`, `Signed-off-by:`-style
   trailers and `Author:`/`Commit:` lines of a git log; `personal-url`: an
   individual's `<handle>.github.io`, `github.com/<handle>`, `gitlab.com`,
   `twitter.com`/`x.com`, `hex.pm/users`, `npmjs.com/~` page, organisations on the
   allowlist kept) are hard in layer 2. All of them print their length only.

Every unwaived finding refuses, review included. The owner's rule: every key,
name and personal item found is redacted before publication, and a waiver by hash
is not a redaction. So `scripts/gate-waivers.json` is empty; an entry
(`{rule, sha256, reason, added}`, the sha256 of the exact value matched; no waiver
by pattern or by file) is only for a match that is not a key, name, id or personal
item at all, and the fix for a scanner false positive is the scanner's rule.
Findings print as file:line, rule, the first 4 characters and the length
(identity, email, home-path and name-layer findings: the length only).
`evalrun.py check` runs the same gate over one run's rendered transcripts.

**Published test fixtures.** A public eval ships its judge suite as it ran
(`evals/<eval>/spec/**`), and the suite's synthetic test data is the test suite
itself: test users' passwords, phones and emails, the payment provider's public
test card nonces. A finding there is exempt only when its value is also on the
fixtures list the gate derives from the suite's own `steps/`, `fixtures/` and
`world.ts` (`--fixtures-from`); each exempt finding is listed (rule, file, line,
length) in the gate's notes for the owner to rule on. The same values anywhere
else (a transcript, a report) are findings: the renderer replaces them there.
`export_site.py --redact-spec-fixtures` replaces them in the copied suite files
with `[fixture]` and adds `evals/<eval>/spec/FIXTURES-REDACTED.md`, saying the
suite is not runnable as published; the exemption is then not passed to the gate.

### Public and hidden evals

An eval's `spec_visibility` (eval.json) decides how much of its judge suite
ships. Both evals are `"public"` now; changing the one word in
`scripts/migrate_v2.py`'s `SPEC_VISIBILITY` and rerunning migrate and export
switches an eval.

| | public | hidden |
|---|---|---|
| journeys | as in eval.json, with `done_when`, plus `format` and `path` to the copied file | `[{id, name, stages: [{id, name}]}]` only (`id` is the journey's slug, `name` its title); no files |
| `judge_assumptions`, `judge_assumptions_from` | kept | dropped |
| answer key | with `--with-answer-key` | never |
| the suite's files | under `evals/<eval>/spec/`, see `spec` below | none |
| run text | the record's own wording | public wording only: `reason_public` and `public` (run.json, below) in place of `reason`, `summary`, `findings`, `caveats`, leg and walk `note`. Where none was written the private text is dropped: `reason` null (the result alone), `findings` and `caveats` `[]`, leg and walk `note` null; `summary` ships as it is, under the guard. None is written yet |
| transcripts | every session | only events before the spec leg: a session wholly inside a spec leg is left out; one crossing into it is cut at its first event at or after the spec leg's start and ends with `{"t", "role": "note", "text": "The rest of this session is withheld: from here the tool was given the hidden spec."}` |

For a hidden eval export builds a guard from the private suite on disk
(`scripts/spec_words.py`): the phrases its journeys' `done_when` lines expect the
app to show, and every string literal of its `tests/`, `steps/` and `world.ts`
of 3 or more words or distinctive (a digit, `@`, `$`, `&`, a capitalised word
after the first); regexes with alternatives (lenient matchers of generic words)
are skipped, and so is anything in the published briefs or in journey and stage
names and ids. The list lives in memory only. Export refuses the whole bundle,
naming the field or file and at most the first 12 characters of the match, if
any string of that eval's record, its runs or its files holds one (case
ignored), or any of its runs' published transcript events holds one of 4 or
more words (shorter hits in transcripts are printed for review). A hidden eval
whose suite is not on disk is refused.

`spec` in a public eval gains `commit` (the suite's HEAD, short), `files` (the
bundle paths copied: the suite's tracked `journeys/`, `tests/`, `steps/`,
`square/` files and its top-level files) and `withheld` (`[{path, why}]`): a
file is held back, never edited, when it matches a secret shape (redact_check.py's
hard patterns and the operator's identity, plus payment-sandbox ids: application
ids, access tokens, card fingerprints, card nonces and cards on file, order,
location, customer, merchant and payment ids, webhook signatures) or names a
repo-local path.

### Transcripts

`scripts/redact.py evals/runs/<run_id> [evals/runs/<run_id> ...]` renders runs' sessions into
`rendered/transcripts/<run_id>/` (private, ignored by git: nothing unfiltered is
written under `site/`). Besides secrets and the operator's identity it replaces:
Claude tool-use ids, session and agent UUIDs, LiveView DOM ids and `interview-<id>`
working-copy names with per-session aliases (`[id-3]`); card-on-file ids, card
nonces and the judge suites' test users' passwords with `[secret]`; phones in any
form (`[phone]`); street addresses (`[address]`); known real names (`[name]`,
harvested as layer 5 above, independently); other projects (`[project]`); and in
prose, names a heuristic finds that are not the eval's fiction or on
`scripts/name-allowlist.json` (`[name]`, then again wherever else they appear in
the run) and `@handle` mentions of people (`[handle]`); copyright holders, author
metadata and trailer names (`[name]`, the words and years kept; Claude on its
attribution line kept) and individuals' profile and `github.io` URLs (`[handle]`).
It writes the real-names list (known names and their parts, and the people
credited in what the runs read) to `rendered/known/names.txt` (mode 600, one per
line) for an independent name scanner; the gate's known-value layer skips it. `export_site.py` puts each
run's report, summary and record text, and each eval's own text (not its briefs,
journeys or suite), through the same layer with one alias table per run. Its index also records each session's `start` and `end`
(UTC) and its own `redactions`. A value it replaces in one place (a token, a
payment id, a password after its keyword, a working-copy id as `[id]`, a URL's query value) is replaced wherever
else it appears in the run, and so is a value any other run's side file holds (`known_value` in the counts; fixture
addresses and interpolation-only credentials are not), and every raw value replaced goes to the
private side file `rendered/known/<run_id>.txt` the publish gate reads. Export copies each run into
`site/transcripts/<run_id>/` (replacing `site/transcripts/` each time), filtered
for a hidden eval, runs `scripts/redact_check.py` on the copy and refuses the
bundle if it fails. The published `index.json`:

    {"run", "sessions": [{session, label, date, turns, events, bytes, chunks, whole, leg | legs, leg_starts?, parent?}],
     "stats": {sessions, chunks, rendered_bytes, cut, redactions},
     "withheld": {sessions, reason}}            (hidden evals only)

`leg` is `"<name> <try>"` of the leg whose window the session falls in (null when
it falls in none, e.g. a thrown-away attempt before the counted one); a session
spanning more than one leg has `legs` instead, so the viewer can mark the
hand-over, and `leg_starts`: `[{leg, event, t}]`, one per leg in `legs`, where
`event` is the zero-based index, in the session's whole file (`<sNN>.jsonl`), of
the first event at or after that leg's start (0 for a leg that began before the
session), and `t` is that event's `t`. Chunks are at most 1 MB. `withheld.sessions` counts sessions left out
whole. A run with nothing publishable has `transcripts.index` null, `redacted`
false, and a bundle-only `null_reasons["transcripts.index"]` ("the tool had the
hidden spec for the whole run").

Nothing exported names a repo-local path: export refuses the bundle if any
string in `evals.json`, or any exported file other than the opt-in answer key,
contains `brief-and-answer-key`, `transcripts/`, or a home-folder or mounted-volume path,
except a run's `transcripts.index` (`transcripts/<run_id>/index.json`).

### manifest.json

| field | type | meaning |
|---|---|---|
| `schema` | int, `1` | the manifest's own version (run.json's `schema` is 2, separately) |
| `generated_at` | ISO time string, UTC | when the bundle was built: `--now` if given, else the newest modification time of the files it was built from (run.json, summary.md, report.md, eval.json, briefs, journeys). `migrate_v2.py` rewrites a file only when its text changes, so a rerun with unchanged inputs gives the same `generated_at`; `evals.json` never holds the time, so its `sha256` is the same on every rerun with unchanged inputs |
| `evals.path` | string | `"evals-<first 12 hex of its sha256>.json"`: the name `upload_site.sh` copies `evals.json` to, so it changes with the content |
| `evals.sha256` | string | lowercase hex SHA-256 of the exact bytes of `evals.json` |
| `counts.evals`, `counts.runs` | int | how many of each are in `evals.json` |

### evals.json

    {"evals": [<eval>, ...], "runs": [<run>, ...]}

Runs are a flat list; `run.eval` names its eval. Only build evals
(`kind: "build"`), only runs that pass `check.py`, and only runs whose
`publish` is not false are in it; export prints each run it leaves out. Export also
refuses the whole bundle if any of these fail: every `eval` and `run_id`
matches `^[a-z0-9]+(-[a-z0-9]+)*$`; every eval has `title`; `run_id` is
unique; every run's `eval` is in `evals`; every run has `run_id`, `eval`,
`framework_name`, `language`, `stack`, `status`, `date`, `last_changed`;
`date` and `last_changed` are `YYYY-MM-DD`; `status` is one of `passed`,
`failed`, `partial`, `thrown-away`.

An **eval** in the bundle is its `eval.json` (below) with these changes:

- `briefs`: `[{version, words, changed, text, path}]`. `text` is the brief
  alone, never the answer key; `text` and `path` are `null` for a version
  whose text was not kept.
- `journeys`: public, as in eval.json plus `format: "yaml"` and `path` to the
  copied file, `file` dropped; hidden, `[{id, name, stages: [{id, name}]}]`.
- `spec`: public, plus `commit`, `files` and `withheld` (above).
- `judge_assumptions`, `judge_assumptions_from`: dropped for a hidden eval.
- `answer_key`: absent, unless a public eval is exported with
  `--with-answer-key`, then `{path, text}`.

A **run** in the bundle is its `run.json` v2 (below) with these added or changed:

| field | type | meaning |
|---|---|---|
| `summary_md` | string | the run's longer write-up, as Markdown, or `""` when it has none. It never repeats `summary`, the legs, `findings` or `caveats`: the page renders those from the record |
| `report_md` | string | the run's `report.md`, as Markdown |
| `paths.summary`, `paths.report` | string | the same two files in the bundle |
| `history` | list | one entry per judge walk of any leg, by date: `{date, leg, judge_commit, what_changed, straight_before, straight_after}`. `leg` is `"<name> <try>"`. `what_changed` is "first walk" or the judge commit's subject; a walk that does not count says so. `straight_before` is the leg's previous counted straight score (`null` on its first walk) |
| `last_changed` | `YYYY-MM-DD` | the latest of `date` and every walk's date: when the run's numbers last moved |
| `app` | object | `{repo}` only; the repo-relative `app.path` is dropped |
| `legs[]` | | without `window`; `stage_results[]` without `reason_public`; no top-level `public`. For a hidden eval the text fields carry the public wording or are dropped (above) |
| `transcripts` | object | `redacted` true, `index` `transcripts/<run_id>/index.json` and `redactions` (the published sessions' count) when the run's copy passed `redact_check.py`; else false, null, null |

## eval.json (`specs/<app>/eval.json`)

Written by `scripts/migrate_v2.py` for base-crm and auction-build.

| field | type | meaning, source |
|---|---|---|
| `eval` | slug | folder name |
| `title`, `purpose` | string | one line each |
| `kind` | `"build"` | a build-a-whole-app eval (only these are exported) |
| `spec_visibility` | `"hidden"` or `"public"` | how much of the judge suite the bundle carries (above); set in `scripts/migrate_v2.py`'s `SPEC_VISIBILITY` |
| `note` | string | optional: what the reader must know about the eval's inputs (auction-build: no owner's brief exists yet) |
| `briefs` | list | `{version, file, words, changed}`: every version of the owner's brief, oldest first. `file` is null when the text was not kept (v2, v3). `words` is a whitespace word count of the brief text. `changed` is what that version added, from the answer key's "What the interviews taught us". auction-build has one entry, version `description`: the plain description its blind runs were given before the spec |
| `briefs_from` | string | where `changed` comes from |
| `answer_key` | object | `{file, sections}`: the hidden answer key, never exported without the flag. Absent when the eval has none (auction-build) |
| `spec` | object | the judge repo: `repo` name, `commits` `[{commit, date, what}]` from its git log (the commits runs were judged at, oldest first, then any later commit that changes no test, its `what` saying so, e.g. "README only, no test change"; no walk is at one), `note`. The published copy of a public suite is taken at the repo's head (`spec.commit` in the bundle), while walks keep their judging commits |
| `journeys` | list | from the judge's `journeys/*.yml`, in the judge README's order: `{slug, title, starts_on, file, stages: [{id, name, done_when}]}`. `done_when` is the stage's one-line description |
| `stages_total` | int | 26 for base-crm, 21 for auction-build |
| `judge` | string | how a run is judged: straight and alone, hidden then handed over |
| `variants` | list | `{name, legs, description}`: base-crm `brief-only`, `brief-then-spec`; auction-build `spec-from-start`, `description-then-spec` |
| `judge_assumptions` | list of strings | base-crm only: the words the judge fixes that the brief does not state, from the judge README |
| `judge_assumptions_from` | string | that section's name |

## run.json v2 (`evals/runs/<run_id>/run.json`)

Written by `scripts/migrate_v2.py` for the runs it backfilled; the v1 record it replaced is kept as
`run.v1.json` beside it, byte for byte. A new run's record is written directly by `scripts/evalrun.py`
(no `run.v1.json`, and `migrate_v2.py` never touches it); its working state (each operator message with
its kind and time, the legs' commits, the hand-over) is in `evalrun.json` beside it. Both are checked and
exported alike. While evalrun.py is still filling a record, a field it cannot know yet is null with the
reason `"not yet run"`.

### Top level

| field | type | meaning, source |
|---|---|---|
| `schema` | `2` | |
| `eval` | slug | the eval folder |
| `eval_version.brief` | string or null | the version of eval.json's `briefs` handed in: `"v1"`..`"v4"` for base-crm, `"description"` for an auction blind run; null when the spec was the input from the start |
| `eval_version.spec` | string | `<spec repo>@<commit>` (`base_crm_spec`, `auction_spec`): the judge commit of the last counted walk of the last counted leg, or of its input when it was never walked |
| `run_id` | slug | the run folder's name |
| `date` | `YYYY-MM-DD` | the day the run started (local US Eastern, as the folder names it) |
| `framework` | object | `{name, version, line}`. `name`: `speckit`, `bmad`, `codemyspec`, ... `version`: the tool's release, or null. `line`: `"loop"` or `"factory"` for CodeMySpec, else null |
| `framework_name` | string | a flat copy of `framework.name` for filtering (check.py requires them equal) |
| `language` | `"python"`, `"elixir"`, `"rust"`, `"ruby"` | |
| `stack` | string | `django`, `ash`, `phoenix`, `rails`, `dioxus`, ... A run made with stack `open` (the tool chooses; the run id keeps `open`) has it null until `evalrun.py stack` reads it from the app, with `language` and `database` |
| `database` | string | `sqlite`, `postgres`, ... |
| `stack_chosen_by` | `"tool"`, `"operator"`, `"scaffold"` | who picked the stack: the tool from an empty repo, the operator by naming it, or a starting scaffold |
| `models` | list of strings | every model in the transcripts |
| `harness` | `"claude-code headless"`, `"codemyspec loop"`, `"codemyspec plant"` | what drove the tool's sessions |
| `operator` | `"person"`, `"agent"` or null | who played the owner and typed the messages |
| `web_access` | bool | true when any session of the run called WebFetch or WebSearch, opened a non-local address in a browser tool, or ran a shell command fetching a non-local URL (curl, wget, `gh api`, `gh repo clone`, git clone/fetch/pull of a URL); false when no such call exists (`scripts/cheat_check.py`'s `web()`). For the whole run, not per leg |
| `network_installs` | bool | a package install over the network (npm, npx, pnpm, yarn, pip, uv, `mix deps.get`, cargo add/install, bundle, gem, brew); not counted as web access |
| `attempt` | int | which whole-run attempt this is within its `config` (earlier attempts thrown away or repeated) |
| `config` | string or absent | Optional: the named configuration of the tool the run used, when one tool is run in several (e.g. `line`, `flow`, `lean`, `adversarial station`). `attempt` counts within it. Absent on runs of a tool with one configuration |
| `legs` | list | below |
| `totals` | object | below |
| `status` | `"passed"`, `"failed"`, `"partial"`, `"thrown-away"` | whether the run finished as its protocol says. The judge's score is in the legs, not here. `thrown-away`: finished, then discarded by the operator and run again |
| `publish` | bool | default true. False when the run's core numbers (stages passed, wall minutes, tokens or cost, owner messages) cannot be recovered from its transcripts, logs, app history or plant records: the record stays in the repo and is left out of the site bundle |
| `publish_reason` | string | present only when `publish` is false: what could not be recovered and why |
| `summary` | string | 2 to 4 plain sentences |
| `public` | object, optional | public wording a hidden eval exports in place of the private text: `{summary, findings, caveats, leg_notes, walk_notes}`, each optional; `findings` and `caveats` one entry per private entry, `leg_notes` one per leg, `walk_notes` one list per leg with one entry per walk. Says what the app did and the kind of miss, never the judge's expected words. None is written yet |
| `findings` | list of strings | what the run showed, including defects the judge or the tool's own tests missed |
| `caveats` | list of strings | operator departures, judge changes, estimates, one-run warnings, what counts in totals |
| `transcripts` | object | `{sessions, raw_kept, redacted, index}`. `sessions`: top-level session files (report.py). `raw_kept`: the raw transcripts are on disk (never in git). `redacted`, `index`: null in run.json (no `null_reasons` entry needed); export fills them in the bundle: `redacted` true and `index` `transcripts/<run_id>/index.json` (relative to `site/`) when `rendered/transcripts/<run_id>/index.json` exists (scripts/redact.py) and `redact_check.py` passes on the copy export makes of it, else false and null. Export also adds `redactions`: the number of redactions made (null when not redacted) |
| `app` | object | `{path, repo}`: `path` repo-relative (on disk, not in git; for a run whose app folder was reused, the archive holding its repository bundle); `repo` a public URL or null |
| `numbers_from` | object | group of numbers -> the file or script it came from |
| `null_reasons` | object | path -> why it is null, e.g. `"legs[0].stages.alone": "..."` |

### A leg (`legs[]`)

A leg is one stretch of work on one input. `brief`: the tool is handed the
owner's brief and builds blind. `spec`: the tool is handed the judge suite and
works until it passes. A leg run again gets a new entry with `try` 2.

| field | type | meaning, source |
|---|---|---|
| `name` | `"brief"` or `"spec"` | a leg built from a plain description (auction blind runs) is a `brief` leg with `input.kind` `description` |
| `try` | int | 1, or more when the same leg was run again |
| `window` | object | `{since, until}`: UTC times bounding the leg's records, as `report.py --since/--until` takes them (each null when open: from the run's first record, or to its last). Not exported |
| `cheat_check` | object | only on a leg whose `input.kind` is not `spec`: `{clean, hits, review, checked, accepted_reason?}` from `scripts/cheat_check.py` over the raw sessions in the leg's window. A hit `{kind, where}` (`where`: `sNN line N (role)`) is a reference to the spec before it was handed over: `spec_name` (`base_crm_spec`, `auction_spec`, `auction-spec`), `spec_path` (`spec/tests`, a `.spec.ts` under a spec folder), `site_url` (`evals/<eval>`), `evals_repo` (`codemyspec-evals`), or `expected_words` (a 6-or-more-word expected phrase of the suite in a tool result, fetched page or message to the tool). The same phrase in the tool's own output is listed under `review`, not counted as a hit. `checked`: the day this result was first seen (kept while it does not change). `accepted_reason`: set by hand in migrate's facts (`cheat_accepted`) when a hit is explained |
| `input` | object | `{kind, file, words}`. `kind`: `brief`, `description` or `spec`. `file`: the brief's or description's path in the site bundle (`evals/base-crm/brief-v4.md`, `evals/auction-build/brief-description.md`), or `<spec repo>@<commit>` (a spec). `words`: the brief's word count; null for a spec |
| `from`, `to` | string | the app's commit or tag the leg started from and ended at |
| `stages` | object | `{straight, alone, alone_from, total}`. `straight` and `total`: the last walk in `walks` (always counted). `alone`: the most recent counted walk that has an alone count, which may be older than the last walk when a later re-walk was straight only; `alone_from` is that walk's `judge_commit`. Both null, with a reason, when no counted walk was walked alone. A leg with no walk at all (a run that never ended) has `walks: []` and `straight`, `alone`, `alone_from` null, each with a reason |
| `stages.seeded` | int or absent | Optional third count, base-crm only so far: stages passed when each stage starts from the judge's own seed loaded straight into the app's database (`SEED=db` in the judge suite), so one control the judge cannot work costs one stage, not a journey. Always shown beside `straight`, never in its place. Absent on legs never walked this way |
| `seeded_walk` | object or absent | Present with `stages.seeded`: `{judge_commit, adapter, adapter_by, skipped: [..], stored_beyond_pages: [..], results}`. `adapter` is the run-relative path of the per-app loader (`db-seed/seed.exs`), `adapter_by` is who wrote it (the judge, never the tool under test), `skipped` lists seed fields the app's schema could not hold, `stored_beyond_pages` lists values the adapter stored that the app's own pages never ask for (they make some checks easier than in real use), `results` is the run-relative path of the per-stage result file |
| `walks` | list | every judge walk of this leg, oldest first: `{judge_commit, date, straight, alone, total, by, counted, note}`. `straight`: stages passed walking each journey in order, a failure blocking the rest of its journey. `alone`: stages passed each walked on its own after the seed (null when not walked alone; auction runs were never walked alone). `by`: who walked it. `counted`: false for a walk that is not the spec (e.g. a hand workaround); the last walk is always counted |
| `stage_results` | list | one per judge stage (`total` of them): `{journey, stage, result, reason}`. `result`: `pass`, `fail`, `blocked` (behind a failed stage of its journey in the straight run) or `not_run` (no walk evidences it; then `stages.straight` is null and nothing passes). The straight run of the last walk; its passes equal `stages.straight`. `reason` is the judge's words for the difference, null for a pass; optional `reason_public` is the same in public wording, for a hidden eval. When a re-walk kept the score but its per-stage list was not kept, the list is from the earlier walk, and `caveats` says so |
| `wall_minutes` | number | first input to the leg's end (last merge or green CI, or the tool's last turn) |
| `stalled_minutes` | number or null | minutes lost to faults outside the work |
| `stall_reasons` | list of strings | what those were |
| `usage` | list | per model: `{model, input, output, cache_read, cache_write, cost_usd}`. Tokens from the transcripts by `scripts/report.py` in the leg's time window, each message once. `cost_usd` here is always list price from those tokens (cache writes 1.25x input for 5 min, 2x for 1 h) |
| `cost_usd` | number | the leg's cost, by `cost_basis` |
| `cost_basis` | string | `tool_reported`: the tool's own `total_cost_usd`, differenced per leg (kept even where the transcripts add up to less, e.g. when a headless turn lost a background agent's session; `caveats` gives the transcripts' sum). `list_price_from_tokens`: tokens at list price. `list_price_estimate_subscription`: the same, for a run on a subscription, so nothing was billed per token |
| `owner_messages` | int | messages the operator typed as the owner (answers, approvals and hand-overs included) |
| `questions_asked` | int | questions the tool put to the owner; for the CodeMySpec line, interview rounds (each round is one summary question) |
| `approvals` | int | approvals the owner gave (demos, epics) |
| `interventions` | int | times the operator stepped in beyond the protocol |
| `hand_steps` | int | of those, steps the operator did by hand that the tool should have done |
| `code_lines_added`, `code_lines_removed`, `files_changed` | int | the leg's diff (`from`..`to`, or as the run's report states it). For a run collected by `evalrun.py collect`, by the code-lines rule: `code_lines_added` is `code_lines.app + code_lines.tests`, the other two the counted files' diff |
| `code_lines` | object, optional | `{app, tests, generated, generators, rule}`: hand-written lines the leg added, app code and tests, by `scripts/code_lines.py` (`rule`: `code-lines-1`, written out in `evals/operator-protocol.md`, "Code lines"); `generated`: lines generator commands wrote, not counted; `generators`: how many generator snapshots (`generators.tsv`) the leg had. Absent on runs recorded before the rule |
| `own_tests` | int | tests the tool's own suite holds at the leg's end |
| `own_doc_lines` | int | lines of documents the tool wrote (specs, PRDs, story files) |
| `counts_in_totals` | bool | whether `totals` adds this leg |
| `note` | string | what happened, in the run's own words |

### totals

| field | type | meaning |
|---|---|---|
| `legs` | list of int | indexes of the legs added up: exactly those with `counts_in_totals` |
| `wall_minutes`, `cost_usd`, `owner_messages` | number | sums over those legs (null if any is null) |
| `tokens` | object | `{input, output, cache_read, cache_write}`: sums of those legs' `usage` |

### Enum values and their labels

Fixed lists. `scripts/labels.py` holds them; `check.py` refuses any other value, and
generated Markdown tables (the README table) print the label, not the value.

`status`:

| value | label |
|---|---|
| `passed` | finished |
| `failed` | failed |
| `partial` | partly done |
| `thrown-away` | thrown away and run again |

`stack_chosen_by`:

| value | label |
|---|---|
| `tool` | the tool chose |
| `operator` | the operator named it |
| `scaffold` | a starting scaffold |

`harness`:

| value | label |
|---|---|
| `claude-code headless` | Claude Code, headless |
| `codemyspec loop` | CodeMySpec loop |
| `codemyspec plant` | CodeMySpec plant |

`legs[].input.kind`:

| value | label |
|---|---|
| `brief` | the owner's brief |
| `description` | a plain description |
| `spec` | the judge's spec |

`legs[].cost_basis`:

| value | label |
|---|---|
| `tool_reported` | reported by the tool |
| `list_price_from_tokens` | tokens at list price |
| `list_price_estimate_subscription` | list-price estimate (subscription) |

`stage_results[].result`:

| value | label |
|---|---|
| `pass` | pass |
| `fail` | fail |
| `blocked` | blocked by an earlier failure |
| `not_run` | not walked |

### What check.py verifies

Required fields present at every level; enums valid; `eval` and `run_id`
match `^[a-z0-9]+(-[a-z0-9]+)*$` and `run_id` is the folder name;
`framework_name == framework.name`; every null has a `null_reasons` entry
(except `transcripts.redacted`, `transcripts.index`, and a passing stage's
`reason`) and every `null_reasons` entry names a null; `totals` equal the sums
of the legs they name; each leg's `stage_results` has `stages.total` entries
with `stages.straight` passes (none when `straight` is null); each leg's last
walk is counted, and `stages.straight` and `stages.total` equal it;
`stages.alone` and `stages.alone_from` equal the latest counted walk with a
non-null alone count, or are null (with a reason) when there is none; a leg
with no walks has `straight`, `alone` and `alone_from` null; `publish` is true
or false, with a `publish_reason` exactly when false; `summary.md`,
`report.md` and `run.json` exist; every labelled enum value is in the list below;
`web_access` and `network_installs` are true or false; every leg has `window`
(its nulls need no reason); every leg whose input is not the spec has a
`cheat_check` equal to a fresh run of `scripts/cheat_check.py`, and it is clean
or has an `accepted_reason` (a brief leg that saw the spec fails the run);
`public` and `reason_public`, where given, have the shape above; every build
eval's `spec_visibility` is `hidden` or `public`; no null's reason is exactly `"not yet run"` (a run
`evalrun.py` is still filling is incomplete; export leaves it out). It prints the runs that are not published.

### Files per run

- `run.json`: this record. `run.v1.json`: the record before migration.
- `summary.md`: the run's longer write-up only (generated). When the run has
  nothing longer than `summary`, it is one line saying so, and the bundle's
  `summary_md` is `""`.
- `report.md`: `scripts/report.py` over the whole run, then once per leg in
  its time window (generated). Paths on disk are stripped: sessions are named
  by their folder label, never by where the transcripts live. A report written by hand or by `run_report.py`
  before migration is kept as `run-report.md`.
- `README.md`: the run's report (generated by `scripts/run_readme.py` from this record and the eval's
  `eval.json` only; every figure is the record's, a null is "not recorded" with its `null_reasons` entry; the
  record's text goes through export's own redactor, `export_site.publication`). Not exported.
- `transcript/`: the run's scrubbed transcript, the same files as `rendered/transcripts/<run_id>/`
  (`index.json`, `<sNN>.jsonl`, `<sNN>/NNNN.jsonl`), in git. `scripts/transcripts_in.py` copies it only after
  `redact_check.py` and `publish_scan.py` (no waivers) find nothing in it. Export still copies from `rendered/`.
