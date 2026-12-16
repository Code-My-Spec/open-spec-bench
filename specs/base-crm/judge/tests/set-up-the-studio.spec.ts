// Set up the studio and the team. Starts on an empty database.
//
// One test per stage of journeys/set-up-the-studio.yml, in its order.
import { expect, test } from '@playwright/test';
import { maya, sam, studio as studioName } from '../world';
import { journey } from '../steps/walk';
import * as studio from '../steps/studio';
import * as contacts from '../steps/contacts';

const links: Record<string, string> = {};

const stage = journey('empty');

// Its subject is the first run, so it starts on an empty app however the walk is seeded.
test('registers', stage(async (w) => {
  const page = (w.shown = w.maya);
  await studio.registers(page, maya);
  await studio.seesTheStudio(page);
  await contacts.opensContacts(page);
  await studio.told(page, 'No contacts yet');
}, 'empty'));

test('adds-a-teammate', stage(async (w) => {
  const page = (w.shown = w.maya);
  await studio.addsATeammate(page, sam);
  await studio.opensTheTeam(page);
  await studio.seesOnTheTeam(page, maya);
  await studio.seesOnTheTeam(page, sam);
}));

// Sam signs in himself, so no one is signed in first.
test('teammate-signs-in-and-out', stage(async (w) => {
  const sams = (w.shown = w.sam);
  await studio.signsIn(sams, sam, 'not-the-password');
  await studio.told(sams, 'Invalid email or password');
  await studio.signsIn(sams, sam);
  await expect(sams.getByText(studioName, { exact: true }).first()).toBeVisible();
  await contacts.opensContacts(sams);
  links.contacts = sams.url();
  await studio.signsOut(sams);
  await sams.goto(links.contacts);
  await studio.onTheSignInPage(sams);
}, { signedIn: [] }));
