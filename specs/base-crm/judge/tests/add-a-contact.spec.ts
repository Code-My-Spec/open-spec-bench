// Add a contact. Starts on the seed, signed in as Maya.
//
// One test per stage of journeys/add-a-contact.yml, in its order.
import { expect, test } from '@playwright/test';
import { journey } from '../steps/walk';
import * as contacts from '../steps/contacts';
import * as studio from '../steps/studio';
import { main } from '../steps/page';

const seeded = ['Priya Shah', 'Tom Becker', 'Lena Fox'];

const stage = journey('seed');

test('refused-without-a-name', stage(async ({ maya: page }) => {
  await contacts.opensTheNewContactForm(page);
  await contacts.savesTheContact(page, {});
  await studio.told(page, /Name can['’]t be blank/);
  await contacts.opensContacts(page);
  await contacts.listsExactly(page, seeded);
}));

test('refused-as-a-duplicate', stage(async ({ maya: page }) => {
  await contacts.addsAContact(page, { name: 'P. Shah', email: 'priya@brightwater.test' });
  await studio.told(page, 'A contact with this email already exists');
  await contacts.opensContacts(page);
  await contacts.listsExactly(page, seeded);
}));

test('saved', stage(async ({ maya: page }) => {
  await contacts.addsAContact(page, { name: 'Jo Lee', email: 'jo@lee.test', phone: '555-0100' });
  await contacts.onTheContact(page, 'Jo Lee');
  await expect(main(page).getByText('jo@lee.test').first()).toBeVisible();
  await expect(main(page).getByText('555-0100').first()).toBeVisible();
  await contacts.opensContacts(page);
  await contacts.listsExactly(page, [...seeded, 'Jo Lee']);
}));
