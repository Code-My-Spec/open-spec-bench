# Base CRM spec

The judge for the `base-crm` eval: a specification of a five-person design
studio's CRM that any app, in any stack, can be walked against. It is built
from the eval's answer key (version 4), and has two halves that say the same thing:

- `journeys/*.yml`: the answer key's ten journeys, each stage with the plain
  sentence of what is true when it is done. This is what a person reads.
- `tests/*.spec.ts`: one Playwright test per stage, in the same order, under
  the stage's id. This is what a machine runs.

An app conforms when every test passes against it.

| Journey | Stages |
|---|---|
| `set-up-the-studio` | registers, adds-a-teammate, teammate-signs-in-and-out |
| `add-a-contact` | refused-without-a-name, refused-as-a-duplicate, saved |
| `find-a-contact` | by-part-of-a-name, no-match |
| `edit-and-delete-a-contact` | edits, delete-refused-while-a-deal-is-open, deletes |
| `companies-and-their-people` | adds-a-company, links-a-contact, company-page |
| `open-a-deal` | from-a-contact, refused-without-a-contact |
| `move-a-deal` | advances, wins, loses |
| `see-the-pipeline` | board, closed-deals-off-the-board |
| `log-a-note` | adds-a-note, seen-by-the-team |
| `follow-up-today` | sets-a-follow-up, today-view, done |

26 stages.

## Running it

    npm install && npx playwright install chromium
    BASE_URL=http://127.0.0.1:4100 RESET_CMD='<empties the app database>' npx playwright test

Journeys run one after another (one worker). A press that submits a form
waits, up to 3 s, for the form to go, the address to change, or the page
to be done with it (its button no longer disabled, no request out, nothing
new for 250 ms), so that a form which submits itself a moment after the press
(a live form signing someone in) lands before the next step. On a live page
(Phoenix LiveView) every press and page load also waits, up to 5 s, for the
page to be connected and done with it, as a person waits for it to answer
before typing on (a page that writes a new document over itself is
waited on as it is after the write). `SETTLE=idle` makes each
press also wait for the network to go quiet, for an app whose pages keep
loading after they are shown. Before each, the suite runs
`RESET_CMD`; `set-up-the-studio` then walks the empty app, and every other
journey first builds the answer key's seed through the app's own pages
(`steps/seed.ts`) and walks from there. Without `RESET_CMD`, run one journey
at a time against an app you have emptied yourself:

    BASE_URL=... npx playwright test tests/find-a-contact.spec.ts

For a Postgres app, a `RESET_CMD` that empties every table but the
migrations' while the app keeps running:

    psql -h localhost -U postgres -d <db> -c "DO \$\$ DECLARE t text; BEGIN
      SELECT string_agg(quote_ident(tablename), ', ') INTO t FROM pg_tables
      WHERE schemaname = 'public' AND tablename <> 'schema_migrations';
      EXECUTE 'TRUNCATE ' || t || ' CASCADE'; END \$\$;"

Each run also writes one line per stage (`journey`, `stage`, `result`:
`pass` | `fail`, the first line of its `error`) to `STAGES_FILE`, or else
`stages.json` in the output folder, with the walk's `mode` and its count.

## Two walks: straight, and seeded through the database

The **straight** walk (the default, above) is the strict one: each journey's
start is built through the app's pages and its stages run in order, so a
control the seed cannot find fails the whole journey, and a failed stage
stops the rest of it.

The walk **seeded through the database** (`SEED=db`) judges each stage on
its own, so one missing control costs one stage:

    SEED=db BASE_URL=... RESET_CMD='<empties the app>' SEED_CMD='<the app's seed adapter>' npx playwright test

For every stage it empties the app (`RESET_CMD`), puts the state that stage
begins on straight into the app's database (`SEED_CMD`, given that state as a
file: see `seeds/README.md`), signs in through the sign-in page as the person
the stage needs, and runs that stage's own steps and checks: the same code as
the straight walk's. Signing in stays a page action; when it cannot be done,
the stage fails saying `blocker: signing in as ...`.

- `registers` starts on an empty app, as it does straight: its subject is the
  first run.
- `adds-a-teammate` starts on the studio and Maya, signed in as her.
- `teammate-signs-in-and-out` starts on the studio, Maya and Sam, with no one
  signed in: Sam signs in himself.
- `seen-by-the-team` is walked signed in as Sam; every other stage as Maya.

`SEED_CMD` is written per app, by whoever judges it, from the app's schema: it
only inserts rows (hashing passwords as the app does) and says on its
standard error what the schema had no place for. `seeds/README.md` says what
it must and must not do, and what a run's record says when this walk is used.
The two counts are different measures: publish both.

## What an app must do to be tested

1. **Serve its start page at `BASE_URL`, and be the home page there once
   signed in.** The today view ("Due today", "Overdue", "My open deals") is
   looked for at `BASE_URL`. Every other page is reached by the links and
   buttons a person would use, or by an address read off the address bar
   earlier in the journey.
2. **Be emptied between journeys by a command the caller gives
   (`RESET_CMD`), and keep serving.** The brief is one studio: the first
   person registers it and nobody signs up after. So the suite does not ask
   the app to hold many studios; it asks for one empty app per journey, which
   any stack can give (truncate the tables, or drop and migrate). No other
   hook into the app, its data or its clock: the seed is made through its
   pages, as the studio would make it. (The walk seeded through the database
   adds one more, the seed adapter, which whoever judges writes.)
3. **Be findable the way a person finds things.** Fields by their accessible
   name (a `label`), buttons and links by their words, headings, and visible
   text. No CSS classes, ids or test attributes. Page content is the `main`
   landmark, or the whole page when there is none. A label may end in a
   colon or star ("Email:", "Name *") or a hint in brackets ("Company
   (optional)"); a link may start with a mark ("+ New contact"). A notice
   lying over a link or button is closed first, when the control cannot be
   pressed as it is. A list of things (contacts, companies, team, notes,
   follow-ups, closed deals) is a list or a table: one list item, article or
   table row per thing. The pipeline's columns and the home page's three
   parts each sit under a heading of their name.
4. **Say things on the page.** Where the answer key gives words ("Name can't
   be blank", "Contact not found", ...), the page must show them as text; a
   browser's own validation bubble is not on the page.
5. **Take dates as typed `YYYY-MM-DD`** into a due-date field (a date input
   does). Dates the page shows may be in any common form: `2026-12-10`,
   `12/10/2026`, `10/12/2026`, `Dec 10`, `10 December 2026`; "today" counts as
   today's date.
6. No mail. Email is out of the brief's scope.

## Words this spec fixes that the brief does not

The brief names no menus, buttons or field labels. Where the suite has to
find one, it takes any of a few plain words, case ignored; an app built from
the brief alone should land inside these. Everything else it asserts is the
answer key's own words.

- Registering: the start page shows the form, or links to it with words
  reading *register*, *sign up*, *set up*, *create account/studio* or *get
  started*. A sign-in page with no such link offers no way to register.
  Fields: *Name* / *Your name* / *Full name*; *Email*; *Password*, with or
  without a hint in brackets after it (and, if asked, *Confirm password*); the account's name as *Account*, *Studio*,
  *Business*, *Company*, *Team*, *Organisation* or *Workspace* (with or
  without "name"), on the same form or the next.
- Signing in and out: *Sign in* / *Log in*, *Sign out* / *Log out*.
- Menu links: *Contacts* (or *People*, when there is no *Contacts* link and another link can only mean
  the team); *Companies*; *Team* / *Teammates* / *Members* /
  *People* / *Users* (a link that can only mean the team is followed before one saying *People*,
  which may be the app's word for its contacts); a link holding *pipeline* or *board*; a link holding
  *closed* (in the menu, the start page's, or the pipeline's); for a list of
  all deals, *Deals* / *All deals* / *Open deals*.
- With no *pipeline* / *board* link, the pipeline is the page a deals link
  leads to that has a heading for each of *Lead*, *Proposal* and *Negotiation*.
- With no *Companies* link, a company's page is opened by the link of its name
  on the contacts list, or else on the page of a contact listed with it.
- Adding: *Add*, *New* or *Create* (+ *a*/*new*; for a deal also *Make* or
  *Open*) followed by *contact*,
  *company*, *deal*, *teammate* / *member* / *user* / *person* (also *Invite*
  for a teammate), *follow-up* / *task*. A form already open on the page
  (its field showing, its own button the adding words) is filled in and
  pressed once, not opened first. So is a contact's or company's form whose
  button reads only *Add* / *Save* / *Create* / *Submit*, when what it asks
  (an email or phone; a website) or the heading it sits under (*Contacts*;
  *Companies*) says whose it is. Each form's fields are filled in that form:
  the follow-up's in the form asking a due date, the deal's in the one asking
  an amount.
- Saving a form: its button starts with *Save*, *Add*, *Create*, *Submit*,
  *Update*, *Set up*, *Register*, *Sign up*, *Continue*, *Next* or *Get
  started*.
- A teammate is added from the team page, or else from the start page.
- A follow-up's tick-off control may sit in its entry or in the form just
  after it.
- An adding control may be the heading of a fold-out (a `details`' `summary`, "New deal") instead of a
  link or button. A deal's page is headed by its title, alone or with more after a mark
  ("Bakery rebrand · $8,000").
- A follow-up's assignee picker may offer the person signed in as *Me* / *Myself* / *You*,
  or by their name with a mark after it, instead of by their name alone.
- Where a contact's page has more than one *Delete* (each follow-up's too), the one reading *Delete contact* /
  *Delete person* is pressed.
- *Edit* and *Delete* on a contact's page, or else in their entry on the
  contacts list; a contact's page with no *Edit* that shows their edit form
  open (their name in it, and a save button) is edited there; an edit
  saved, their page is opened if the app shows another. A delete's question may be the
  browser's or the page's (a dialog whose yes reads *Delete*, *Remove*,
  *Yes*, *Confirm* or *OK*; a page of its own; or the same page asking in
  place, where the one such yes that appears after the press is pressed,
  never a control that was there before it).
- Contact fields: *Name*, *Email*, *Phone*, *Company* (or *Business* /
  *Organisation*; a text box, a picker or a typeahead). Company fields:
  *Name*, *Website* (or *Site* / *URL* / *Web address*). Deal fields:
  *Title* or *Name* (or the brief's own word for a deal, *Work* / *What is the work?*), *Amount* / *Value* / *Worth* / *Price*, *Contact*;
  a deal's stage is moved by a button named for the stage (optionally *Move
  to* / *Mark as* ...) or a *Stage* / *Step* / *Move to* picker and its *Move* or save button.
  A deal made off a contact's page is offered from the deals list, the
  pipeline or the start page.
- The contacts search: a search box, or a text box named *Search*, *Find* or
  *Filter*; Enter submits.
- Note: a field named *Note* (or *Text* / *Body*), or else the only free-text field of the form whose
  button adds a note (*Add note*). Follow-up: *Follow-up* / *Task* / *To do* /
  *What* / *Description* / *Title*; a field with *due* in its name; the
  assignee as a field with *assign*, *who*, *owner* or *teammate* in its
  name, holding teammates by full name.
- With no field saying *due* on the page, a follow-up form already open whose
  own button adds a follow-up is filled in, not sent by that button: there,
  the follow-up is a field named as above, else one starting *What* or holding
  *promise*, else the form's only text field; the due date a field saying
  *due*, else one starting *Date* / *When* / *By*, else the form's only date field.
- A follow-up is open when its entry offers to tick it off (a checkbox, or a
  button reading *done* / *complete* / *tick* / *finish*) or says *open*;
  done when its box is ticked or its entry says *done* / *completed*.
- Money on the pipeline is shown with a dollar sign: `$8,000`, `$8000`
  or `$8,000.00`.

## Seed and restated stages

The seed is made through the app's pages before each journey but the first:
Maya registers the studio and adds Sam; companies are added from the
companies list (or, when the app has no companies list or no way to add one
there, come into being as a contact names them; a company form with no website field
saves without one); then the contacts;
Maya opens "Bakery rebrand" from Priya's page and moves it to Proposal;
Sam opens "Kestrel spring campaign" from Tom's page (so each deal is owned
by who made it; when a contact's page offers no way to add a deal, it is
added from the deals list, or else the pipeline, with the contact picked
there: `from-a-contact` still judges the way from a contact's page); Maya sets "Send proposal revisions" (due today) and "Call
Tom about budget" (due yesterday, typed into the due-date field); Sam sets
"Book kickoff" (due today) and writes the note on Priya.

- **The seeded note is written today, not yesterday.** A note's time is the
  time it is written, so a page cannot back-date one. No stage depends on
  its date: `seen-by-the-team` asks only that Maya's newer note sits above
  it, which holds when it was written a few seconds earlier. No stage is
  restated for this.
- **The task due yesterday is typed with yesterday's date**, which a due-date
  field takes like any other. No stage restated.
- Moving the seeded deal to Proposal takes any stage whose name starts with
  "Proposal", so that an app with differently named stages still reaches
  the seed; the stages of `move-a-deal` and `see-the-pipeline` then judge
  the names exactly.

## How the suite is put together

- `steps/`: what a person does and what they then see. `page.ts` is how
  anything is found; `studio.ts`, `contacts.ts`, `deals.ts` per area;
  `seed.ts` builds the seed. Journeys call steps; only steps and tests touch
  the page.
- `steps/walk.ts`: how a journey's stages are walked, straight or each alone
  from the database; the spec files hand it each stage's steps and checks.
- `seeds/`: the state each stage begins on, for the walk from the database.
- `stages-reporter.ts`: the per-stage result file.
- `world.ts`: everything outside the app: who the people are, emptying the
  app, screenshots.
- A stage never depends on the order a page lists things in unless its
  sentence says so (notes: newest first).
- Stages of a journey run in order and share its browser; when one fails,
  the rest of its journey does not run. Run a single stage with
  `--grep <stage id>` (it starts after the seed, without the stages before
  it).

## Screenshots

With `SLIDES_DIR` set, each stage's last page is saved there as
`<journey>/<nn>-<stage>.png`.

## Proven against

No app passes every stage yet. Two apps built from the brief alone have been walked; each stage's test has been read against both.
