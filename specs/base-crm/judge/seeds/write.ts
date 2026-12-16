// Writes seeds/<stage-id>.json, the state each stage begins on, from seeds.ts:
//   node seeds/write.ts
import { writeFileSync } from 'node:fs';
import { seedFor, seededStages } from './seeds.ts';

for (const id of seededStages)
  writeFileSync(new URL(`./${id}.json`, import.meta.url), JSON.stringify(seedFor(id), null, 2) + '\n');
console.log(`${seededStages.length} seeds written`);
