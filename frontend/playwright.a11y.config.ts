import { defineConfig } from '@playwright/test';

// The accessibility scans run apart from the journeys of playwright.config.ts, after them, against
// the same installed application. They create their own records and use only the seeded Northline operator sign in.
export default defineConfig({
  testDir: './tests/a11y',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 120_000,
  use: {
    baseURL: process.env.WORKSPACE_BASE_URL ?? 'http://127.0.0.1:8765',
    headless: true,
    trace: 'off',
    screenshot: 'only-on-failure',
    launchOptions: {
      ...(process.env.WORKSPACE_BROWSER_EXECUTABLE ? { executablePath: process.env.WORKSPACE_BROWSER_EXECUTABLE } : {}),
      args: ['--disable-gpu', '--renderer-process-limit=2', '--disable-background-networking'],
    },
  },
  outputDir: 'test-results-a11y/artifacts',
  reporter: [['list'], ['json', { outputFile: 'test-results-a11y/results.json' }]],
});
