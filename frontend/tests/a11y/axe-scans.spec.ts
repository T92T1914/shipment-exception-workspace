import { expect, test, type BrowserContext, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { mkdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';

// Automated axe scans of the seven screens the installed workflow shows, at two widths and in light
// and dark mode. The Revised 508 baseline is the wcag2a and wcag2aa tags. The later WCAG tags are
// scanned and reported apart. This file records what axe finds and does not yet fail on it.
// An automated scan covers part of the ICT Testing Baseline and none of the screen reader checks.

const demoPassword = process.env.WORKSPACE_DEMO_PASSWORD;
if (!demoPassword) throw new Error('WORKSPACE_DEMO_PASSWORD must be set for the synthetic seeded accounts.');

test.describe.configure({ mode: 'serial' });
test.setTimeout(120_000);

const widths = [{ name: '1280px', width: 1280, height: 900 }, { name: '390px', width: 390, height: 844 }];
const schemes = ['light', 'dark'] as const;
const tagSets = {
  revised508: ['wcag2a', 'wcag2aa'],
  later: ['wcag21a', 'wcag21aa', 'wcag22aa'],
};
const outputDirectory = process.env.WORKSPACE_A11Y_OUTPUT ?? 'test-results-a11y/axe';

type Violation = {
  rule: string;
  impact: string | null | undefined;
  help: string;
  helpUrl: string;
  tags: string[];
  nodes: { target: string; html: string }[];
};
type Scan = {
  screen: string;
  width: string;
  scheme: string;
  tagSet: keyof typeof tagSets;
  tags: string[];
  rulesApplied: number;
  violations: Violation[];
  incompleteRules: string[];
  baselineTests: string[];
};
const scans: Scan[] = [];

async function scan(page: Page, screen: string, width: string, scheme: string) {
  // Let a pending render settle before axe reads the document.
  await page.waitForLoadState('networkidle', { timeout: 5_000 }).catch(() => undefined);
  // Dark mode here is the prefers-color-scheme rule, so check the page really took the emulated scheme.
  const colorScheme = await page.evaluate(() => getComputedStyle(document.documentElement).colorScheme);
  expect(colorScheme.includes('dark'), `${screen} at ${width} follows the ${scheme} scheme`).toBe(scheme === 'dark');
  for (const tagSet of Object.keys(tagSets) as (keyof typeof tagSets)[]) {
    const tags = tagSets[tagSet];
    const results = await new AxeBuilder({ page }).withTags(tags).analyze();
    const applied = [...results.passes, ...results.violations, ...results.incomplete];
    // A scan that checked almost nothing would pass for the wrong reason.
    // The later tags hold few rules, so that set only has to apply some.
    expect(applied.length, `${screen} at ${width} in ${scheme} mode applied axe rules for ${tagSet}`).toBeGreaterThan(tagSet === 'revised508' ? 5 : 0);
    scans.push({
      screen, width, scheme, tagSet, tags,
      rulesApplied: applied.length,
      violations: results.violations.map(v => ({
        rule: v.id,
        impact: v.impact,
        help: v.help,
        helpUrl: v.helpUrl,
        tags: v.tags,
        nodes: v.nodes.map(n => ({ target: n.target.join(' '), html: n.html.slice(0, 240) })),
      })),
      incompleteRules: results.incomplete.map(v => v.id),
      baselineTests: [...new Set(applied.flatMap(rule => rule.tags.filter(tag => /^TT/.test(tag))))].sort(),
    });
  }
}

async function assigneeOptions(page: Page) {
  const select = page.getByLabel('Assigned to', { exact: true });
  await expect(select).toBeVisible();
  return select.locator('option').evaluateAll(options =>
    (options as HTMLOptionElement[]).filter(o => o.value !== '').map(o => ({ value: o.value, label: o.label })));
}

async function journey(context: BrowserContext, width: string, scheme: string) {
  const page = await context.newPage();
  await page.goto('/');
  await expect(page.getByLabel('Email address')).toBeVisible();
  await scan(page, 'login', width, scheme);

  await page.getByLabel('Email address').fill('alex@northline.example');
  await page.getByLabel('Password', { exact: true }).fill(demoPassword!);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Shipment exceptions', exact: true })).toBeVisible();
  await expect(page.locator('.exception-row').first()).toBeVisible();
  await scan(page, 'queue', width, scheme);

  const reference = `A11Y-${width}-${scheme}-${Date.now().toString(36)}`;
  await page.getByRole('button', { name: 'New exception', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'New shipment exception', exact: true })).toBeVisible();
  await page.getByLabel('Shipment reference', { exact: true }).fill(reference);
  await page.getByLabel('Summary', { exact: true }).fill('Synthetic appointment paperwork needs review');
  await page.getByLabel('Exception details', { exact: true }).fill('The synthetic intake packet is missing the receiving appointment.');
  await scan(page, 'new-exception', width, scheme);
  await page.getByRole('button', { name: 'Create exception', exact: true }).click();
  const detail = page.getByRole('region', { name: 'Exception detail', exact: true });
  await expect(detail.locator('.detail-heading .reference')).toHaveText(reference);
  await expect(detail.locator('.record-meta')).toContainText('Version 1');
  await scan(page, 'detail', width, scheme);

  // A second tab holds version 1 while the first tab saves version 2, so its save is rejected.
  const second = await context.newPage();
  await second.goto(page.url());
  const secondDetail = second.getByRole('region', { name: 'Exception detail', exact: true });
  await expect(secondDetail.locator('.record-meta')).toContainText('Version 1');
  const options = await assigneeOptions(page);
  expect(options.length).toBeGreaterThanOrEqual(2);
  await page.getByLabel('Assigned to', { exact: true }).selectOption(options[0].value);
  await page.getByRole('button', { name: 'Save assignment', exact: true }).click();
  await expect(detail.locator('.record-meta')).toContainText('Version 2');
  await second.getByLabel('Assigned to', { exact: true }).selectOption(options[1].value);
  await second.getByRole('button', { name: 'Save assignment', exact: true }).click();
  await expect(second.getByRole('alert')).toContainText('Someone changed this exception');
  await scan(second, 'stale-conflict', width, scheme);
  await second.close();

  // The server commits the change and only the answer to the browser is dropped.
  let attempts = 0;
  await page.route('**/api/exceptions/*/assign', async route => {
    attempts += 1;
    if (attempts === 1) {
      await route.fetch();
      await route.abort('failed');
    } else {
      await route.continue();
    }
  });
  await page.getByLabel('Assigned to', { exact: true }).selectOption(options[1].value);
  await page.getByRole('button', { name: 'Save assignment', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Retry same change', exact: true })).toBeVisible();
  await scan(page, 'interrupted-response', width, scheme);
  await page.getByRole('button', { name: 'Retry same change', exact: true }).click();
  await expect(page.getByRole('status')).toHaveText('Assignment saved.');

  await page.getByLabel('Resolution note', { exact: true }).fill('Receiving confirmed the appointment and the synthetic packet is ready for handoff.');
  await page.getByRole('button', { name: 'Confirm resolution', exact: true }).click();
  await expect(detail.locator('.status-resolved').first()).toBeVisible();
  await expect(detail.locator('.resolution-text')).toBeVisible();
  await scan(page, 'resolved-history', width, scheme);
  await page.close();
}

for (const size of widths) {
  for (const scheme of schemes) {
    test(`axe scans of the seven screens at ${size.name} in ${scheme} mode`, async ({ browser }) => {
      const context = await browser.newContext({
        viewport: { width: size.width, height: size.height },
        colorScheme: scheme,
        baseURL: process.env.WORKSPACE_BASE_URL ?? 'http://127.0.0.1:8765',
      });
      try {
        await journey(context, size.name, scheme);
      } finally {
        await context.close();
      }
    });
  }
}

test.afterAll(async () => {
  await mkdir(outputDirectory, { recursive: true });
  const screens = [...new Set(scans.map(s => s.screen))];
  await writeFile(join(outputDirectory, 'axe-results.json'), JSON.stringify({
    note: 'Automated axe results for the installed workflow. They cover part of the ICT Testing Baseline and no screen reader or zoom check.',
    tagSets,
    scans,
  }, null, 2) + '\n', 'utf-8');
  const lines = ['# Axe results', '', `${scans.length} scans over ${screens.length} screens: ${screens.join(', ')}.`, ''];
  for (const tagSet of Object.keys(tagSets) as (keyof typeof tagSets)[]) {
    const own = scans.filter(s => s.tagSet === tagSet);
    const total = own.reduce((sum, s) => sum + s.violations.length, 0);
    lines.push(`## ${tagSet} (${tagSets[tagSet].join(', ')})`, '', `${total} violating rule results over ${own.length} scans.`, '');
    for (const s of own.filter(x => x.violations.length)) {
      for (const v of s.violations) lines.push(`- ${s.screen}, ${s.width}, ${s.scheme}: ${v.rule} (${v.impact ?? 'no impact given'}), ${v.nodes.length} nodes`);
    }
    lines.push('');
  }
  const baseline = [...new Set(scans.flatMap(s => s.baselineTests))].sort();
  lines.push('## ICT Testing Baseline tags that axe rules in these scans carry', '', baseline.join(', ') || 'none', '');
  await writeFile(join(outputDirectory, 'axe-summary.md'), lines.join('\n'), 'utf-8');
});
