// Contacts and companies, and the notes and follow-ups on a contact's page.
import { expect, type Locator, type Page } from '@playwright/test';
import { sheet } from './sheet';
import { asRead, choose, confirms, entries, entry, field, fieldsIn, fills, formAsking, goesTo, type Kind, main, openForm, opensTheForm, presses, SAVE, saves, settles, wordsOf } from './page';
import { type Person } from '../world';

// Words the brief does not give; see the README.
export const CONTACTS = sheet('contacts.CONTACTS', /^\s*contacts\s*$/i);
export const COMPANIES = sheet('contacts.COMPANIES', /^\s*companies\s*$/i);
// "Add a person", where the app calls its contacts people: looked for only on the contacts list.
const ADD_CONTACT = sheet('contacts.ADD_CONTACT', /^\s*(add|new|create)( a| new)? (contact|person)/i);
const ADD_COMPANY = sheet('contacts.ADD_COMPANY', /^\s*(add|new|create)( a| new)? company/i);
const EDIT = sheet('contacts.EDIT', /^\s*edit\b/i);
const DELETE = sheet('contacts.DELETE', /^\s*delete\b/i);
const DELETE_CONTACT = sheet('contacts.DELETE_CONTACT', /^\s*delete (this |the )?(contact|person)\s*$/i);
const SEARCH = sheet('contacts.SEARCH', /search|find|filter/i);
export const NAME = sheet('contacts.NAME', /^\s*(full |company )?name\s*$/i);
const EMAIL = sheet('contacts.EMAIL', /^\s*e-?mail( address)?\s*$/i);
const PHONE = sheet('contacts.PHONE', /^\s*(phone|telephone)( number)?\s*$/i);
const COMPANY = sheet('contacts.COMPANY', /^\s*(company|business|organi[sz]ation)\s*$/i);
const WEBSITE = sheet('contacts.WEBSITE', /^\s*(website|web site|site|url|web address)\s*$/i);
const NOTE = sheet('contacts.NOTE', /^\s*((add a |new )?note|text|body)\s*$/i);
const ADD_NOTE = sheet('contacts.ADD_NOTE', /^\s*(add|save|new|log|write)( a| the)? note\s*$/i);
const FOLLOW_UP = sheet('contacts.FOLLOW_UP', /^\s*(follow-? ?up|task|to-?do|what to do|what|description|title|summary)\s*$/i);
const ADD_FOLLOW_UP = sheet('contacts.ADD_FOLLOW_UP', /^\s*(add|new)( a)? (follow-? ?up|task)/i);
const DUE = sheet('contacts.DUE', /\bdue\b/i);
// In the form that adds a follow-up, when no field there says "due" or names the follow-up as above.
const WHAT = sheet('contacts.WHAT', /^\s*what\b|promis/i);
const WHEN = sheet('contacts.WHEN', /^\s*(date|when|by)\b/i);
const FREE_TEXT = 'textarea, input:not([type]), input[type=text]';
const ASSIGNEE = sheet('contacts.ASSIGNEE', /assign|who|owner|teammate/i);
const TICK = sheet('contacts.TICK', /\b(done|complete|tick|finish)/i);
// A form whose button says only "Add" is the contact's or the company's by what it asks, or by its heading.
const A_CONTACT: Kind = { fields: [EMAIL, PHONE], heading: /\bcontacts?\b/i };
const A_COMPANY: Kind = { fields: [WEBSITE], heading: /\bcompan(y|ies)\b/i };

export type Contact = { name?: string; email?: string; phone?: string; company?: string };

/** Opens the contacts list from the menu. */
// An app may call its contacts "People": that link is theirs when another link can only mean the team.
const PEOPLE = sheet('contacts.PEOPLE', /^\s*people\s*$/i);
const TEAM_ONLY = sheet('contacts.TEAM_ONLY', /^\s*(team|teammates|members|users)\s*$/i);
export async function opensContacts(page: Page) {
  const link = (words: RegExp) => page.getByRole('link', { name: asRead(words) }).filter({ visible: true }).first();
  if (!(await link(CONTACTS).isVisible()) && !(await link(PEOPLE).isVisible())) {
    await page.goto('/');
    await settles(page);
  }
  const people = !(await link(CONTACTS).isVisible()) && (await link(PEOPLE).isVisible()) && (await link(TEAM_ONLY).isVisible());
  await goesTo(page, people ? PEOPLE : CONTACTS);
}

/** Opens the new-contact form from the contacts list. */
export async function opensTheNewContactForm(page: Page) {
  await opensContacts(page);
  const form = await opensTheForm(page, ADD_CONTACT, NAME, page, A_CONTACT);
  await expect(field(form, NAME)).toBeVisible();
  return form;
}

/** On a contact form (`form`, or the one on the page), types what `contact` gives (leaving the rest as it is) and saves. */
export async function savesTheContact(page: Page, contact: Contact, form: Page | Locator = page) {
  if (contact.name !== undefined) await fills(form, NAME, contact.name);
  if (contact.email !== undefined) await fills(form, EMAIL, contact.email);
  if (contact.phone !== undefined) await fills(form, PHONE, contact.phone);
  if (contact.company !== undefined) await fills(form, COMPANY, contact.company);
  await saves(field(form, NAME));
}

/** Adds a contact from the contacts list. */
export async function addsAContact(page: Page, contact: Contact) {
  await savesTheContact(page, contact, await opensTheNewContactForm(page));
}

/** Opens the page of the contact named `name` from the contacts list. */
export async function opensTheContact(page: Page, name: string) {
  await opensContacts(page);
  await main(page).getByRole('link', { name, exact: true }).first().click();
  await settles(page);
  await onTheContact(page, name);
}

/** On the page of the contact named `name`. */
export async function onTheContact(page: Page, name: string) {
  await expect(page.getByRole('heading', { name, exact: true }).first()).toBeVisible();
}

/**
 * Where the contact named `name` offers the control named `words`: their page
 * (the one they are on), or else their entry on the contacts list.
 */
async function offering(page: Page, name: string, words: RegExp) {
  const named = asRead(words);
  const control = (scope: Locator) => scope.getByRole('button', { name: named }).or(scope.getByRole('link', { name: named }));
  if (await control(main(page)).first().isVisible()) return main(page);
  await opensContacts(page);
  const listed = entry(main(page), name);
  return (await control(listed).first().isVisible()) ? listed : main(page);
}

/**
 * On the page of the contact named `name` with no Edit to press, the form that
 * edits them, open already: it shows their name and saves.
 */
async function openEditForm(page: Page, name: string) {
  const forms = page.locator('form').filter({ visible: true })
    .filter({ has: fieldsIn(page, NAME).filter({ visible: true }) })
    .filter({ has: page.getByRole('button', { name: SAVE }) });
  for (let i = 0, n = await forms.count(); i < n; i++)
    if ((await field(forms.nth(i), NAME).inputValue().catch(() => '')).trim() === name) return forms.nth(i);
  return null;
}

/**
 * From the page of the contact named `name` (or their entry on the list), edits
 * them, and is back on their page. A page that offers no Edit but shows their
 * edit form already open is edited there.
 */
export async function editsTheContact(page: Page, name: string, contact: Contact) {
  const edit = asRead(EDIT);
  const offered = main(page).getByRole('button', { name: edit }).or(main(page).getByRole('link', { name: edit })).first();
  const open = (await offered.isVisible()) ? null : await openEditForm(page, name);
  if (open) await savesTheContact(page, contact, open);
  else {
    await presses(page, EDIT, await offering(page, name, EDIT));
    await savesTheContact(page, contact);
  }
  // Saved, the app may show the list rather than their page; they open theirs.
  if (!(await page.getByRole('heading', { name, exact: true }).first().isVisible())) await opensTheContact(page, name);
}

/** From the page of the contact named `name` (or their entry on the list), deletes them, saying yes if asked; returns whether they were asked. */
export async function deletesTheContact(page: Page, name: string) {
  const scope = await offering(page, name, DELETE);
  const named = (name: RegExp) => scope.getByRole('button', { name }).or(scope.getByRole('link', { name }));
  // A page may offer other deletes too (each follow-up's): the one that says whom it deletes is theirs.
  const theirs = named(DELETE_CONTACT).filter({ visible: true }).first();
  return confirms(page, (await theirs.isVisible()) ? theirs : named(DELETE).first());
}

/** Types `words` into the contacts list's search. */
export async function searches(page: Page, words: string) {
  await opensContacts(page);
  const box = page.getByRole('searchbox').or(page.getByRole('textbox', { name: SEARCH })).filter({ visible: true }).first();
  await box.fill(words);
  await box.press('Enter');
  await settles(page);
}

/** The list on the page has exactly `names`, in any order. */
export async function listsExactly(page: Page, names: string[]) {
  for (const name of names) await expect(entry(main(page), name)).toBeVisible();
  await expect(entries(main(page))).toHaveCount(names.length);
}

/** Opens the companies list from the menu. */
export const opensCompanies = (page: Page) => goesTo(page, COMPANIES);

/** Whether there is a companies list, in the menu of the page they are on or the start page's, and it offers a way to add one. */
export async function canAddACompany(page: Page) {
  const companies = page.getByRole('link', { name: asRead(COMPANIES) }).filter({ visible: true }).first();
  if (!(await companies.isVisible())) {
    await page.goto('/');
    await settles(page);
    if (!(await companies.isVisible())) return false;
  }
  await opensCompanies(page);
  const name = asRead(ADD_COMPANY);
  if (await page.getByRole('link', { name }).or(page.getByRole('button', { name })).filter({ visible: true }).first().isVisible()) return true;
  return (await openForm(page, ADD_COMPANY, NAME, A_COMPANY)) !== null;
}

/** Whether the last new-company form asked for a website. */
export let askedForAWebsite = false;

/** Adds a company from the companies list; `websiteIfAsked` leaves the website out when the form has no field for it. */
export async function addsACompany(page: Page, name: string, website: string, { websiteIfAsked = false } = {}) {
  await opensCompanies(page);
  const form = await opensTheForm(page, ADD_COMPANY, NAME, page, A_COMPANY);
  await fills(form, NAME, name);
  askedForAWebsite = await field(form, WEBSITE).isVisible();
  if (!websiteIfAsked || askedForAWebsite) await fills(form, WEBSITE, website);
  await saves(field(form, NAME));
}

/**
 * Opens the company named `name` from the companies list; or, when the app has
 * no companies list in the menu of the page they are on or the start page's,
 * by the link of its name on the contacts list, or else on the page of a
 * contact listed with it.
 */
export async function opensTheCompany(page: Page, name: string) {
  const companies = page.getByRole('link', { name: asRead(COMPANIES) }).filter({ visible: true }).first();
  if (!(await companies.isVisible())) {
    await page.goto('/');
    await settles(page);
  }
  if (await companies.isVisible()) await opensCompanies(page);
  else {
    await opensContacts(page);
    const named = main(page).getByRole('link', { name, exact: true }).filter({ visible: true }).first();
    if (!(await named.isVisible())) {
      await entry(main(page), name).getByRole('link').filter({ hasNotText: name }).first().click();
      await settles(page);
    }
  }
  await main(page).getByRole('link', { name, exact: true }).first().click();
  await settles(page);
  await expect(page.getByRole('heading', { name, exact: true }).first()).toBeVisible();
}

/** On a contact's page, writes the note `body`. */
export async function writesANote(page: Page, body: string) {
  const box = await noteBox(page);
  await choose(box, body);
  await saves(box);
}

/**
 * The note's field: one labelled as a note, or else, when there is none, the
 * only free-text field of the form whose own button adds a note ("Add note"),
 * whatever its label says ("What was said?").
 */
async function noteBox(page: Page): Promise<Locator> {
  if (await field(page, NOTE).isVisible()) return field(page, NOTE);
  const form = page.locator('form').filter({ visible: true })
    .filter({ has: page.getByRole('button', { name: asRead(ADD_NOTE) }) }).first();
  return ((await form.isVisible()) && (await onlyOne(form, FREE_TEXT))) || field(page, NOTE);
}

/**
 * How a picker offers the person signed in, when it does not offer them by
 * `name`: "Me" or "You", or the name with a mark after it ("Maya Hollis (you)").
 * Null when the picker offers the name as it is, or is not a picker.
 */
async function asOffered(picker: Locator, name: string): Promise<string | null> {
  if ((await picker.evaluate((el) => el.tagName.toLowerCase())) !== 'select') return null;
  const offered = (await picker.locator('option').allTextContents()).map((o) => o.trim());
  if (offered.includes(name)) return null;
  return offered.find((o) => o.startsWith(name)) ?? offered.find((o) => /^(me|myself|you|yourself)$/i.test(o)) ?? null;
}

/** On a contact's page, sets the follow-up `what`, due on `due` (as typed into a date field), for `who` (themselves when not given). */
export async function setsAFollowUp(page: Page, what: string, due: string, who?: Person) {
  // The follow-up form is the one asking a due date: another form open on the page (a deal's "Title") is not it.
  const dueForm = formAsking(page, DUE);
  const offered = main(page).getByRole('link', { name: asRead(ADD_FOLLOW_UP) }).or(main(page).getByRole('button', { name: asRead(ADD_FOLLOW_UP) })).filter({ visible: true }).first();
  const pressing = !(await dueForm.isVisible()) && (!(await field(page, FOLLOW_UP).isVisible()) || (await offered.isVisible()));
  // A form already open whose own button adds the follow-up is filled in, not sent empty by that button.
  const open = pressing ? await addingForm(page) : null;
  if (pressing && !open) await presses(page, ADD_FOLLOW_UP, main(page));
  const adding = (await dueForm.isVisible()) ? null : open ?? (await addingForm(page));
  const form = (await dueForm.isVisible()) ? dueForm : adding ?? page;
  const text = adding ? await followUpText(adding) : field(form, FOLLOW_UP);
  await choose(text, what);
  await choose(adding ? await followUpDate(adding) : field(form, DUE), due);
  if (who) {
    const assignee = field(form, ASSIGNEE);
    if (await assignee.isVisible()) await choose(assignee, (await asOffered(assignee, who.name)) ?? who.name);
  }
  await saves(text);
}

/**
 * When no field on the page says "due", the form open on the page whose own
 * button adds a follow-up ("Add follow-up") and that has a field to type in:
 * where the follow-up's fields are found. Null when there is none.
 */
async function addingForm(page: Page): Promise<Locator | null> {
  if (await field(page, DUE).isVisible()) return null;
  const form = page.locator('form').filter({ visible: true })
    .filter({ has: page.getByRole('button', { name: asRead(ADD_FOLLOW_UP) }) })
    .filter({ has: page.locator(FREE_TEXT).filter({ visible: true }) }).first();
  return (await form.isVisible()) ? form : null;
}

/** The one visible field in `form` that `css` picks, or null when there is not exactly one. */
async function onlyOne(form: Locator, css: string): Promise<Locator | null> {
  const shown = form.locator(css).filter({ visible: true });
  return (await shown.count()) === 1 ? shown.first() : null;
}

/** In the follow-up's form: its follow-up words, else a field asking what (was promised), else its only free-text field. */
async function followUpText(form: Locator): Promise<Locator> {
  for (const words of [FOLLOW_UP, WHAT]) if (await field(form, words).isVisible()) return field(form, words);
  return (await onlyOne(form, FREE_TEXT)) ?? field(form, FOLLOW_UP);
}

/** In the follow-up's form: a field saying due, else one saying date, when or by, else its only date field. */
async function followUpDate(form: Locator): Promise<Locator> {
  for (const words of [DUE, WHEN]) if (await field(form, words).isVisible()) return field(form, words);
  return (await onlyOne(form, 'input[type=date]')) ?? field(form, DUE);
}

/** The follow-up `what` on this page is open: it says so, or offers to tick it off. */
export async function seesFollowUpOpen(page: Page, what: string) {
  const it = entry(main(page), what);
  const offersTick = it.getByRole('button', { name: TICK }).or(it.getByRole('checkbox', { checked: false }));
  if (await offersTick.first().isVisible()) return;
  expect(await wordsOf(it)).toMatch(/\bopen\b/i);
}

/** The follow-up `what` on this page is done: its box is ticked, or it says so. */
export async function seesFollowUpDone(page: Page, what: string) {
  const it = entry(main(page), what);
  await expect(it).toBeVisible();
  if (await it.getByRole('checkbox', { checked: true }).first().isVisible()) return;
  expect(await wordsOf(it)).toMatch(/\b(done|completed|ticked off)\b/i);
}

/** Ticks off the follow-up `what` from the entry that lists it on this page; returns false when that entry offers no way. */
export async function ticksOff(page: Page, what: string): Promise<boolean> {
  const it = entry(main(page), what);
  const box = it.getByRole('checkbox', { checked: false });
  // Its control is in it, or in the form that follows it on the same line.
  const next = it.locator('xpath=following-sibling::form[1]');
  const button = it.getByRole('button', { name: TICK }).or(it.getByRole('link', { name: TICK })).or(next.getByRole('button', { name: TICK }));
  if (await box.first().isVisible()) await box.first().check();
  else if (await button.first().isVisible()) await button.first().click();
  else return false;
  await settles(page);
  return true;
}
