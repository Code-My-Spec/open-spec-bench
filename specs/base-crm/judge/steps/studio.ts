// Setting up the studio, adding a teammate, signing in and out.
import { expect, type Page } from '@playwright/test';
import { sheet } from './sheet';
import { asRead, field, fills, goesTo, main, presses, saves, settles, entry } from './page';
import { type Person, studio } from '../world';

// Words the brief does not give; see the README.
export const REGISTER = sheet('studio.REGISTER', /register|sign up|set up|create (an |your )?(account|studio)|get started/i);
const ACCOUNT_NAME = sheet('studio.ACCOUNT_NAME', /^\s*(account|studio|business|company|team|organi[sz]ation|workspace)( name)?\s*$/i);
const PERSON_NAME = sheet('studio.PERSON_NAME', /^\s*(your |full )?name\s*$/i);
const EMAIL = sheet('studio.EMAIL', /^\s*e-?mail( address)?\s*$/i);
// A hint in brackets after the word is still the password field: "Password (at least 8 characters)".
export const PASSWORD = sheet('studio.PASSWORD', /^\s*(starting |temporary |initial )?password\s*(\([^)]*\))?\s*$/i);
const PASSWORD_AGAIN = sheet('studio.PASSWORD_AGAIN', /^\s*(confirm( your)? password|password (again|confirmation)|repeat password)\s*$/i);
export const TEAM = sheet('studio.TEAM', /^\s*(team|teammates|members|people|users)\s*$/i);
const ADD_TEAMMATE = sheet('studio.ADD_TEAMMATE', /^\s*(add|new|invite)( a| new)? (teammate|team ?mate|member|user|person)/i);
const SIGN_IN = sheet('studio.SIGN_IN', /^\s*(sign|log) ?in\s*$/i);
const SIGN_OUT = sheet('studio.SIGN_OUT', /^\s*(sign|log) ?out\s*$/i);

/** Fills whichever of the account's fields this form shows. */
async function fillsWhatIsAsked(page: Page, person: Person) {
  for (const [label, value] of [[ACCOUNT_NAME, studio], [PERSON_NAME, person.name], [EMAIL, person.email], [PASSWORD, person.password], [PASSWORD_AGAIN, person.password]] as const)
    if (await field(page, label).isVisible()) await fills(page, label, value);
}

/**
 * From the start page, the first person registers the studio: their name,
 * email and password, and the account's name, on one form or on two.
 */
export async function registers(page: Page, person: Person) {
  await page.goto('/');
  await settles(page);
  const register = page.getByRole('link', { name: asRead(REGISTER) }).filter({ visible: true }).first();
  if (await register.isVisible()) {
    await register.click();
    await settles(page);
  }
  if (!(await field(page, PERSON_NAME).isVisible()) && !(await field(page, ACCOUNT_NAME).isVisible()))
    throw new Error('the start page shows no way to register: no form asking a name, and no link to one');
  await fillsWhatIsAsked(page, person);
  await saves(field(page, EMAIL));
  // Asked for the account's name next, when the form did not ask it.
  if (await field(page, ACCOUNT_NAME).isVisible()) {
    await fillsWhatIsAsked(page, person);
    await saves(field(page, ACCOUNT_NAME));
  }
}

/** The page's header names the studio: a heading, or the top bar. */
export async function seesTheStudio(page: Page) {
  await expect(
    page.getByRole('banner').getByText(studio, { exact: true })
      .or(page.getByRole('heading', { name: studio, exact: true }))
      .first(),
  ).toBeVisible();
}

/** Opens the team page from the menu. */
// "People" may be the app's word for its contacts: a link that can only mean the team is followed before one that says people.
const TEAM_ONLY = sheet('studio.TEAM_ONLY', /^\s*(team|teammates|members|users)\s*$/i);
export async function opensTheTeam(page: Page) {
  const link = (words: RegExp) => page.getByRole('link', { name: asRead(words) }).filter({ visible: true }).first();
  if (!(await link(TEAM).isVisible())) {
    await page.goto('/');
    await settles(page);
  }
  await goesTo(page, (await link(TEAM_ONLY).isVisible()) ? TEAM_ONLY : TEAM);
}

/** From the team page, adds `person` by name, email and starting password. */
export async function addsATeammate(page: Page, person: Person) {
  // From the team page, or else from wherever the start page offers it.
  await page.goto('/');
  await settles(page);
  if (await page.getByRole('link', { name: asRead(TEAM) }).filter({ visible: true }).first().isVisible()) await opensTheTeam(page);
  if (!(await field(page, EMAIL).isVisible())) await presses(page, ADD_TEAMMATE);
  await fills(page, PERSON_NAME, person.name);
  await fills(page, EMAIL, person.email);
  await fills(page, PASSWORD, person.password);
  if (await field(page, PASSWORD_AGAIN).isVisible()) await fills(page, PASSWORD_AGAIN, person.password);
  await saves(field(page, EMAIL));
}

/** The team page lists `person`, their name and email in one entry. */
export async function seesOnTheTeam(page: Page, person: Person) {
  await expect(entry(main(page), person.email)).toContainText(person.name);
}

/** From the start page, signs in as `person` with `password` (theirs unless given). */
export async function signsIn(page: Page, person: Person, password = person.password) {
  await page.goto('/');
  await settles(page);
  if (!(await field(page, PASSWORD).isVisible())) await presses(page, SIGN_IN);
  // A live sign-in form can redraw itself as it connects, wiping what was typed; let it.
  await page.waitForLoadState('networkidle').catch(() => {});
  await fills(page, EMAIL, person.email);
  await fills(page, PASSWORD, password);
  await page.getByRole('button', { name: SIGN_IN }).filter({ visible: true }).first().click();
  // Signed in, the sign-in form goes; refused, it stays, and the page says why.
  await field(page, PASSWORD).waitFor({ state: 'hidden', timeout: 5_000 }).catch(() => {});
  await settles(page);
}

/** Signs out, from the menu of the page they are on, or else from the start page. */
export async function signsOut(page: Page) {
  const out = page.getByRole('link', { name: SIGN_OUT }).or(page.getByRole('button', { name: SIGN_OUT })).filter({ visible: true }).first();
  if (!(await out.isVisible())) {
    await page.goto('/');
    await settles(page);
  }
  await out.click();
  await settles(page);
  // Asked "are you sure?", they say yes.
  const again = page.getByRole('button', { name: SIGN_OUT }).filter({ visible: true }).first();
  if (await again.isVisible()) {
    await again.click();
    await settles(page);
  }
}

/** On the sign-in page: an email and a password field and a way to sign in. */
export async function onTheSignInPage(page: Page) {
  await expect(field(page, PASSWORD)).toBeVisible();
  await expect(page.getByRole('button', { name: SIGN_IN }).filter({ visible: true }).first()).toBeVisible();
}

/** The page says `words`, anywhere. */
export async function told(page: Page, words: string | RegExp) {
  await expect(page.getByText(words).filter({ visible: true }).first()).toBeVisible();
}
