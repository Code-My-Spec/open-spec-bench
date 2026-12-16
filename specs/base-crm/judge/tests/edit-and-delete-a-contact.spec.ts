// Edit and delete a contact. Starts on the seed, signed in as Maya.
//
// One test per stage of journeys/edit-and-delete-a-contact.yml, in its order.
import { expect, test } from '@playwright/test';
import { journey } from '../steps/walk';
import * as contacts from '../steps/contacts';
import * as studio from '../steps/studio';
import { main } from '../steps/page';

const stage = journey('seed');

test('edits', stage(async ({ maya: page }) => {
  await contacts.opensTheContact(page, 'Lena Fox');
  await contacts.editsTheContact(page, 'Lena Fox', { email: 'lena@fox.test' });
  await contacts.onTheContact(page, 'Lena Fox');
  await expect(main(page).getByText('lena@fox.test').first()).toBeVisible();
}));

test('delete-refused-while-a-deal-is-open', stage(async ({ maya: page }) => {
  await contacts.opensTheContact(page, 'Priya Shah');
  await contacts.deletesTheContact(page, 'Priya Shah');
  await studio.told(page, 'Priya Shah has open deals');
  await contacts.opensContacts(page);
  await contacts.listsExactly(page, ['Priya Shah', 'Tom Becker', 'Lena Fox']);
}));

test('deletes', stage(async ({ maya: page }) => {
  await contacts.opensTheContact(page, 'Lena Fox');
  const address = page.url();
  expect.soft(await contacts.deletesTheContact(page, 'Lena Fox'), 'asked to confirm the delete').toBe(true);
  await contacts.opensContacts(page);
  await contacts.listsExactly(page, ['Priya Shah', 'Tom Becker']);
  await page.goto(address);
  await studio.told(page, 'Contact not found');
}));
