// Log a note on a contact. Starts on the seed, signed in as Maya.
//
// One test per stage of journeys/log-a-note.yml, in its order.
import { expect, test, type Page } from '@playwright/test';
import { maya, sam } from '../world';
import { journey } from '../steps/walk';
import * as contacts from '../steps/contacts';
import { day, entry, main } from '../steps/page';

const note = 'Wants logo by March, hates green';
const seededNote = 'First call, wants a refresh';

/** On this page, `newer` is listed above `older`. */
async function above(page: Page, newer: string, older: string) {
  const top = async (text: string) => (await main(page).getByText(text).first().boundingBox())!.y;
  expect(await top(newer)).toBeLessThan(await top(older));
}

const stage = journey('seed');

test('adds-a-note', stage(async (w) => {
  const page = (w.shown = w.maya);
  await contacts.opensTheContact(page, 'Priya Shah');
  await contacts.writesANote(page, note);
  await contacts.onTheContact(page, 'Priya Shah');
  const it = entry(main(page), note);
  await expect(it).toContainText(maya.name);
  await expect(it).toContainText(day(0).shown);
  await above(page, note, seededNote);
}));

test('seen-by-the-team', stage(async (w) => {
  const sams = (w.shown = w.sam);
  await contacts.opensTheContact(sams, 'Priya Shah');
  await expect(entry(main(sams), note)).toContainText(maya.name);
  await expect(entry(main(sams), seededNote)).toContainText(sam.name);
  await above(sams, note, seededNote);
}, { signedIn: [sam] }));
