// Companies and their people. Starts on the seed, signed in as Maya.
//
// One test per stage of journeys/companies-and-their-people.yml, in its order.
import { expect, test } from '@playwright/test';
import { journey } from '../steps/walk';
import * as contacts from '../steps/contacts';
import { entry, main } from '../steps/page';

const stage = journey('seed');

test('adds-a-company', stage(async ({ maya: page }) => {
  // A company has a website; without the field the company is still saved, so the stages after can be walked.
  await contacts.addsACompany(page, 'Copper Kettle Cafe', 'copperkettle.test', { websiteIfAsked: true });
  expect.soft(contacts.askedForAWebsite, 'the new-company form asks for a website').toBe(true);
  await contacts.opensCompanies(page);
  await contacts.listsExactly(page, ['Brightwater Bakery', 'Kestrel Bikes', 'Copper Kettle Cafe']);
}));

test('links-a-contact', stage(async ({ maya: page }) => {
  await contacts.opensTheContact(page, 'Lena Fox');
  await contacts.editsTheContact(page, 'Lena Fox', { company: 'Copper Kettle Cafe' });
  await contacts.onTheContact(page, 'Lena Fox');
  await expect(main(page).getByText('Copper Kettle Cafe').first()).toBeVisible();
}));

test('company-page', stage(async ({ maya: page }) => {
  await contacts.opensTheCompany(page, 'Copper Kettle Cafe');
  await expect(entry(main(page), 'Lena Fox').or(main(page).getByRole('link', { name: 'Lena Fox' })).first()).toBeVisible();
  await contacts.opensTheCompany(page, 'Brightwater Bakery');
  await expect(entry(main(page), 'Priya Shah').or(main(page).getByRole('link', { name: 'Priya Shah' })).first()).toBeVisible();
}));
