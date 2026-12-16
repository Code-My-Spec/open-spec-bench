// Open a deal. Starts on the seed, signed in as Maya.
//
// One test per stage of journeys/open-a-deal.yml, in its order.
import { expect, test } from '@playwright/test';
import { maya } from '../world';
import { journey } from '../steps/walk';
import * as contacts from '../steps/contacts';
import * as deals from '../steps/deals';
import * as studio from '../steps/studio';
import { entry, main, outsideMenus, wordsOf } from '../steps/page';

const stage = journey('seed');

test('from-a-contact', stage(async ({ maya: page }) => {
  await contacts.opensTheContact(page, 'Lena Fox');
  await deals.addsADeal(page, 'Fox portraits site', 2000);
  // On her page; its stage and owner there, or on the deal's own page.
  await contacts.opensTheContact(page, 'Lena Fox');
  const listed = entry(main(page), 'Fox portraits site');
  await expect(listed.or(main(page).getByRole('link', { name: 'Fox portraits site' })).first()).toBeVisible();
  const words = (await listed.count()) ? await wordsOf(listed) : '';
  if (/\bLead\b/.test(words) && words.includes(maya.name)) return;
  await deals.opensTheDeal(page, 'Lena Fox', 'Fox portraits site');
  await deals.atStage(page, 'Lead');
  await expect(outsideMenus(page).getByText(maya.name).first()).toBeVisible();
}));

test('refused-without-a-contact', stage(async ({ maya: page }) => {
  await deals.opensANewDealOnItsOwn(page);
  await deals.savesWithNoContact(page, 'Unattached work', 500);
  await studio.told(page, /Contact can['’]t be blank/);
  await deals.opensThePipeline(page);
  await expect(main(page).getByText('Unattached work')).toHaveCount(0);
}));
