// How a journey's stages are walked: straight through on a seed made through the
// app's pages (the default), or each on its own from a seed put into its database (SEED=db).
import { test, type Browser, type Page, type TestInfo } from '@playwright/test';
import { maya, sam, slide, startsEmpty, type Person } from '../world';
import { seedsTheDatabase } from '../seeds/seeds';
import { seeds } from './seed';
import { field } from './page';
import * as studio from './studio';

/** The pages a stage works in: Maya's and Sam's, each in a browser of their own; `shown` is the one its slide is taken of. */
export type World = { maya: Page; sam: Page; shown: Page };

/**
 * Walked from the database (SEED=db): who is signed in through the sign-in
 * page before the stage starts (Maya when not given), or `empty` for a stage
 * whose subject is the first run, which starts on an empty app as it does
 * straight.
 */
export type FromTheDatabase = { signedIn: Person[] } | 'empty';

/** Whether this walk seeds each stage through the database rather than the pages. */
export const fromTheDatabase = () => process.env.SEED === 'db';

/**
 * Sets up the walk of the journey in this file, and returns `stage`, which
 * turns a stage's steps and checks into its test body. Straight (the
 * default): the app is emptied once, `startsOn` is made (the answer key's
 * seed through the app's pages, or nothing), and the stages share one browser
 * each for Maya and Sam; a failed stage stops the rest. With SEED=db each
 * stage is walked alone: see `alone`. The steps and checks are the same.
 */
export function journey(startsOn: 'seed' | 'empty') {
  if (fromTheDatabase())
    return (run: (w: World) => Promise<void>, db?: FromTheDatabase) =>
      async ({ browser }: { browser: Browser }, info: TestInfo) => alone(browser, info, run, db);

  test.describe.configure({ mode: 'serial' });
  const w = {} as World;
  test.beforeAll(async ({ browser }) => {
    startsEmpty();
    if (startsOn === 'seed') {
      ({ maya: w.maya, sam: w.sam } = await seeds(browser));
    } else {
      w.maya = await (await browser.newContext()).newPage();
      w.sam = await (await browser.newContext()).newPage();
    }
    w.shown = w.maya;
  });
  test.afterEach(async ({}, info) => slide(w.shown, info));
  return (run: (w: World) => Promise<void>, _db?: FromTheDatabase) => () => run(w);
}

/**
 * One stage on its own: the app emptied, the state the stage begins on (the
 * answer key's seed and what the stages before it in its journey did, see
 * seeds/) put into its database by SEED_CMD, the people it needs signed in
 * through the sign-in page, then the stage's own steps and checks.
 */
async function alone(browser: Browser, info: TestInfo, run: (w: World) => Promise<void>, db?: FromTheDatabase) {
  startsEmpty();
  const fresh = async () => (await browser.newContext()).newPage();
  const w = { maya: await fresh(), sam: await fresh() } as World;
  w.shown = w.maya;
  try {
    if (db !== 'empty') {
      seedsTheDatabase(info.title);
      for (const person of db?.signedIn ?? [maya]) await signsInFirst(person === sam ? w.sam : w.maya, person);
    }
    await run(w);
  } finally {
    await slide(w.shown, info);
    await w.maya.context().close();
    await w.sam.context().close();
  }
}

/**
 * Signs `person` in through the sign-in page before their stage. When that
 * cannot be done the stage fails saying so: a seeded app no one can sign in
 * to shows nothing, and that is the reason for every stage that needs it.
 */
async function signsInFirst(page: Page, person: Person) {
  try {
    await studio.signsIn(page, person);
  } catch (e) {
    throw new Error(`blocker: signing in as ${person.name} through the sign-in page: ${String(e).split('\n')[0]}`);
  }
  if (await field(page, studio.PASSWORD).isVisible())
    throw new Error(`blocker: signing in as ${person.name} through the sign-in page left the sign-in form showing`);
}
