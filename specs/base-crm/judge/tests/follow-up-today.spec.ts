// Follow up and get through today. Starts on the seed, signed in as Maya.
//
// One test per stage of journeys/follow-up-today.yml, in its order.
import { expect, test, type Page } from '@playwright/test';
import { maya } from '../world';
import { journey } from '../steps/walk';
import * as contacts from '../steps/contacts';
import { day, main, section, settles } from '../steps/page';

/** Maya's home page: the start page, signed in. */
async function home(page: Page) {
  await page.goto('/');
  await settles(page);
}

const stage = journey('seed');

test('sets-a-follow-up', stage(async ({ maya: page }) => {
  await contacts.opensTheContact(page, 'Tom Becker');
  await contacts.setsAFollowUp(page, 'Send quote', day(0).iso, maya);
  await contacts.onTheContact(page, 'Tom Becker');
  await contacts.seesFollowUpOpen(page, 'Send quote');
}));

test('today-view', stage(async ({ maya: page }) => {
  await home(page);
  await expect(main(page).getByRole('heading', { name: /^\s*Due today/i }).first()).toBeVisible();
  await expect(main(page).getByRole('heading', { name: /^\s*Overdue/i }).first()).toBeVisible();
  await expect(main(page).getByRole('heading', { name: /^\s*My open deals/i }).first()).toBeVisible();
  const dueToday = await section(page, 'Due today');
  expect(dueToday).toContain('Send quote');
  expect(dueToday).toContain('Send proposal revisions');
  expect(await section(page, 'Overdue')).toContain('Call Tom about budget');
  expect(await section(page, 'My open deals')).toContain('Bakery rebrand');
  await expect(main(page).getByText('Book kickoff')).toHaveCount(0);
}));

test('done', stage(async ({ maya: page }) => {
  // Ticked off from the home page when it offers a way, else from Tom's page.
  await home(page);
  if (!(await contacts.ticksOff(page, 'Send quote'))) {
    await contacts.opensTheContact(page, 'Tom Becker');
    expect(await contacts.ticksOff(page, 'Send quote'), 'a way to tick off Send quote').toBe(true);
  }
  await home(page);
  await expect(main(page).getByText('Send quote')).toHaveCount(0);
  await contacts.opensTheContact(page, 'Tom Becker');
  await contacts.seesFollowUpDone(page, 'Send quote');
}));
