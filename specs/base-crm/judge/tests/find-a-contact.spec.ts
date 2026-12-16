// Find a contact. Starts on the seed, signed in as Maya.
//
// One test per stage of journeys/find-a-contact.yml, in its order.
import { test } from '@playwright/test';
import { journey } from '../steps/walk';
import * as contacts from '../steps/contacts';
import * as studio from '../steps/studio';

const stage = journey('seed');

test('by-part-of-a-name', stage(async ({ maya: page }) => {
  await contacts.searches(page, 'pri');
  await contacts.listsExactly(page, ['Priya Shah']);
}));

test('no-match', stage(async ({ maya: page }) => {
  await contacts.searches(page, 'zzz');
  await studio.told(page, 'No contacts match');
}));
