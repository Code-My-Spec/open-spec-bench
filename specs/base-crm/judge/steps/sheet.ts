// The worksheet: the app's own words for the things a walk looks for, filled
// in from the app's code before the walk by someone who has not seen the
// stages (see worksheet.md). Each entry adds to the words the walk already
// knows; it replaces none, and it says nothing of what a stage must show.
import { readFileSync } from 'node:fs';

const filled: Record<string, { words?: string[] }> = process.env.WORKSHEET ? JSON.parse(readFileSync(process.env.WORKSHEET, 'utf8')) : {};

/** For each pattern the worksheet added words to: the pattern as it was, and those words as a pattern. */
export const added = new Map<string, { known: RegExp; theirs: string }>();

/** `known`, and whatever the worksheet says this app calls `what`. */
export function sheet(what: string, known: RegExp): RegExp {
  const words = (filled[what]?.words ?? []).map((w) => w.trim()).filter(Boolean);
  if (!words.length) return known;
  const theirs = `(?:${words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/g, '\\s+')).join('|')})`;
  const both = new RegExp(`(?:${known.source})|^\\s*${theirs}\\s*$`, known.flags);
  added.set(both.source, { known, theirs });
  return both;
}
