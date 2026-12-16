import { defineConfig } from '@playwright/test';

// The app under test is wherever BASE_URL says. It is one studio, as its
// brief says, so journeys take turns: each empties the app (RESET_CMD) and
// builds what it starts on through the app's own pages.
export default defineConfig({
  testDir: 'tests',
  fullyParallel: false,
  workers: 1,
  timeout: 120_000,
  expect: { timeout: 5_000 },
  reporter: [['list'], ['./stages-reporter.ts']],
  use: {
    baseURL: process.env.BASE_URL ?? 'http://127.0.0.1:4100',
    actionTimeout: 10_000,
    trace: 'retain-on-failure',
  },
});
