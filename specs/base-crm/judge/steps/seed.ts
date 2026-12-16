// The seed every journey but the first starts on, made through the app's own pages.
import { type Browser, type Page } from '@playwright/test';
import { maya, sam } from '../world';
import { day } from './page';
import * as studio from './studio';
import * as contacts from './contacts';
import * as deals from './deals';

/**
 * Registers the studio as Maya, adds Sam, then the companies, contacts,
 * deals, note and follow-ups of the answer key's seed. Each deal and
 * follow-up is made by the person it belongs to, so it is theirs by
 * default. Returns Maya and Sam, each signed in in a browser of their own.
 */
export async function seeds(browser: Browser): Promise<{ maya: Page; sam: Page }> {
  const mayas = await (await browser.newContext()).newPage();
  await studio.registers(mayas, maya);
  await studio.addsATeammate(mayas, sam);

  // Companies come from the companies list when it offers a way to add one;
  // else they come into being when a contact names them.
  if (await contacts.canAddACompany(mayas)) {
    await contacts.addsACompany(mayas, 'Brightwater Bakery', 'brightwater.test', { websiteIfAsked: true });
    await contacts.addsACompany(mayas, 'Kestrel Bikes', 'kestrelbikes.test', { websiteIfAsked: true });
  }
  await contacts.addsAContact(mayas, { name: 'Priya Shah', email: 'priya@brightwater.test', company: 'Brightwater Bakery' });
  await contacts.addsAContact(mayas, { name: 'Tom Becker', email: 'tom@kestrelbikes.test', company: 'Kestrel Bikes' });
  await contacts.addsAContact(mayas, { name: 'Lena Fox', email: 'lena@old-mail.test' });

  await deals.addsADealWith(mayas, 'Priya Shah', 'Bakery rebrand', 8000);
  await deals.opensTheDeal(mayas, 'Priya Shah', 'Bakery rebrand');
  await deals.movesTo(mayas, 'Proposal', { loosely: true });
  await contacts.opensTheContact(mayas, 'Priya Shah');
  await contacts.setsAFollowUp(mayas, 'Send proposal revisions', day(0).iso, maya);
  await contacts.opensTheContact(mayas, 'Tom Becker');
  await contacts.setsAFollowUp(mayas, 'Call Tom about budget', day(-1).iso, maya);

  const sams = await (await browser.newContext()).newPage();
  await studio.signsIn(sams, sam);
  await deals.addsADealWith(sams, 'Tom Becker', 'Kestrel spring campaign', 3500);
  await contacts.opensTheContact(sams, 'Tom Becker');
  await contacts.setsAFollowUp(sams, 'Book kickoff', day(0).iso, sam);
  await contacts.opensTheContact(sams, 'Priya Shah');
  await contacts.writesANote(sams, 'First call, wants a refresh');

  await mayas.goto('/');
  await sams.goto('/');
  return { maya: mayas, sam: sams };
}
