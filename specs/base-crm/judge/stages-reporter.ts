// Writes each stage's result as JSON, for a run's record: its id, pass or fail,
// and the first line of why it failed. To STAGES_FILE, or else stages.json
// in the output folder.
import { writeFileSync, mkdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import type { FullConfig, Reporter, Suite, TestCase, TestResult } from '@playwright/test/reporter';

type Row = { journey: string; stage: string; result: 'pass' | 'fail'; error: string | null; detail: string | null };

export default class StagesReporter implements Reporter {
  private file = '';
  private rows = new Map<TestCase, Row>();
  private suite?: Suite;

  onBegin(config: FullConfig, suite: Suite) {
    this.suite = suite;
    this.file = process.env.STAGES_FILE ?? join(config.projects[0]?.outputDir ?? 'test-results', 'stages.json');
  }

  onTestEnd(test: TestCase, result: TestResult) {
    const passed = result.status === 'passed';
    const why = result.status === 'skipped'
      ? 'did not run: an earlier stage of its journey failed'
      : (result.errors[0]?.message ?? result.status).replace(/\u001b\[[0-9;]*m/g, '');
    const lines = why.split('\n').map((l) => l.trim()).filter(Boolean);
    this.rows.set(test, { journey: journeyOf(test), stage: test.title, result: passed ? 'pass' : 'fail',
      error: passed ? null : lines[0], detail: passed ? null : lines.slice(1, 4).join(' | ') || null });
  }

  onEnd() {
    const stages = (this.suite?.allTests() ?? [...this.rows.keys()]).map((t) => this.rows.get(t) ??
      { journey: journeyOf(t), stage: t.title, result: 'fail' as const, error: 'did not run', detail: null });
    const passed = stages.filter((s) => s.result === 'pass').length;
    const record = { mode: process.env.SEED === 'db' ? 'db' : 'straight', base_url: process.env.BASE_URL ?? null, passed, total: stages.length, stages };
    mkdirSync(dirname(this.file), { recursive: true });
    writeFileSync(this.file, JSON.stringify(record, null, 2) + '\n');
  }
}

const journeyOf = (test: TestCase) => test.location.file.replace(/^.*\//, '').replace(/\.spec\.ts$/, '');
