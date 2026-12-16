// Move a deal along the pipeline. Starts on the seed, signed in as Maya.
//
// One test per stage of journeys/move-a-deal.yml, in its order.
import { expect, test } from '@playwright/test';
import { journey } from '../steps/walk';
import * as deals from '../steps/deals';
import { day, main } from '../steps/page';

const stage = journey('seed');

test('advances', stage(async ({ maya: page }) => {
  await deals.opensTheDeal(page, 'Priya Shah', 'Bakery rebrand');
  await deals.movesTo(page, 'Negotiation');
  await deals.atStage(page, 'Negotiation');
}));

test('wins', stage(async ({ maya: page }) => {
  await deals.opensTheDeal(page, 'Priya Shah', 'Bakery rebrand');
  await deals.movesTo(page, 'Won');
  await deals.atStage(page, 'Won');
  await expect(main(page).getByText(day(0).shown).first()).toBeVisible();
}));

test('loses', stage(async ({ maya: page }) => {
  await deals.opensTheDeal(page, 'Tom Becker', 'Kestrel spring campaign');
  await deals.movesTo(page, 'Lost');
  await deals.atStage(page, 'Lost');
}));
