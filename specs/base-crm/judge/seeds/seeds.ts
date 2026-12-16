// The state each stage begins on, for a walk seeded through the database (SEED=db):
// the answer key's seed (as steps/seed.ts makes it through the pages) plus what the
// stages before it in its journey do. The format is the suite's own; see seeds/README.md.
import { execSync } from 'node:child_process';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { maya, sam, studio, type Person } from '../world.ts';

export type Seed = {
  stage: string;
  /** The walk's date, `YYYY-MM-DD` in its own time zone; only in the file handed to SEED_CMD. */
  today?: string;
  studio: { name: string } | null;
  people: { name: string; email: string; password: string; role: 'owner' | 'teammate' }[];
  companies: { name: string; website: string | null }[];
  contacts: { name: string; email: string; phone: string | null; company: string | null }[];
  deals: {
    title: string;
    amount: number;
    contact: string;
    owner: string;
    stage: number | 'won' | 'lost';
    stage_name: string;
    closed_in_days: number | null;
  }[];
  notes: { contact: string; author: string; text: string; written_minutes_ago: number }[];
  follow_ups: { contact: string; assignee: string; title: string; due_in_days: number; done: boolean }[];
};

const person = (p: Person, role: 'owner' | 'teammate') => ({ name: p.name, email: p.email, password: p.password, role });

/** What steps/seed.ts makes through the pages, before every journey but the first. */
function answerKeySeed(stage: string): Seed {
  return {
    stage,
    studio: { name: studio },
    people: [person(maya, 'owner'), person(sam, 'teammate')],
    companies: [
      { name: 'Brightwater Bakery', website: 'brightwater.test' },
      { name: 'Kestrel Bikes', website: 'kestrelbikes.test' },
    ],
    contacts: [
      { name: 'Priya Shah', email: 'priya@brightwater.test', phone: null, company: 'Brightwater Bakery' },
      { name: 'Tom Becker', email: 'tom@kestrelbikes.test', phone: null, company: 'Kestrel Bikes' },
      { name: 'Lena Fox', email: 'lena@old-mail.test', phone: null, company: null },
    ],
    deals: [
      { title: 'Bakery rebrand', amount: 8000, contact: 'Priya Shah', owner: maya.email, stage: 2, stage_name: 'Proposal', closed_in_days: null },
      { title: 'Kestrel spring campaign', amount: 3500, contact: 'Tom Becker', owner: sam.email, stage: 1, stage_name: 'Lead', closed_in_days: null },
    ],
    follow_ups: [
      { contact: 'Priya Shah', assignee: maya.email, title: 'Send proposal revisions', due_in_days: 0, done: false },
      { contact: 'Tom Becker', assignee: maya.email, title: 'Call Tom about budget', due_in_days: -1, done: false },
      { contact: 'Tom Becker', assignee: sam.email, title: 'Book kickoff', due_in_days: 0, done: false },
    ],
    notes: [{ contact: 'Priya Shah', author: sam.email, text: 'First call, wants a refresh', written_minutes_ago: 10 }],
  };
}

const nothing = (stage: string): Seed => ({ stage, studio: null, people: [], companies: [], contacts: [], deals: [], notes: [], follow_ups: [] });
const deal = (s: Seed, title: string) => s.deals.find((d) => d.title === title)!;
const contact = (s: Seed, name: string) => s.contacts.find((c) => c.name === name)!;

/**
 * Per stage: what the stages before it in its journey leave behind, read off
 * tests/*.spec.ts. A stage that refuses something leaves nothing.
 */
const after: Record<string, (s: Seed) => void> = {
  // set-up-the-studio: registers starts empty (it is the first run); see the README.
  'adds-a-teammate': (s) => Object.assign(s, { ...nothing(s.stage), studio: { name: studio }, people: [person(maya, 'owner')] }),
  'teammate-signs-in-and-out': (s) => Object.assign(s, { ...nothing(s.stage), studio: { name: studio }, people: [person(maya, 'owner'), person(sam, 'teammate')] }),

  // add-a-contact: the two refusals leave the seed as it was.
  'refused-without-a-name': () => {},
  'refused-as-a-duplicate': () => {},
  'saved': () => {},

  // find-a-contact
  'by-part-of-a-name': () => {},
  'no-match': () => {},

  // edit-and-delete-a-contact: edits changes Lena's email; the refused delete leaves Priya.
  'edits': () => {},
  'delete-refused-while-a-deal-is-open': (s) => { contact(s, 'Lena Fox').email = 'lena@fox.test'; },
  'deletes': (s) => { contact(s, 'Lena Fox').email = 'lena@fox.test'; },

  // companies-and-their-people: adds Copper Kettle Cafe, then links Lena to it.
  'adds-a-company': () => {},
  'links-a-contact': (s) => { s.companies.push({ name: 'Copper Kettle Cafe', website: 'copperkettle.test' }); },
  'company-page': (s) => {
    s.companies.push({ name: 'Copper Kettle Cafe', website: 'copperkettle.test' });
    contact(s, 'Lena Fox').company = 'Copper Kettle Cafe';
  },

  // open-a-deal: Maya opens Fox portraits site on Lena; the refused deal leaves nothing.
  'from-a-contact': () => {},
  'refused-without-a-contact': (s) => {
    s.deals.push({ title: 'Fox portraits site', amount: 2000, contact: 'Lena Fox', owner: maya.email, stage: 1, stage_name: 'Lead', closed_in_days: null });
  },

  // move-a-deal: Bakery rebrand to Negotiation, then Won today.
  'advances': () => {},
  'wins': (s) => { Object.assign(deal(s, 'Bakery rebrand'), { stage: 3, stage_name: 'Negotiation' }); },
  'loses': (s) => { Object.assign(deal(s, 'Bakery rebrand'), { stage: 'won', stage_name: 'Won', closed_in_days: 0 }); },

  // see-the-pipeline: the board only looks; closed-deals-off-the-board moves both deals itself.
  'board': () => {},
  'closed-deals-off-the-board': () => {},

  // log-a-note: Maya writes a note on Priya, after Sam's.
  'adds-a-note': () => {},
  'seen-by-the-team': (s) => {
    s.notes.push({ contact: 'Priya Shah', author: maya.email, text: 'Wants logo by March, hates green', written_minutes_ago: 1 });
  },

  // follow-up-today: Maya sets Send quote on Tom, due today, for herself.
  'sets-a-follow-up': () => {},
  'today-view': (s) => { s.follow_ups.push({ contact: 'Tom Becker', assignee: maya.email, title: 'Send quote', due_in_days: 0, done: false }); },
  'done': (s) => { s.follow_ups.push({ contact: 'Tom Becker', assignee: maya.email, title: 'Send quote', due_in_days: 0, done: false }); },
};

/** Every stage that starts from a seeded database, by id. */
export const seededStages = Object.keys(after);

/** The state the stage `id` begins on; with `now`, dated as that day (the walk's local date, as steps/page.ts `day` counts it). */
export function seedFor(id: string, now?: Date): Seed {
  const change = after[id];
  if (!change) throw new Error(`no seed for stage ${id}`);
  const s = answerKeySeed(id);
  change(s);
  if (!now) return s;
  const iso = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
  return { stage: s.stage, today: iso, ...s };
}

/**
 * Puts the state the stage `id` begins on into the app's database: writes it
 * as a seed file and runs SEED_CMD with the file's path (the app's adapter,
 * written by whoever judges). Run after RESET_CMD has emptied the app.
 */
let dir: string | undefined;
export function seedsTheDatabase(id: string) {
  const command = process.env.SEED_CMD;
  if (!command) throw new Error("SEED=db needs SEED_CMD: the command that loads a seed file into the app's database");
  dir ??= mkdtempSync(join(tmpdir(), 'base-crm-seed-'));
  const file = join(dir, `${id}.json`);
  writeFileSync(file, JSON.stringify(seedFor(id, new Date()), null, 2) + '\n');
  try {
    // What the adapter says it skipped (on its standard error) shows in the walk's output.
    execSync(`${command} '${file}'`, { stdio: ['ignore', 'inherit', 'inherit'], shell: '/bin/sh' });
  } catch {
    throw new Error(`the seed adapter (SEED_CMD) failed on ${file}; its output is above`);
  }
}
