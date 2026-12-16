# base-crm

A small CRM for a five-person design studio, built from the owner's plain-language brief.

| File | What it is |
|---|---|
| `brief.md` | the brief (version 4), the only thing the tool under test is given |
| `answer-key.md` | what it should turn into (ten journeys), out of scope, the 23 ready answers, seed data, the owner's settled rulings, and what the interviews taught us |
| `brief-v1.md` | the first brief, kept because early runs on record were given it |
| `eval.json` | the eval's description the runner reads (briefs, journeys, 26 stages, judge commits) |
| `judge/` | the judge suite: ten journeys, 26 Playwright stages, the worksheet (`worksheet.md`, `worksheet.blank.json`); see `judge/README.md` |
