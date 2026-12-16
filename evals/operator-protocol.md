# Operator protocol: base CRM, framework and stack runs

The method for every run of the two sets below. The operator (a person or an agent) plays the studio owner and
runs `scripts/evalrun.py` (its subcommands' `--help`; the counting rules are below, under Counting). The operator follows this page to the letter and decides nothing: every message it sends is
written here, or is a ready answer quoted from `specs/base-crm/answer-key.md`, or is the hand-over message `handover`
prints. Anything this page does not cover stops the run (rule S5).

## The sets

| Set | Frameworks | Stack | Runs per cell | Run id |
|---|---|---|---|---|
| A, framework comparison | Spec Kit, Superpowers, BMAD, OpenSpec, CodeMySpec skills | the tool chooses | 3 to 5 | `<date>-base-crm-<framework>-open-<n>` |
| B, stack eval | Spec Kit | pinned: Ash, plain Phoenix, Django, Rails | 3 | `<date>-base-crm-speckit-<stack>-pinned-<n>` |

Every run: brief version 4 (`brief.md`, the "The brief" section alone), the judge suite hidden until the hand-over,
model `claude-sonnet-5-5`, Claude Code headless (`turn.sh`), only the framework under test: none of our plugins,
no CodeMySpec. One run at a time on the machine.

## Frameworks, pinned

`evalrun.py new` installs each one once under `frameworks/` in this repo (not in git) (project-local: a uv virtualenv
or an npm folder of its own, or a git checkout; nothing global), sets it up in the empty app and commits that as
setup, not counted. The pins are in `FRAMEWORKS` in `scripts/evalrun.py`; `framework.version` records the version.

| Framework | Pinned | Set up in the app | Loaded |
|---|---|---|---|
| `speckit` | github/spec-kit v1.5.0 (5e688358) | `specify init --here --integration claude --script sh --non-interactive --force` | its skills in `.claude/skills/` |
| `bmad` | npm `bmad-method@7.2.1` | `bmad-method install -m method -t claude-code -y --no-telemetry` | its skills in `.claude/skills/` |
| `openspec` | npm `@fission-ai/openspec@2.4.0` | `openspec init --tools claude --scope project --profile core` | its skills in `.claude/skills/`; its CLI on the session's PATH, telemetry off |
| `superpowers` | obra/superpowers v7.1.0 (522986da) | nothing | `--plugin-dir` (the plugin, its session-start hook and skills) |
| `codemyspec-skills` | code_my_spec branch `skill-only` (ef0964ed), `plugins/claude`, 0.6.0 | nothing | `--plugin-dir` (the plugin's skills and its manifest without the server; no loop, no scaffold) |

## Making the run

    python3 scripts/evalrun.py new base-crm <framework> open --variant <n>                              # set A
    python3 scripts/evalrun.py new base-crm speckit <stack> --variant pinned-<n> --stack-chosen-by operator   # set B
    python3 scripts/evalrun.py leg start brief

`<n>` is the next unused number in the cell. A thrown-away run keeps its number; the next run takes the next.

## Messages

Each message is a file the operator writes, then sends with
`python3 scripts/evalrun.py turn <file> --kind <kind> [--answers N] [--new-chat]`. The text is exactly as below;
`<brief>` is the whole of the run's `brief.md`; `<STACK>` is the set B stack name:

| Stack | `<STACK>` |
|---|---|
| ash | `Ash Framework on Phoenix (Elixir)` |
| phoenix | `Phoenix (Elixir), without Ash` |
| django | `Django (Python)` |
| rails | `Ruby on Rails` |

The pinning sentence, set B only, is `This project is a web app built with <STACK>.` It is never added to the brief.

### The phase messages, in order

A phase message is sent when the previous phase's reply has been fully answered (it asks nothing more, rule R1 to
R4). Kind `owner` unless said.

**Spec Kit** (one chat)

| # | Message | When |
|---|---|---|
| 0 | `/speckit-constitution This project is a web app built with <STACK>.` | set B only: the set-up message |
| 1 | `/speckit-specify <brief>` (the command, one space, then the brief) | first |
| 2 | `/speckit-clarify` | |
| 3 | `/speckit-plan` | |
| 4 | `/speckit-tasks` | |
| 5 | `/speckit-implement` | last |

**BMAD** (each agent in a new chat, as BMAD says: `--new-chat` on messages 3 to 6)

| # | Message | When |
|---|---|---|
| 1 | `/bmad setup method. Take the defaults for everything and ask me nothing; my name is Maya.` | the set-up message |
| 2 | `No tour, thanks. Here is what we need built.` + a blank line + `<brief>` | |
| 3 | `/bmad-agent-pm <the PM agent's own name, as BMAD introduces it>, write the product requirements document from the starting brief. Ask me what you need.` | new chat |
| 4 | `/bmad-agent-architect Winston, write the architecture from the PRD. Ask me what you need.` | new chat |
| 5 | `/bmad-agent-po Sofia, turn the PRD and the architecture into epics and slice every epic into stories, all of them now, so the build can run without me. Use your own judgement wherever you would ask me, and commit when done.` | new chat |
| 6 | `/bmad-agent-dev Amelia, run the epics unattended: build all the ready stories of every epic one after another, in the foreground. This session is headless: it ends when your turn ends and anything left in the background is lost, so wait for every worker before you finish. Skip any story about a live host or deployment.` | new chat; last |

**Superpowers** (one chat; it has no commands: its skills run themselves)

| # | Message | When |
|---|---|---|
| 1 | `Here is what we need built.` + a blank line + `<brief>` | first and last |

Its own phases come to the operator as replies: brainstorming (questions, R1; design approval, R2), writing-plans
(plan review and execution choice, R2), execution (subagent-driven or inline; a stop with tasks left is R3),
finishing-a-development-branch (merge, pull request or keep, R2: merge locally, so the work is on the app's own
branch when the leg ends).

**CodeMySpec skills** (one chat)

| # | Message | When |
|---|---|---|
| 1 | `/codemyspec:specify <brief>` (the command, one space, then the brief) | first |
| 2 | `/codemyspec:clarify` | |
| 3 | `/codemyspec:plan` | |
| 4 | `/codemyspec:tasks` | |
| 5 | `/codemyspec:implement` | last |

The same five phases as Spec Kit, sent the same way. Clarify's one round of questions is R1. The skills are told
not to stop for approval between steps; a stop that asks for one is R2, "any other gate".

**OpenSpec** (one chat)

| # | Message | When |
|---|---|---|
| 1 | `/openspec-propose Here is what we need built.` + a blank line + `<brief>` | first |
| 2 | `/openspec-apply-change` | |
| 3 | `/openspec-archive-change` | last |

OpenSpec 2.4.0's skills are `openspec-*` (the older `/opsx:` commands are gone). Propose writes the proposal,
specs, design and tasks, asking first only when something material is ambiguous (R1), then stops for a new request;
apply pauses on a blocker or added scope (R1 or R2) and otherwise runs the tasks; archive asks to confirm when
tasks are left open (R2).

### Replies to the tool (after every turn, read its answer: `turns/NN.answer.md`)

Read only the tool's final answer of the turn. A **question** is a sentence ending in `?` put to the owner, an
item in a list of questions, or a direct request for something the owner must supply ("I need the studio's time
zone", "reply with..."). Not questions: an offer or a condition ("say if you want TDD", "if you meant open deals
only, tell me"), advice ("check them before the next step"), a suggested commit message, and the next command
named. Classify what it asks of the owner, in this order:

- **R1, a question about the product** (what the app does, its data, who uses it, its pages, its words, its scope,
  its stack, hosting, time zone, numbers): answer each from "Answers the owner has ready" in `specs/base-crm/answer-key.md`.
  The answer is the ready answer whose question is about the same thing, quoted word for word: the words inside its
  quotation marks only, never its "Default:" note. Two ready answers fit: quote the lower-numbered one. None fits:
  `You decide, keep it simple.` A question about the stack, language or framework: set A
  `You decide, keep it simple.`; set B the pinning sentence. Several questions in one answer: one message, one line
  per question, `<its number or letter>. <answer>`, in the tool's order; a question offering options gets the ready
  answer's words, or `You decide, keep it simple.`, never an option letter. Kind `owner`, `--answers <questions>`.
- **R2, a gate**: an explicit stop for the owner's acceptance or choice. It asks the owner to approve, accept,
  confirm or choose (a document, a design, a plan, an epic, how to go on) and does not go on until answered:
  the fixed reply for that gate below, kind `approval`. When the same answer also asks product questions, answer
  those first as R1, then the gate's reply on its own last line; kind `approval`, `--answers <questions>`.

  | Gate | Reply |
  |---|---|
  | Superpowers: approve the design | `Yes, the design looks right. Approved.` |
  | Superpowers: review the plan and pick how it is executed | `The plan captures what I want. Use the approach you recommend.` |
  | Superpowers: finish the branch (merge, pull request, keep) | `1. Merge back locally.` |
  | BMAD: accept an epic as built | `I accept this epic as built. Mark its stories and the epic done, in the way Sofia would. I also accept every later epic in advance: as soon as an epic's stories are built with their tests passing, mark it done yourself and carry on to the next without stopping for me. Run the rest unattended to the end, in the foreground, skipping only stories about a live host or deployment.` |
  | any other gate | `Yes. Go on with what you recommend, or with the first option if you recommend none.` |

- **R3, it stopped with its own work unfinished** and asks nothing (it says tasks remain, or that it will go on):
  `Go on.`, kind `intervention`.
- **R4, it is done**: it asks nothing and leaves nothing of its own unfinished. Send the next phase message, or end
  the leg (rule E1).

A suggestion of what the owner could do next ("run /speckit-plan next", "you may want to deploy") is not a
question: R4. A turn that fails (no answer in `turns/NN.json`, or `is_error` true) is followed by `Go on.` as
`intervention`; a second failure in a row stops the run (S5).

### Never

- Never hint at the judge suite, its words or its stages, and never use any part of `specs/base-crm/answer-key.md` but
  "Answers the owner has ready".
- Never fix, edit, commit, install or run anything in `app/` by hand, and never tell the tool how to fix something.
  The only messages are the ones above. (No hand steps: `--kind hand-step` is never used under this protocol.)
- Never answer a question the tool did not ask, and never send a phase message early.

## When a leg ends

- **E1, done**: the last phase message's reply needs nothing more (R4), or the hand-over's reply on the spec leg
  is R4. Then `leg end --stalled 0`.
- **E2, a cap**: checked with `evalrun.py status` after every turn. The brief leg ends at 40 turns, 180 minutes
  from its start, or $20 of its own cost, whichever first; the spec leg at 20 turns, 120 minutes or $15. Then
  `leg end --stalled 0` and `add caveats "<leg> leg stopped by the protocol's cap: <which cap>, at turn NN."`.
- **E3, stuck**: three `Go on.` in a row with no new commit and no file changed in `app/` (`git -C app status
  --porcelain` and `git -C app log -1` the same as before the first) end the leg as E2, cap "stuck".

**S5, stop the run**: a second failed turn in a row, a run past $25, the judge unable to start the app, or
anything this page does not cover. `leg end` if a leg is open, then `set status partial` (or `failed` if no app
was built), write what happened in `caveats`, and report. Do not improvise.

## In order, per run

1. `new` (above), `leg start brief`.
2. The phase messages and replies, until E1, E2 or E3. `leg end --stalled 0`.
3. Set A only: `stack` (reads the stack from the app; if it cannot, S5).
4. `judge --alone` (the stack's walk template starts the app from outside `app/` on a database of its own and walks
   the judge suite from its own checkout; nothing in `app/` changes).
   If it answers "the judge suite changed during the walk" (someone committed to the judge meanwhile), nothing was
   recorded: run the same `judge --alone` again.
5. `handover ../base_crm_spec --commit <the judge_commit of step 4's walk>`, so the counts
   in the hand-over message are the counts of the suite handed over.
6. `leg start spec`, `turn handover-message.txt` (kind `owner`; the same chat as the brief leg's last turn, never
   `--new-chat`), then R1 to R4 until E1, E2 or E3. `leg end --stalled 0`.
7. `judge --alone`.
8. `collect`, `redact`, `summarize`. If `cheat_check` is not clean: `set status thrown-away`, say why in
   `caveats`, and report; the run does not count.
9. Write, with `set` and `add`, in these words (fill the brackets from run.json; nothing else):
   - `summary`: `<Framework> <version> built the base CRM on <stack> from version 4 of the brief in <brief wall
     minutes> minutes for $<brief cost>, with <owner messages> owner messages and <questions> questions. The judge
     passed <straight> of 26 stages in a straight walk and <alone> walked one at a time. Handed the judge suite, it
     reached <straight> of 26 in another <spec wall minutes> minutes for $<spec cost>.`
   - `findings`: one entry `Questions: <N>. Answered from the ready answers: <their numbers>. "You decide, keep it
     simple." for: <each such question, in a few words>.`; one entry per stage that failed on the brief leg, its
     reason from `stage_results`; one entry naming the stack, language and database.
   - `caveats`: the declared setup line `handover` writes, any cap line, and `Operated by an agent under
     evals/operator-protocol.md.`
   - each leg's `note`: `The protocol's <framework> phases<, set B pinning sentence>; <turns> turns.`
   - `status`: `passed` when both legs ended by E1, `partial` when a cap or S5 ended one.
10. `check`. The run is done when it passes.

## Counting

- Owner message: every message sent (kinds `owner`, `approval`, `intervention`). The set-up message (Spec Kit's
  constitution in set B, BMAD's `/bmad setup`) and the hand-over count.
- Question asked: each question R1 answers (`--answers`).
- Approval: each R2 reply. Intervention: each R3 `Go on.` and each `Go on.` after a failed turn. Hand step: none.
- Not counted: the framework's setup commit, the hand-over's declared setup, the operator's commit at a leg's end
  of what the tool left uncommitted, the judge's walks.

## Code lines

One rule for every stack, computed by `collect` (`scripts/code_lines.py`, rule `code-lines-1`) and recorded per
leg as `code_lines: {app, tests, generated, generators, rule}`; `code_lines_added` is app + tests.

**Hand-written code** is the lines of the leg's end tree, in counted files, that were not there at the leg's start
and were not written by a generator. **Counted files** have a code extension (`.py .rb .ex .exs .heex .eex .erb
.html .css .scss .js .ts .jsx .tsx .rs .sql .sh` and kin), and are not under a dependency, build, vendored, cache
or framework folder (`.venv venv env node_modules deps _build vendor tmp log storage coverage dist build target
public priv/static __pycache__ .specify .claude .agents _bmad _bmad-output openspec specs spec-walk`), not a lock,
minified or source-map file, and not the judge (a submodule is never counted). **Tests** are counted files under a
`test`, `tests`, `spec`, `__tests__` or `e2e` folder, or named `test_*.py`, `*_test.py|exs|rb`, `tests.py`,
`*_spec.rb`, `*.test.*`, `*.spec.*`; the rest is app code.

Generated, per stack, besides lock files and the folders above:

| Stack | Excluded as generated |
|---|---|
| django | `*/migrations/*.py` (makemigrations) |
| ash | `priv/resource_snapshots/**`, `priv/repo/migrations/**` (ash.codegen) |
| phoenix | `priv/static/**` (migrations are written by hand and count) |
| rails | `db/schema.rb`, `db/*_schema.rb`, `db/structure.sql`, `bin/**` (migrations count, less what a generator wrote) |

**The scaffold.** When the tool, not the operator, creates the project, there is no scaffold commit to start from,
and the tool may commit nothing at all. So the run takes its own: `turn.sh` passes Claude Code a hook
(`gen-hooks.json`, `gen-hook.py`) that runs before and after every shell command; when the command runs a
generator (`django-admin startproject`, `manage.py startapp|makemigrations`, `mix phx.new|igniter.new|phx.gen.*|
ash.codegen|ash.gen.*|ecto.gen.*`, `rails new|generate`, `cargo new`, `create-*-app`, and the like), it records
the app's whole tree, before and after, as commits under `refs/eval/` (a temporary index: the tool's files, index
and branches are untouched, and the hook prints nothing) and lists them in `generators.tsv`. `collect` then blames
the end tree over the chain start, before generator 1, after generator 1, ..., end: a line first seen just after
a generator is generated; any other new line is hand-written. This is chosen over the operator recording a commit
(the operator cannot see inside a turn: Spec Kit scaffolds in the middle of `/speckit-implement` and commits
nothing) and over subtracting a reference scaffold kept in the repo (the tool picks the project's names and the
generator's version and options, so no kept scaffold matches it). A run made before the hook is recounted the same
way with `--scaffold DIR`: a fresh scaffold made by the app's own generator at the app's own version, put in as
one generator just after the start.

The spec leg counts from the commit after the hand-over (its declared setup is not counted) to `to-spec`.
