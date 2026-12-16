// See the pipeline. Starts on the seed, signed in as Maya.
//
// One test per stage of journeys/see-the-pipeline.yml, in its order.
import { expect, test } from '@playwright/test';
import { journey } from '../steps/walk';
import * as deals from '../steps/deals';
import { entry, main, money } from '../steps/page';

const aTotal = /\$\s?\d/;

const stage = journey('seed');

test('board', stage(async ({ maya: page }) => {
  await deals.opensThePipeline(page);
  const lead = await deals.column(page, 'Lead');
  const proposal = await deals.column(page, 'Proposal');
  const negotiation = await deals.column(page, 'Negotiation');
  expect(proposal).toContain('Bakery rebrand');
  expect(proposal).toMatch(money(8000));
  expect(lead).toContain('Kestrel spring campaign');
  expect(lead).toMatch(money(3500));
  expect(negotiation, 'Negotiation shows a total').toMatch(aTotal);
}));

test('closed-deals-off-the-board', stage(async ({ maya: page }) => {
  await deals.opensTheDeal(page, 'Priya Shah', 'Bakery rebrand');
  await deals.movesTo(page, 'Won');
  await deals.opensTheDeal(page, 'Tom Becker', 'Kestrel spring campaign');
  await deals.movesTo(page, 'Lost');
  await deals.opensThePipeline(page);
  await expect(main(page).getByText('Bakery rebrand')).toHaveCount(0);
  await expect(main(page).getByText('Kestrel spring campaign')).toHaveCount(0);
  await deals.opensClosed(page);
  for (const title of ['Bakery rebrand', 'Kestrel spring campaign'])
    await expect(entry(main(page), title).or(main(page).getByRole('link', { name: title })).first()).toBeVisible();
}));
