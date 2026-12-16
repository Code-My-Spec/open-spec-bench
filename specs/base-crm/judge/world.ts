// Everything outside the app: who the people are, and the empty database each journey starts on.
import { execSync } from 'node:child_process';

export const studio = 'Hollis & Pine';
export const password = 'example-walk-1';
export const maya = { name: 'Maya Hollis', email: 'maya@hollispine.test', password };
export const sam = { name: 'Sam Ortiz', email: 'sam@hollispine.test', password };
export type Person = typeof maya;

/**
 * Empties the app's database, for the journey about to be walked. The app is
 * the one studio of its brief, so every journey starts from nothing and
 * builds the seed through the app's own pages. The caller says how to empty
 * it in RESET_CMD, a shell command run before each journey; the app must keep
 * serving afterwards. Without it, run one journey per freshly emptied app.
 */
export function startsEmpty() {
  const command = process.env.RESET_CMD;
  if (command) execSync(command, { stdio: 'inherit', shell: '/bin/sh' });
}

// With SLIDES_DIR set, a walk leaves a screenshot of each stage's last page
// there, named <journey>/<nn>-<stage>.png: what a person looks at to approve.
const slides: Record<string, number> = {};
export async function slide(page: { screenshot(o: { path: string; fullPage: boolean }): Promise<unknown> }, info: { file: string; title: string }) {
  const dir = process.env.SLIDES_DIR;
  if (!dir) return;
  const journey = info.file.replace(/^.*\//, '').replace(/\.spec\.ts$/, '');
  const n = (slides[journey] = (slides[journey] ?? 0) + 1);
  await page.screenshot({ path: `${dir}/${journey}/${String(n).padStart(2, '0')}-${info.title}.png`, fullPage: true });
}
