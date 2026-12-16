# Seeds for the walk from the database

`SEED=db` walks every stage on its own, starting from the state that stage
begins on, put straight into the app's database. This folder is that state,
one file per stage: `<stage-id>.json`. `seeds.ts` is where they come from (the
answer key's seed, as `steps/seed.ts` makes it through the pages, plus what
the stages before it in its journey do); `node seeds/write.ts` writes the
files again after a change. `registers` has no file: it starts on an empty
app (see the suite's README).

The format is the suite's own, the same for every app. An app's adapter
(below) turns it into that app's rows.

## The file

    {
      "stage": "loses",
      "today": "2026-12-11",
      "studio": { "name": "Hollis & Pine" },
      "people":    [{ "name", "email", "password", "role": "owner" | "teammate" }],
      "companies": [{ "name", "website": string | null }],
      "contacts":  [{ "name", "email", "phone": string | null, "company": company name | null }],
      "deals":     [{ "title", "amount", "contact": contact name, "owner": person email,
                      "stage": 1 | 2 | 3 | "won" | "lost", "stage_name": "Lead",
                      "closed_in_days": number | null }],
      "notes":     [{ "contact": contact name, "author": person email, "text",
                      "written_minutes_ago": number }],
      "follow_ups":[{ "contact": contact name, "assignee": person email, "title",
                      "due_in_days": number, "done": boolean }]
    }

- **`today`** is only in the file the suite hands to `SEED_CMD`: the walk's
  date (`YYYY-MM-DD`, in the walk's own time zone), the date its checks look
  for. Every date is counted from it. The files here have none.
- **`studio`** is the account the first person named on registering; `null`
  before anyone has (no stage seeds that).
- **`people`**: `owner` registered the studio; `teammate` was added by them.
  Both sign in with their email and `password`, so it must be stored the way
  the app stores the passwords it sets itself.
- **References** are by name (companies, contacts) or email (people); each is
  unique in a file.
- **`deals[].stage`** is a position among the app's open stages, in their
  order (1 is where a new deal starts), or `won` / `lost`. `stage_name` is the
  answer key's name for it. An app that names its stages otherwise is loaded
  the way the straight walk's seed reaches its start: the open stage whose
  name starts with `stage_name` (case ignored), or else the one at the
  position. The stages that judge stage names (`advances`, `wins`, `loses`,
  `board`) do so on the page, as they do straight.
- **`closed_in_days`**: for a won or lost deal, the day it closed, counted
  from `today` (0 is today). `null` while open.
- **`written_minutes_ago`**: when a note was written, counted back from the
  moment of seeding. Notes are listed newest first, so this orders them.
- **`due_in_days`**: a follow-up's due date, counted from `today` (-1 is
  yesterday).
- **Order**: within each list, rows were made in the file's order; an adapter
  that stamps when a row was made keeps that order.

## The adapter (`SEED_CMD`)

Each app needs its own, written by whoever judges the app, from the app's
schema (migrations, models, resources). It is not written by the tool under
test, and is not part of the app.

    SEED=db BASE_URL=... RESET_CMD='<empties the app>' SEED_CMD='<adapter>' npx playwright test

Before each stage the suite runs `RESET_CMD`, writes that stage's file (with
`today`) to a folder of its own, and runs `$SEED_CMD '<path to the file>'`.
A non-zero exit fails the stage.

An adapter **must**:

- insert, into the empty database, one row per thing in the file, in the
  file's order, with the values the file gives;
- store each person's password the way the app does (the same hash function
  and settings as its own sign-up or add-teammate action), so they can sign
  in through the sign-in page;
- fill in what the app's own actions would set and the file does not say
  (ids, made/updated times, a "confirmed" stamp that its add-teammate action
  sets, a creator the schema requires) with what those actions would have set;
- map `stage` as above, and put a won or lost deal's date where the app keeps
  it (a closed-on column, or the time it was last changed when it keeps no
  other);
- skip, and say on its standard error, anything the schema cannot hold (no
  column for the studio's name, no website column): that is the app's to
  answer for, and the stage that looks for it fails on its own merits.

An adapter **must not**:

- change the app's code, schema, migrations, pages or configuration, or
  call its pages or API;
- add anything the file does not hold, or hold anything back from it to
  make a stage pass or fail;
- put a value where the app would never put one (a studio name into a
  person's name column, say), to make a check find it.

## What a run's record says when this walk is used

- the count from this walk beside the straight one (and the one-stage-at-a-time
  one, if made), out of 26;
- the adapter: its path, and that it was written by the judge;
- what it skipped, by field (for example "studio name: no column"; "company
  website: no column"), and the stages that look for those fields;
- each stage's result (`STAGES_FILE`, see the suite's README).
