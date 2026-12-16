# auction (eval id `auction-build`)

A school fun fair's silent auction. This eval is **spec-in, not brief-in**: most runs on record were handed the
judge suite itself from the start; the two "blind" runs were first given a short plain description
(`description.md`), then the suite in the same session. `brief.md` and `answer-key.md` are a later owner's brief
and ready answers written for a brief-in version; no run on record used them.

| File | What it is |
|---|---|
| `brief.md` | the owner's brief (not yet used by a run) |
| `answer-key.md` | the owner's ready answers, the per-journey answer key, and notes for the operator |
| `description.md` | the plain description the blind runs were given first |
| `eval.json` | the eval's description the runner reads (journeys, 21 stages, judge commits) |
| `judge/` | the judge suite: four journeys, 21 Playwright stages, a mail catcher |

## Withheld from this copy

The judge cannot be walked as published here. Left out:

- `judge/square/` (`replay.mjs`, `record.mjs`, `recorded/*.json`): the stand-in for Square's sandbox. The
  recordings carry sandbox ids, card nonces and fingerprints that the publish gate refuses. Without them the
  stages from `puts-a-card-on-file` on in `parent-bids-and-wins`, and all of `organiser-closes-and-hands-over`,
  cannot run.
- `judge/fixtures/logo.png`, `judge/fixtures/photo.png`: the images the suite uploads. The gate cannot read
  binary files, so they are not published; any small PNG at those two paths will do.
- `judge/drill/`: helpers for the factory-line drill runs (cost and stage tallies), not part of the judge.

`judge/package-lock.json` has its `funding` entries removed; nothing else in it changed.
