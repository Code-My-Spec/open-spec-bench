// How a person finds and works things on any page: by the words on it.
import { expect, type Locator, type Page, type Request } from '@playwright/test';
import { added, sheet } from './sheet';

/** The page's content: its `main` landmark, or the whole body on a page that has none. */
export const main = (page: Page) => page.locator('main, [role=main], body:not(:has(main, [role=main]))').first();

/** The page's content outside its menus. */
export const outsideMenus = (page: Page) => main(page).locator(':not(nav):not(nav *):not(header):not(header *)');

/** The words a save button may say; the brief names none. */
export const SAVE = sheet('page.SAVE', /^\s*(save|add|create|submit|update|move|set up|register|sign up|continue|next|get started)\b/i);

/**
 * `words` as a person reads them on a page: a label may end in a colon or a
 * required-field star ("Email:", "Name *") or a hint in brackets
 * ("Company (optional)"), and a link or button may start with a plus or other
 * mark ("+ New contact").
 */
export function asRead(words: RegExp): RegExp {
  const both = added.get(words.source);
  if (both) return new RegExp(`(?:${asRead(both.known).source})|^\\W*${both.theirs}(\\s*\\([^)]*\\))?[\\s:*]*$`, words.flags);
  const source = words.source.replace(/^\^(\\s\*)?/, '^\\W*').replace(/(\\s\*)?\$$/, '(\\s*\\([^)]*\\))?[\\s:*]*$');
  return new RegExp(source, words.flags);
}

/**
 * Waits for whatever a press set going to finish loading. With SETTLE=idle it
 * also waits for the network to go quiet: slower, for an app whose pages
 * keep loading after they are shown.
 */
export async function settles(page: Page) {
  await page.waitForLoadState('load');
  await liveSettles(page);
  if (process.env.SETTLE === 'idle') await page.waitForLoadState('networkidle').catch(() => {});
}

// A live page (Phoenix LiveView) answers a press over its socket, not by a
// load: it takes typing only once connected, and a link or button it handles
// is done when it says its page load or its press is over. A page that
// writes a new document over itself (document.open) drops every listener on
// its window but keeps the window: the listeners are put back, and what they
// heard before is forgotten, so the wait is on the page as it is now.
function tracksLiveLoading() {
  const w = window as unknown as { __walkLive?: { loading: boolean; heard: boolean }; __walkTrack?: () => void };
  w.__walkTrack = tracksLiveLoading;
  if (w.__walkLive) {
    w.__walkLive.heard = false;
    dispatchEvent(new Event('walk:listening'));
    if (w.__walkLive.heard) return;
  }
  const live = (w.__walkLive = { loading: false, heard: false });
  addEventListener('phx:page-loading-start', () => (live.loading = true));
  addEventListener('phx:page-loading-stop', () => (live.loading = false));
  addEventListener('walk:listening', () => (live.heard = true));
}
const tracked = new WeakSet<Page>();

/** On a live page, waits (up to 5 s) for it to be connected and done with the last press; any other page is done already. */
async function liveSettles(page: Page) {
  if (!tracked.has(page)) {
    tracked.add(page);
    await page.addInitScript(tracksLiveLoading);
  }
  for (let tries = 0; tries < 3; tries++) {
    await page.evaluate(tracksLiveLoading).catch(() => {});
    const settled = await page
      .waitForFunction(() => {
        const live = document.querySelector('[data-phx-main]');
        if (!live) return true;
        const w = window as unknown as { __walkLive?: { loading: boolean }; __walkTrack?: () => void };
        w.__walkTrack?.();
        const loading = w.__walkLive?.loading;
        return !loading && live.classList.contains('phx-connected') &&
          !document.querySelector('.phx-click-loading, .phx-submit-loading, .phx-change-loading, .phx-keydown-loading, .phx-keyup-loading');
      }, undefined, { timeout: 5_000 })
      .then(() => true, (e) => !/destroyed|navigat/i.test(String(e)));
    if (settled) return;
    await page.waitForLoadState('load');
  }
}

/** The fields in `scope` whose accessible name matches `label`: text boxes, pickers, numbers, dates and passwords. */
export function fieldsIn(scope: Page | Locator, words: RegExp): Locator {
  const label = asRead(words);
  return scope
    .getByRole('textbox', { name: label })
    .or(scope.getByRole('combobox', { name: label }))
    .or(scope.getByRole('spinbutton', { name: label }))
    .or(scope.getByRole('searchbox', { name: label }))
    .or(scope.getByLabel(label));
}

/** The visible field in `scope` (the page, or one form on it) whose accessible name matches `label`: a text box, a picker, a number, a date or a password. */
export function field(scope: Page | Locator, words: RegExp): Locator {
  return fieldsIn(scope, words).filter({ visible: true }).first();
}

/** The visible form on the page that asks `label`: where a person fills the rest of what that form asks. */
export const formAsking = (page: Page, words: RegExp) =>
  page.locator('form').filter({ visible: true }).filter({ has: fieldsIn(page, words).filter({ visible: true }) }).first();

/** A save button that says only that it adds or saves, not what: "Add", "Save". */
const BARE = /^\W*(add|save|create|submit)[\s.!:*]*$/i;

/** What a form is for, when its button does not say: a field only that kind of form asks, or the words of its heading. */
export type Kind = { fields: RegExp[]; heading: RegExp };

/** The heading a form sits under: its own legend, label or heading, or else the nearest heading above it. */
const headingOf = (form: Element) => {
  const isHeading = (el: Element) => /^H[1-6]$/.test(el.tagName) || el.getAttribute('role') === 'heading';
  const own = form.getAttribute('aria-label') ?? form.querySelector('legend, h1, h2, h3, h4, h5, h6, [role=heading]')?.textContent;
  if (own) return own;
  for (let el: Element | null = form; el && el !== document.body; el = el.parentElement)
    for (let s = el.previousElementSibling; s; s = s.previousElementSibling) {
      if (isHeading(s)) return s.textContent ?? '';
      const inside = s.querySelectorAll('h1, h2, h3, h4, h5, h6, [role=heading]');
      if (inside.length) return inside[inside.length - 1].textContent ?? '';
    }
  return '';
};

/**
 * The form already open on the page that asks `label` and is for adding what
 * `adding` names: its own button says so ("Add contact"), or, given `kind`, its
 * button is a bare "Add" or "Save" and the form is that kind's by its fields or
 * heading (a form under "Contacts" asking a name and an email). Null when none is.
 */
export async function openForm(page: Page, adding: RegExp, label: RegExp, kind?: Kind): Promise<Locator | null> {
  const shown = page.locator('form').filter({ visible: true }).filter({ has: fieldsIn(page, label).filter({ visible: true }) });
  const own = shown.filter({ has: page.getByRole('button', { name: asRead(adding) }) }).first();
  if (await own.isVisible()) return own;
  if (!kind) return null;
  const bare = shown.filter({ has: page.getByRole('button', { name: BARE }) });
  for (let i = 0, n = await bare.count(); i < n; i++) {
    const form = bare.nth(i);
    for (const words of kind.fields) if (await field(form, words).isVisible()) return form;
    if (kind.heading.test(await form.evaluate(headingOf))) return form;
  }
  return null;
}

/**
 * Presses `adding` ("New contact") to open the form that asks `label`,
 * unless that form is already open on the page (see `openForm`), which a
 * person just fills in. Returns that open form, or else the page.
 */
export async function opensTheForm(page: Page, adding: RegExp, label: RegExp, scope: Locator | Page = page, kind?: Kind): Promise<Locator | Page> {
  const open = await openForm(page, adding, label, kind);
  if (open) return open;
  await presses(page, adding, scope);
  return page;
}

/** Types `value` into the field labelled `label` in `scope`, or picks it when the field is a picker. */
export async function fills(scope: Page | Locator, label: RegExp, value: string) {
  await choose(field(scope, label), value);
}

/** Puts `value` in `input`: picks the option of that name from a select, types it anywhere else. */
export async function choose(input: Locator, value: string) {
  const tag = await input.evaluate((el) => el.tagName.toLowerCase());
  if (tag === 'select') {
    await input.selectOption({ label: value });
    return;
  }
  await input.fill(value);
  // A typeahead offers what matches; a person picks it.
  const option = input.page().getByRole('option', { name: value, exact: true }).filter({ visible: true });
  if (await option.first().isVisible().catch(() => false)) await option.first().click();
}

/**
 * Closes a notice that lies over `control`, as a person would before pressing
 * what is under it: tried only when the control cannot be pressed as it is.
 */
async function closesANoticeOver(control: Locator) {
  const page = control.page();
  if (!(await control.isVisible())) return;
  if (await control.click({ trial: true, timeout: 1_500 }).then(() => true, () => false)) return;
  for (const notice of await page.getByRole('alert').filter({ visible: true }).all()) {
    const close = notice.getByRole('button').first();
    await ((await close.isVisible()) ? close : notice).click({ timeout: 2_000 }).catch(() => {});
  }
  await settles(page);
}

/**
 * Clicks `control` and waits for what it set going. When it submits a form,
 * that is until the form goes or the address changes, or else the page is
 * done with the press (the button no longer disabled while it is answered, no
 * request out, and nothing new for 250 ms), for up to 3 s: a live form may
 * answer the press and only then submit itself, navigating a moment later.
 */
async function clicks(control: Locator) {
  const page = control.page();
  await closesANoticeOver(control);
  const button = await control.elementHandle();
  const form = button && (await button.evaluateHandle((el) =>
    (el instanceof HTMLButtonElement || el instanceof HTMLInputElement) && el.type === 'submit' ? el.form : null)).asElement();
  if (!button || !form) {
    await control.click();
    await settles(page);
    return;
  }
  const before = page.url();
  const out = new Set<Request>();
  let last = Date.now();
  const started = (r: Request) => { out.add(r); last = Date.now(); };
  const ended = (r: Request) => { out.delete(r); last = Date.now(); };
  page.on('request', started).on('requestfinished', ended).on('requestfailed', ended);
  await control.click();
  const until = Date.now() + 3_000;
  while (Date.now() < until && page.url() === before) {
    const busy = await button.evaluate((b) => b.isConnected && (b as HTMLButtonElement).disabled).catch(() => false);
    if (busy) last = Date.now();
    else if (!(await form.evaluate((f) => f.isConnected).catch(() => false)) || (out.size === 0 && Date.now() - last >= 250)) break;
    await page.waitForTimeout(50);
  }
  page.off('request', started).off('requestfinished', ended).off('requestfailed', ended);
  await settles(page);
}

/** Presses the save button of the form that holds `input`. */
export async function saves(input: Locator) {
  const form = input.locator('xpath=ancestor::form[1]');
  await clicks(form.getByRole('button', { name: SAVE }).first());
}

/**
 * The link or button in `scope` whose words match `name`, or the heading of a
 * fold-out (a details' summary) saying them: a person presses that too.
 */
export function control(scope: Locator | Page, name: RegExp): Locator {
  return scope.getByRole('link', { name }).or(scope.getByRole('button', { name }))
    .or(scope.locator('summary').filter({ hasText: name })).filter({ visible: true });
}

/** Presses the link, button or fold-out heading whose words match `name`. */
export async function presses(page: Page, words: RegExp, scope: Locator | Page = page) {
  await clicks(control(scope, asRead(words)).first());
}

/**
 * Follows the link named `name`, from the menu of the page they are on, or
 * else from the start page.
 */
export async function goesTo(page: Page, words: RegExp) {
  const name = asRead(words);
  const link = page.getByRole('link', { name }).filter({ visible: true }).first();
  if (!(await link.isVisible())) {
    await page.goto('/');
    await settles(page);
  }
  await closesANoticeOver(link);
  await link.click();
  await settles(page);
}

/**
 * Presses `action` and answers yes to the question it asks, whether the
 * browser asks it or the page does. Returns whether a question was asked.
 */
const YES = /^\W*(yes|delete|remove|confirm|ok)\b/i;

export async function confirms(page: Page, action: Locator): Promise<boolean> {
  let asked = false;
  const accept = (dialog: { accept(): Promise<void> }) => {
    asked = true;
    void dialog.accept();
  };
  page.once('dialog', accept);
  const before = page.url();
  // What the page shows before the press, to tell a question it then asks in place from what was already there.
  const pressed = await action.evaluate((el) => {
    const words = (c: Element) => ((c as HTMLElement).innerText ?? c.textContent ?? '').replace(/\s+/g, ' ').trim();
    const shown = new WeakMap<Element, string>();
    document.querySelectorAll('button, a, input, [role=button]').forEach((c) => shown.set(c, words(c)));
    (window as unknown as { __walkBefore?: unknown }).__walkBefore = { body: document.body, shown };
    return words(el);
  });
  await action.click();
  const dialog = page.getByRole('dialog').or(page.getByRole('alertdialog')).filter({ visible: true }).first();
  if (!asked && (await dialog.waitFor({ timeout: 1_500 }).then(() => true, () => false))) {
    asked = true;
    await dialog.getByRole('button', { name: YES }).first().click();
  }
  page.off('dialog', accept);
  await settles(page);
  // Or the question is a page of its own, reached by the press.
  const yes = main(page).getByRole('button', { name: YES }).filter({ visible: true }).first();
  if (!asked && page.url() !== before && (await yes.isVisible())) {
    asked = true;
    await yes.click();
    await settles(page);
  }
  // Or the page asks in place, on the same address: one yes that was not on it
  // before the press (nor the pressed control drawn again), on the same page.
  if (!asked && page.url() === before) {
    const asking: Locator[] = [];
    for (const control of await page.getByRole('button', { name: YES }).filter({ visible: true }).all()) {
      const fresh = await control.evaluate((el, pressed) => {
        const was = (window as unknown as { __walkBefore?: { body: HTMLElement; shown: WeakMap<Element, string> } }).__walkBefore;
        if (!was || was.body !== document.body) return false;
        const words = ((el as HTMLElement).innerText ?? el.textContent ?? '').replace(/\s+/g, ' ').trim();
        return words !== pressed && (!was.shown.has(el) || was.shown.get(el) !== words);
      }, pressed).catch(() => false);
      if (fresh) asking.push(control);
    }
    if (asking.length === 1) {
      asked = true;
      await asking[0].click();
      await settles(page);
    }
  }
  return asked;
}

/**
 * The entries of a list or table in `scope`: list items, articles, or table
 * rows that hold cells. One kind is expected per list.
 */
export function entries(scope: Locator): Locator {
  const page = scope.page();
  return scope
    .getByRole('row')
    .filter({ has: page.getByRole('cell') })
    .or(scope.getByRole('listitem'))
    .or(scope.getByRole('article'));
}

/**
 * The innermost entry in `scope` that holds `text`; on a page that lists
 * things as paragraphs rather than entries, the paragraph that holds it.
 */
export const entry = (scope: Locator, text: string) =>
  entries(scope).filter({ hasText: text }).last()
    .or(scope.getByRole('paragraph').filter({ hasText: text }).last()).first();

/** `dollars` as a page may write it: $8,000, $8000 or $8,000.00. */
export const money = (dollars: number) =>
  new RegExp(`\\$\\s?${dollars.toLocaleString('en-US').replace(',', ',?')}(\\.00)?(?!\\d)`);

/** What `entry` reads with its buttons, links' controls and fields left out: its state, not its controls. */
export const wordsOf = (entry: Locator) =>
  entry.evaluate((el) => {
    const copy = el.cloneNode(true) as HTMLElement;
    copy.querySelectorAll('button, input, select, textarea, [role=button]').forEach((c) => c.remove());
    return (copy.textContent ?? '').replace(/\s+/g, ' ');
  });

/**
 * The words under the heading that starts with `name`, up to the next
 * heading: the heading's own box when it is alone in one, or else the
 * elements that follow it.
 */
export async function section(page: Page, name: string): Promise<string> {
  return main(page).evaluate((root, name) => {
    const isHeading = (el: Element) => /^H[1-6]$/.test(el.tagName) || el.getAttribute('role') === 'heading';
    const heads = [...root.querySelectorAll('h1,h2,h3,h4,h5,h6,[role=heading]')];
    const head = heads.find((h) => (h.textContent ?? '').trim().toLowerCase().startsWith(name.toLowerCase()));
    if (!head) return '';
    const text = (el: Element) => ((el as HTMLElement).innerText ?? el.textContent ?? '').replace(/\s+/g, ' ');
    let box: Element = head;
    while (box.parentElement && box.parentElement !== root &&
      [...box.parentElement.querySelectorAll('h1,h2,h3,h4,h5,h6,[role=heading]')].length === 1)
      box = box.parentElement;
    if (box !== head) return text(box);
    let words = '';
    for (let el = head.nextElementSibling; el && !isHeading(el) && !el.querySelector('h1,h2,h3,h4,h5,h6,[role=heading]'); el = el.nextElementSibling)
      words += ' ' + text(el);
    return words;
  }, name);
}

/** The page shows `text` somewhere outside its buttons and menus' options (a picker showing it as chosen counts). */
export async function showsWord(page: Page, text: RegExp) {
  const shown = main(page).locator(':not(button):not(button *):not(option):not(select)').getByText(text);
  const picked = main(page).locator('select').filter({ has: page.locator('option:checked', { hasText: text }) });
  await expect(shown.or(picked).first()).toBeVisible();
}

/** Today, yesterday and any other day, as ways a page may write it. */
export function day(offset = 0) {
  const at = new Date(Date.now() + offset * 86_400_000);
  const iso = (d: Date, utc: boolean) => {
    const [y, m, dd] = utc ? [d.getUTCFullYear(), d.getUTCMonth() + 1, d.getUTCDate()] : [d.getFullYear(), d.getMonth() + 1, d.getDate()];
    return { y, m, d: dd, iso: `${y}-${String(m).padStart(2, '0')}-${String(dd).padStart(2, '0')}` };
  };
  const months = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const forms = [iso(at, false), iso(at, true)].flatMap(({ y, m, d, iso }) => {
    const mon = months[m - 1];
    const name = `(${mon}|${mon.slice(0, 3)}\\.?)`;
    return [iso, `0?${m}/0?${d}/${y}`, `0?${d}/0?${m}/${y}`, `0?${d}\\.0?${m}\\.${y}`, `${name} 0?${d}\\b`, `\\b0?${d} ${name}`];
  });
  return {
    /** The date a person types into a date field. */
    iso: iso(at, false).iso,
    /** The date as a page may show it, in any common form (or as "today" when it is today). */
    shown: new RegExp(`${forms.join('|')}${offset === 0 ? '|\\btoday\\b' : ''}`, 'i'),
  };
}
