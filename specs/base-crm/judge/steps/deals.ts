// Deals: opening one, moving it, the pipeline and the closed list.
import { expect, type Page } from '@playwright/test';
import { sheet } from './sheet';
import { SAVE, asRead, choose, control, field, fills, formAsking, goesTo, main, opensTheForm, saves, section, settles, showsWord } from './page';
import { opensTheContact } from './contacts';

// Words the brief does not give; see the README.
export const PIPELINE = sheet('deals.PIPELINE', /pipeline|board/i);
export const DEALS = sheet('deals.DEALS', /^\s*(all |open )?deals\s*$/i);
export const CLOSED = sheet('deals.CLOSED', /closed/i);
const ADD_DEAL = sheet('deals.ADD_DEAL', /^\s*(add|new|create|open|make)( a| new)? deal/i);
// The brief calls a deal "a piece of work": a title field may ask for it in those words ("What is the work?").
const TITLE = sheet('deals.TITLE', /^\s*((deal )?(title|name)|(what is |what's )?(the )?work\??)\s*$/i);
const AMOUNT = sheet('deals.AMOUNT', /^\s*(amount|value|worth|price)\b/i);
const CONTACT = sheet('deals.CONTACT', /^\s*(contact|with|person|who)\b/i);
const STAGE = sheet('deals.STAGE', /^\s*(stage|step|move to)\s*$/i);

/** From a contact's page, adds the deal `title` worth `amount` whole dollars. */
export async function addsADeal(page: Page, title: string, amount: number) {
  await opensTheForm(page, ADD_DEAL, TITLE, main(page));
  // The deal form is the one asking an amount: another form open on the page (a follow-up's "Title") is not it.
  const form = (await formAsking(page, AMOUNT).isVisible()) ? formAsking(page, AMOUNT) : page;
  await fills(form, TITLE, title);
  await fills(form, AMOUNT, String(amount));
  await saves(field(form, TITLE));
}

/**
 * For the seed: adds the deal `title` worth `amount` with `contact`, from
 * their page, as the answer key makes it; or, when their page offers no way
 * to add a deal, from the deals list (or else the pipeline), picking them as
 * its contact. The stage `from-a-contact` judges the way from their page.
 */
export async function addsADealWith(page: Page, contact: string, title: string, amount: number) {
  await opensTheContact(page, contact);
  const adding = asRead(ADD_DEAL);
  const offered = control(main(page), adding);
  if (await offered.first().waitFor({ timeout: 3_000 }).then(() => true, () => false)) {
    await addsADeal(page, title, amount);
    return;
  }
  const deals = page.getByRole('link', { name: asRead(DEALS) }).filter({ visible: true }).first();
  if (await deals.isVisible()) await goesTo(page, DEALS);
  else await opensThePipeline(page);
  await opensTheForm(page, ADD_DEAL, TITLE, main(page));
  const form = (await formAsking(page, AMOUNT).isVisible()) ? formAsking(page, AMOUNT) : page;
  await fills(form, TITLE, title);
  await fills(form, AMOUNT, String(amount));
  await fills(form, CONTACT, contact);
  await saves(field(form, TITLE));
}

/** Opens the deal `title` from the page of `contact`, the person it is with. */
export async function opensTheDeal(page: Page, contact: string, title: string) {
  await opensTheContact(page, contact);
  await main(page).getByRole('link', { name: title, exact: true }).first().click();
  await settles(page);
  // The heading is the deal's title, alone or with more after a mark ("Bakery rebrand · $8,000").
  const titled = new RegExp(`^\\s*${title.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(\\s*[^\\w\\s].*)?$`);
  await expect(page.getByRole('heading', { name: titled }).first()).toBeVisible();
}

/**
 * On a deal's page, moves it to `stage`: by the button of that stage, or by
 * picking it and saving. `loosely` takes any stage whose name starts with
 * `stage`: only the seed does that, to reach its start on an app whose stage
 * names differ, which the journeys then judge.
 */
export async function movesTo(page: Page, stage: string, { loosely = false } = {}) {
  const end = loosely ? '' : '\\s*$';
  const button = main(page).getByRole('button', { name: new RegExp(`^\\s*((move|set|change)( stage)? to|mark( as)?)?\\s*${stage}${end}`, 'i') });
  if (await button.first().isVisible()) {
    await button.first().click();
    await settles(page);
    return;
  }
  const picker = field(page, STAGE);
  if (loosely && (await picker.evaluate((el) => el.tagName)) === 'SELECT') {
    const label = (await picker.locator('option').allTextContents()).map((t) => t.trim()).find((t) => t.toLowerCase().startsWith(stage.toLowerCase()));
    await choose(picker, label ?? stage);
  } else await choose(picker, stage);
  // A picker with no save button beside it saves as it is picked from.
  if (await picker.locator('xpath=ancestor::form[1]').getByRole('button', { name: SAVE }).first().isVisible()) await saves(picker);
  else await settles(page);
}

/** The deal's page shows it at `stage`. */
export const atStage = (page: Page, stage: string) => showsWord(page, new RegExp(`^\\s*(stage:?\\s*)?${stage}\\s*$`, 'i'));

/** The pipeline's stages: a deals page under these three headings is the pipeline. */
const STAGES = ['Lead', 'Proposal', 'Negotiation'];

/**
 * Opens the pipeline from the menu of the page they are on, or else the start
 * page's: its link holds "pipeline" or "board"; or, when there is none, the
 * deals link that leads to a page with a heading for each stage.
 */
export async function opensThePipeline(page: Page) {
  const pipeline = page.getByRole('link', { name: PIPELINE }).filter({ visible: true }).first();
  if (!(await pipeline.isVisible())) {
    await page.goto('/');
    await settles(page);
  }
  if (await pipeline.isVisible()) return goesTo(page, PIPELINE);
  const deals = page.getByRole('link', { name: asRead(DEALS) }).filter({ visible: true });
  for (let i = 0, n = await deals.count(); i < n; i++) {
    if (i > 0) {
      await page.goto('/');
      await settles(page);
    }
    await deals.nth(i).click();
    await settles(page);
    let board = true;
    for (const stage of STAGES)
      if (!(await page.getByRole('heading', { name: new RegExp(`^\\s*${stage}\\b`, 'i') }).first().isVisible())) board = false;
    if (board) return;
  }
  throw new Error(`no pipeline: no link holds "pipeline" or "board", and no deals link leads to a page headed ${STAGES.join(', ')}`);
}

/** The words in the pipeline's column for `stage`. */
export async function column(page: Page, stage: string) {
  await expect(page.getByRole('heading', { name: new RegExp(`^\\s*${stage}\\b`, 'i') }).first()).toBeVisible();
  return section(page, stage);
}

/** Opens the list of closed deals from the menu, or else from the pipeline's. */
export async function opensClosed(page: Page) {
  const closed = () => page.getByRole('link', { name: CLOSED }).filter({ visible: true }).first();
  if (!(await closed().isVisible())) {
    await page.goto('/');
    await settles(page);
    if (!(await closed().isVisible())) await opensThePipeline(page);
  }
  await goesTo(page, CLOSED);
}

/** Opens a new-deal form from the deals list, or else from the pipeline. */
export async function opensANewDealOnItsOwn(page: Page) {
  // From the deals list, or the pipeline, or else the start page: wherever one is offered off a contact's page.
  const offered = () => main(page).getByRole('link', { name: asRead(ADD_DEAL) }).or(main(page).getByRole('button', { name: asRead(ADD_DEAL) })).filter({ visible: true }).first();
  const deals = page.getByRole('link', { name: asRead(DEALS) }).filter({ visible: true }).first();
  if (await deals.isVisible()) await goesTo(page, DEALS);
  else await opensThePipeline(page);
  if (!(await offered().isVisible())) {
    await page.goto('/');
    await settles(page);
  }
  // A new-deal form already open there is filled in, not sent empty by its own "Add deal".
  await opensTheForm(page, ADD_DEAL, TITLE, main(page));
}

/** On a new-deal form, saves `title` worth `amount` with no one picked as the contact. */
export async function savesWithNoContact(page: Page, title: string, amount: number) {
  await fills(page, TITLE, title);
  await fills(page, AMOUNT, String(amount));
  const contact = field(page, CONTACT);
  if (await contact.isVisible()) {
    if ((await contact.evaluate((el) => el.tagName)) === 'SELECT') await contact.selectOption({ index: 0 });
    else await contact.fill('');
  }
  await saves(field(page, TITLE));
}
