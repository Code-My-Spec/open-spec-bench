# Open Spec Bench

Hand a build tool a plain-language brief from a business owner, let it interview, specify and build its own way,
then score the app it made with a journey-based executable specification it never saw.

It measures spec-driven development tools (and anything else that turns words into a running app) on the whole
job: finding out what is wanted, and building it.

## The parts

| Part | File | What it is |
|---|---|---|
| The brief | `specs/base-crm/brief.md` | About 550 words in an owner's voice. No tech words, no field lists. The only thing the tool is given. |
| The owner's answers | `specs/base-crm/answer-key.md`, "Answers the owner has ready" | 23 answers fixed in advance. A question the tool asks gets the matching answer word for word; anything else gets "You decide, keep it simple." The same file has the target journeys, seed data and the owner's settled rulings. |
| The operator protocol | `evals/operator-protocol.md` | The script the operator follows, the same for every tool: the tool's own commands in its own order, no hints, no hand fixes. |
| The judge | `specs/base-crm/judge/` | 10 journeys, 26 stages, in Playwright. Each stage is something a person does, through the real pages in a browser, on data it enters through the app's own forms. Behaviour only: no code review, no rubric, no model grading. |
| The worksheet | `specs/base-crm/judge/worksheet.blank.json`, `worksheet.md` | The brief never says what a button is called. After the build, a separate model that sees only the app's source writes down the app's own words. The judge reads them as variables for finding things on the page. What it asserts does not change. |
| The runner | `scripts/evalrun.py` | Makes a run, records every turn, walks the judge, collects transcripts and cost, redacts, checks. |
| The record | `evals/runs/<run>/` | `run.json` (schema in `evals/SCHEMA.md`), `report.md`, and the redacted transcript under `transcript/`. All 45 runs on record are also in one file, `evals/results.json`. |

Each spec folder also holds `eval.json`, the eval's machine-readable description (briefs, journeys, stages, judge
commits) that the runner reads.

## Results

Every run on record, from `evals/runs/*/run.json` (`python3 scripts/collect.py` rewrites this table).

<!-- results:start -->
| Run | Eval | System | Stack / variant | Status | Stages | Score | Min | Cost $ | Interv. |
|---|---|---|---|---|---|---|---|---|---|
| [2026-12-07-auction-build-codemyspec-loop-phoenix](evals/runs/2026-12-07-auction-build-codemyspec-loop-phoenix/run.json) | auction-build | codemyspec-loop | phoenix the spec from the start | finished | 21/21 |  | 100 | 5.67 |  |
| [2026-12-08-auction-build-codemyspec-loop-ash-attempt1](evals/runs/2026-12-08-auction-build-codemyspec-loop-ash-attempt1/run.json) | auction-build | codemyspec-loop | ash the spec from the start | thrown away and run again | 21/21 |  | 167 | 3.85 | 5 |
| [2026-12-08-auction-build-codemyspec-loop-ash-attempt2](evals/runs/2026-12-08-auction-build-codemyspec-loop-ash-attempt2/run.json) | auction-build | codemyspec-loop | ash the spec from the start | finished | 21/21 |  | 80 | 2.68 | 0 |
| [2026-12-08-auction-build-codemyspec-loop-dioxus](evals/runs/2026-12-08-auction-build-codemyspec-loop-dioxus/run.json) | auction-build | codemyspec-loop | dioxus the spec from the start | finished | 21/21 |  | 214 | 13.24 | 5 |
| [2026-12-08-auction-build-gsd-phoenix](evals/runs/2026-12-08-auction-build-gsd-phoenix/run.json) | auction-build | gsd | phoenix the spec from the start | finished | 21/21 |  | 660.7 | 172.61 | 1 |
| [2026-12-08-auction-build-speckit-phoenix](evals/runs/2026-12-08-auction-build-speckit-phoenix/run.json) | auction-build | speckit | phoenix the spec from the start | finished | 21/21 |  | 15.5 | 2.34 | 0 |
| [2026-12-08-auction-build-speckit-phoenix-blind](evals/runs/2026-12-08-auction-build-speckit-phoenix-blind/run.json) | auction-build | speckit | phoenix the description, then the spec (1 try) | finished | 21/21 | 0/21 | 31.1 | 5.4 | 0 |
| [2026-12-08-auction-build-superpowers-phoenix-blind](evals/runs/2026-12-08-auction-build-superpowers-phoenix-blind/run.json) | auction-build | superpowers | phoenix the description, then the spec (1 try) | finished | 21/21 | 0/21 | 134 | 42.46 | 2 |
| [2026-12-08-auction-build-superpowers-phoenix-run1](evals/runs/2026-12-08-auction-build-superpowers-phoenix-run1/run.json) | auction-build | superpowers | phoenix the spec from the start | finished | 21/21 |  | 17.4 | 3.9 | 0 |
| [2026-12-08-auction-build-superpowers-phoenix-run2](evals/runs/2026-12-08-auction-build-superpowers-phoenix-run2/run.json) | auction-build | superpowers | phoenix the spec from the start | finished | 21/21 |  | 12.6 | 1.52 | 0 |
| [2026-12-08-auction-build-superpowers-phoenix-run3](evals/runs/2026-12-08-auction-build-superpowers-phoenix-run3/run.json) | auction-build | superpowers | phoenix the spec from the start | finished | 21/21 |  | 19 | 3.57 | 0 |
| [2026-12-09-auction-build-codemyspec-factory-ash-run1](evals/runs/2026-12-09-auction-build-codemyspec-factory-ash-run1/run.json) | auction-build | codemyspec-factory | ash the spec from the start | finished | 21/21 |  | 65 | 4.46 |  |
| [2026-12-10-auction-build-speckit-dioxus](evals/runs/2026-12-10-auction-build-speckit-dioxus/run.json) | auction-build | speckit | dioxus the spec from the start | finished | 21/21 |  | 22.4 | 3.29 | 0 |
| [2026-12-10-auction-build-superpowers-dioxus-run1](evals/runs/2026-12-10-auction-build-superpowers-dioxus-run1/run.json) | auction-build | superpowers | dioxus the spec from the start | finished | 21/21 |  | 41.9 | 6.35 | 0 |
| [2026-12-10-auction-build-superpowers-dioxus-run2](evals/runs/2026-12-10-auction-build-superpowers-dioxus-run2/run.json) | auction-build | superpowers | dioxus the spec from the start | finished | 21/21 |  | 20.2 | 2.94 | 0 |
| [2026-12-09-base-crm-codemyspec-factory](evals/runs/2026-12-09-base-crm-codemyspec-factory/run.json) | base-crm | codemyspec-factory | ash brief v1 | finished | 6/26 |  | 46.1 | 4.73 | 0 |
| [2026-12-10-base-crm-bmad-django-brief-v4](evals/runs/2026-12-10-base-crm-bmad-django-brief-v4/run.json) | base-crm | bmad | django brief v4, then the spec (1 try) | finished | 26/26 | 0/26 | 36.3 | 8.05 | 0 |
| [2026-12-10-base-crm-codemyspec-factory-prod](evals/runs/2026-12-10-base-crm-codemyspec-factory-prod/run.json) | base-crm | codemyspec-factory | ash brief v4, then the spec (1 try) | finished | 26/26 | 0/26 | 239 | 12.41 | 5 |
| [2026-12-10-base-crm-codemyspec-factory-prod-run3](evals/runs/2026-12-10-base-crm-codemyspec-factory-prod-run3/run.json) | base-crm | codemyspec-factory | ash brief v4, then the spec (2 tries) | finished | 26/26 | 3/26 | 108 | 7.23 | 3 |
| [2026-12-10-base-crm-speckit-django-brief-v4](evals/runs/2026-12-10-base-crm-speckit-django-brief-v4/run.json) | base-crm | speckit | django brief v4, then the spec (1 try) | finished | 26/26 | 9/26 | 9.5 | 1.44 | 0 |
| [2026-12-12-base-crm-bmad-open-1](evals/runs/2026-12-12-base-crm-bmad-open-1/run.json) | base-crm | bmad | phoenix brief v4, then the spec (1 try) | finished | 26/26 | 10/26 | 49.1 | 9.69 | 0 |
| [2026-12-12-base-crm-bmad-open-2](evals/runs/2026-12-12-base-crm-bmad-open-2/run.json) | base-crm | bmad | django brief v4, then the spec (1 try) | finished | 26/26 | 2/26 | 57.2 | 8.98 | 0 |
| [2026-12-12-base-crm-speckit-ash-pinned-1](evals/runs/2026-12-12-base-crm-speckit-ash-pinned-1/run.json) | base-crm | speckit | ash brief v4, then the spec (1 try) | finished | 26/26 | 11/26 | 38.3 | 4.46 | 0 |
| [2026-12-12-base-crm-speckit-ash-pinned-2](evals/runs/2026-12-12-base-crm-speckit-ash-pinned-2/run.json) | base-crm | speckit | ash brief v4, then the spec (1 try) | finished | 26/26 | 10/26 | 26.4 | 4.6 | 0 |
| [2026-12-12-base-crm-speckit-ash-pinned-3](evals/runs/2026-12-12-base-crm-speckit-ash-pinned-3/run.json) | base-crm | speckit | ash brief v4, then the spec (1 try) | finished | 26/26 | 9/26 | 30.8 | 4.49 | 0 |
| [2026-12-12-base-crm-speckit-django-pinned-1](evals/runs/2026-12-12-base-crm-speckit-django-pinned-1/run.json) | base-crm | speckit | django brief v4, then the spec (1 try) | finished | 26/26 | 9/26 | 22.5 | 2.76 | 0 |
| [2026-12-12-base-crm-speckit-open-1](evals/runs/2026-12-12-base-crm-speckit-open-1/run.json) | base-crm | speckit | django brief v4, then the spec (1 try) | finished | 26/26 | 12/26 | 16.1 | 2.53 | 0 |
| [2026-12-12-base-crm-speckit-open-2](evals/runs/2026-12-12-base-crm-speckit-open-2/run.json) | base-crm | speckit | django brief v4, then the spec (1 try) | finished | 26/26 | 10/26 | 14.3 | 2.09 | 0 |
| [2026-12-12-base-crm-speckit-open-3](evals/runs/2026-12-12-base-crm-speckit-open-3/run.json) | base-crm | speckit | django brief v4, then the spec (1 try) | finished | 26/26 | 7/26 | 16.1 | 2.59 | 0 |
| [2026-12-12-base-crm-superpowers-open-1](evals/runs/2026-12-12-base-crm-superpowers-open-1/run.json) | base-crm | superpowers | rails brief v4, then the spec (1 try) | finished | 26/26 | 7/26 | 25.2 | 3.72 | 0 |
| [2026-12-12-base-crm-superpowers-open-2](evals/runs/2026-12-12-base-crm-superpowers-open-2/run.json) | base-crm | superpowers | rails brief v4, then the spec (1 try) | finished | 26/26 | 7/26 | 18.7 | 3.67 | 0 |
| [2026-12-12-base-crm-superpowers-open-3](evals/runs/2026-12-12-base-crm-superpowers-open-3/run.json) | base-crm | superpowers | django brief v4, then the spec (1 try) | finished | 26/26 | 7/26 | 17.6 | 3.16 | 0 |
| [2026-12-13-base-crm-bmad-open-3](evals/runs/2026-12-13-base-crm-bmad-open-3/run.json) | base-crm | bmad | django brief v4, then the spec (1 try) | finished | 26/26 | 7/26 | 71.4 | 13.62 | 0 |
| [2026-12-13-base-crm-openspec-open-1](evals/runs/2026-12-13-base-crm-openspec-open-1/run.json) | base-crm | openspec | rails brief v4, then the spec (1 try) | finished | 26/26 | 8/26 | 15.8 | 2.11 | 0 |
| [2026-12-13-base-crm-openspec-open-2](evals/runs/2026-12-13-base-crm-openspec-open-2/run.json) | base-crm | openspec | phoenix brief v4, then the spec (1 try) | finished | 26/26 | 12/26 | 23.3 | 3.63 | 0 |
| [2026-12-13-base-crm-openspec-open-3](evals/runs/2026-12-13-base-crm-openspec-open-3/run.json) | base-crm | openspec | django brief v4, then the spec (1 try) | finished | 26/26 | 11/26 | 14.8 | 2.09 | 0 |
| [2026-12-13-base-crm-speckit-phoenix-pinned-1](evals/runs/2026-12-13-base-crm-speckit-phoenix-pinned-1/run.json) | base-crm | speckit | phoenix brief v4, then the spec (1 try) | finished | 26/26 | 11/26 | 43.8 | 4.12 | 0 |
| [2026-12-13-base-crm-speckit-phoenix-pinned-2](evals/runs/2026-12-13-base-crm-speckit-phoenix-pinned-2/run.json) | base-crm | speckit | phoenix brief v4, then the spec (1 try) | finished | 26/26 | 11/26 | 24.5 | 3.93 | 0 |
| [2026-12-13-base-crm-speckit-phoenix-pinned-3](evals/runs/2026-12-13-base-crm-speckit-phoenix-pinned-3/run.json) | base-crm | speckit | phoenix brief v4, then the spec (1 try) | finished | 26/26 | 6/26 | 24.6 | 3.46 | 0 |
| [2026-12-15-base-crm-codemyspec-skills-open-3](evals/runs/2026-12-15-base-crm-codemyspec-skills-open-3/run.json) | base-crm | codemyspec-skills | express brief v4, then the spec (1 try) | finished | 26/26 | 0/26 | 61.9 | 4.1 | 0 |
| [2026-12-15-base-crm-codemyspec-skills-open-4](evals/runs/2026-12-15-base-crm-codemyspec-skills-open-4/run.json) | base-crm | codemyspec-skills | phoenix brief v4, then the spec (1 try) | finished | 26/26 | 7/26 | 34 | 2.63 | 0 |
| [2026-12-15-base-crm-codemyspec-skills-open-5](evals/runs/2026-12-15-base-crm-codemyspec-skills-open-5/run.json) | base-crm | codemyspec-skills | phoenix brief v4, then the spec (1 try) | finished | 26/26 | 13/26 | 30.4 | 2.66 | 0 |
| [2026-12-15-base-crm-codemyspec-skills-open-6](evals/runs/2026-12-15-base-crm-codemyspec-skills-open-6/run.json) | base-crm | codemyspec-skills | phoenix brief v4, then the spec (1 try) | finished | 26/26 | 12/26 | 28.8 | 3.09 | 0 |
| [2026-12-15-base-crm-codemyspec-skills-open-7](evals/runs/2026-12-15-base-crm-codemyspec-skills-open-7/run.json) | base-crm | codemyspec-skills | phoenix brief v4, then the spec (1 try) | finished | 26/26 | 11/26 | 28.7 | 2.71 | 0 |
| [2026-12-15-base-crm-codemyspec-skills-open-8](evals/runs/2026-12-15-base-crm-codemyspec-skills-open-8/run.json) | base-crm | codemyspec-skills | phoenix brief v4, then the spec (1 try) | finished | 26/26 | 10/26 | 30.2 | 2.39 | 0 |
| [2026-12-15-base-crm-codemyspec-skills-open-public-1](evals/runs/2026-12-15-base-crm-codemyspec-skills-open-public-1/run.json) | base-crm | codemyspec-skills | phoenix brief v4, then the spec (1 try) | finished | 26/26 | 10/26 | 40.8 | 2.59 | 0 |

Blank means the run's files do not state it. Score units differ by eval: see `results.csv`.
<!-- results:end -->

## Two legs

1. **Blind.** The tool builds from the brief alone. The judge is walked straight through: a failed stage blocks
   the rest of its journey. The score is stages passed of 26.
2. **Handover.** The tool is given the judge suite. Time and cost to reach 26 of 26 are recorded.

## Running it

You need Python 3, Node, Playwright's Chromium, `gitleaks`, the tool under test, and Claude Code (the runner
drives it headless).

    # the judge's working checkout sits beside this repo, as its own git repo
    git clone <this repo> open-spec-bench
    cp -R open-spec-bench/specs/base-crm/judge base_crm_spec
    (cd base_crm_spec && git init -q && git add -A && git commit -qm judge && npm ci && npx playwright install chromium)

    cd open-spec-bench
    python3 scripts/evalrun.py new base-crm <framework> open --variant <n>   # the tool picks its own stack
    python3 scripts/evalrun.py leg start brief
    # the phase messages and replies of evals/operator-protocol.md, each sent with `evalrun.py turn`
    python3 scripts/evalrun.py leg end --stalled 0
    python3 scripts/evalrun.py stack
    # fill the worksheet: a separate model, given only app/ and worksheet.md, writes the run's worksheet.json
    # (evals/runs/<run>/worksheet.json); every later `judge` hands it to the walk as $WORKSHEET
    # e.g. copy the leg's end (`git -C evals/runs/<run>/app archive blind-build | tar -x -C <dir>/app`), worksheet.md
    # and worksheet.blank.json into an empty folder, and give a fresh model session only that folder
    python3 scripts/evalrun.py judge --alone --spec ../base_crm_spec   # the blind score; one walk at a time
    python3 scripts/evalrun.py handover ../base_crm_spec --commit <judge commit>
    python3 scripts/evalrun.py leg start spec
    # the hand-over message, then replies until the tool says it is done
    python3 scripts/evalrun.py leg end --stalled 0
    python3 scripts/evalrun.py judge --alone
    python3 scripts/evalrun.py collect && python3 scripts/evalrun.py redact && python3 scripts/evalrun.py summarize
    python3 scripts/evalrun.py check

A new run is made under `evals/runs/<run>/`; its app, raw transcripts (`transcripts/`) and working files stay out
of git (`.gitignore`). `evals/operator-protocol.md` has every message, every allowed reply and the order, and is the
authority where this page and it differ. `judge` walks the judge checkout named by `--spec`, and without it
whatever folder named `base_crm_spec` sits beside this repo: give `--spec` whenever that folder may be another
copy of the suite (another version, another test password). After the hand-over, `judge` walks the `spec/` the
app holds and ignores `--spec`. A walk of the stack's own template needs the app's toolchain on the machine
(for Phoenix: Elixir and, if the app uses it, a local Postgres the walk makes its own `spec_walk_<n>` database in). Frameworks the runner knows how to set up are in `FRAMEWORKS` in
`scripts/evalrun.py`; add yours there. The pinned frameworks install under `frameworks/` in this repo
(`$EVALRUN_FRAMEWORKS` overrides). Superpowers is cloned from the URL in `$EVALRUN_SUPERPOWERS_URL` (its GitHub
repository, obra/superpowers); `codemyspec-skills` is read from a `code_my_spec` checkout beside this repo
(`$EVALRUN_CODEMYSPEC_REPO` overrides).

## Rules that keep it fair

- The builder never sees the judge, its words or its stages on the blind leg.
- The operator answers only what the tool asks, only from the ready answers.
- Nobody edits or commits in the app by hand.
- Same model, pinned tool versions, one run at a time on the machine.
- Every run keeps its whole conversation. Transcripts are redacted (`scripts/redact.py`) and nothing is published
  that has not passed the publish gate (`scripts/publish_scan.py`).

## What it does not yet do

- One brief-in app (a small CRM). `specs/auction` is a second app, but spec-in, not brief-in
  (`specs/auction/README.md`).
- The auction judge in this repository cannot be walked as it is: its recorded Square sandbox replies, the replay
  server and recorder that use them, and its two test images are not published (`specs/auction/README.md`).
- Runs on record are three a tool and one walk a run; the spread inside one tool is as wide as the gap between tools.
- The brief, the answers and the judge were written by CodeMySpec, which is also a contestant. The record is
  open so that nobody has to take our word.
- The worksheet is filled by a model. A wrong fill can cost a stage; the filled sheet is kept with each run.
- The judge fixes a few words and choices the brief never states (`specs/base-crm/judge/README.md` lists them).
- The worksheet step is done by hand today, not by the runner.
- The operator on the runs here was an agent following the protocol, not a person.
- The published run records are the exported ones (`run.json`, `report.md`, redacted transcript). The runs' walk
  logs, filled worksheets, raw transcripts and apps are not published, so `scripts/check.py` and
  `scripts/cheat_check.py` cannot be rerun over them, and `scripts/export_site.py` (which reads raw runs and
  `rendered/`) has nothing to export from a fresh clone.
- One full run has been operated from this layout, both legs, every step above, by an agent:
  `evals/runs/2026-12-15-base-crm-codemyspec-skills-open-public-1`. No other framework's set-up has been run here.
- The test password in the base-crm judge, its seeds and answer key, and in the auction judge, is not the one the
  runs on record were walked with: a placeholder of about the same length replaced it here.

## Adding an app

A new app is a folder under `specs/`: a brief, the owner's ready answers, an `eval.json`, and a judge suite of
journeys written from the answers before any run. Contributions of briefs and judges for other kinds of apps are
welcome.

## Licence

Apache 2.0. See `LICENSE`.
