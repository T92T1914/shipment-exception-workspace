import { expect, test, type BrowserContext, type Page, type TestInfo } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { mkdir, readdir, readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';

// Automated axe scans of the seven screens the installed workflow shows, and of the queue while it
// loads, at two widths and in light and dark mode. The Revised 508 baseline is the wcag2a and wcag2aa
// tags, and any violation at those tags fails the test. The later WCAG tags are scanned and reported
// apart and do not fail it. A planted run takes the accessible name off the retry button in the served
// bundle and must be caught by that same gate. tests/a11y/check-report.mjs reads the report afterward.
// An automated scan covers part of the ICT Testing Baseline and none of the screen reader checks.

const demoPassword = process.env.WORKSPACE_DEMO_PASSWORD;
if (!demoPassword) throw new Error('WORKSPACE_DEMO_PASSWORD must be set for the synthetic seeded accounts.');

test.setTimeout(120_000);

const baseURL = process.env.WORKSPACE_BASE_URL ?? 'http://127.0.0.1:8765';
const widths = [{ name: '1280px', width: 1280, height: 900 }, { name: '390px', width: 390, height: 844 }];
const schemes = ['light', 'dark'] as const;
const tagSets = {
  revised508: ['wcag2a', 'wcag2aa'],
  later: ['wcag21a', 'wcag21aa', 'wcag22aa'],
};
const outputDirectory = process.env.WORKSPACE_A11Y_OUTPUT ?? 'test-results-a11y/axe';
// Each test keeps its own scans beside its other output, because a failed test ends its worker and
// the next worker starts with empty module state. The summary is rebuilt from every file at the end.
const scanFile = 'axe-scans.json';
const retryLabel = 'Retry same change';

type Violation = {
  rule: string;
  impact: string | null | undefined;
  help: string;
  helpUrl: string;
  tags: string[];
  nodes: { target: string; html: string; summary: string }[];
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
  passedRules: string[];
  baselineTests: string[];
  planted?: 'kept' | 'removed';
};
type AxeResults = Awaited<ReturnType<AxeBuilder['analyze']>>;

function record(results: AxeResults, scan: Omit<Scan, 'rulesApplied' | 'violations' | 'incompleteRules' | 'passedRules' | 'baselineTests'>): Scan {
  const applied = [...results.passes, ...results.violations, ...results.incomplete];
  return {
    ...scan,
    rulesApplied: applied.length,
    violations: results.violations.map(v => ({
      rule: v.id,
      impact: v.impact,
      help: v.help,
      helpUrl: v.helpUrl,
      tags: v.tags,
      nodes: v.nodes.map(n => ({ target: n.target.join(' '), html: n.html.slice(0, 240), summary: (n.failureSummary ?? '').slice(0, 400) })),
    })),
    incompleteRules: results.incomplete.map(v => v.id),
    passedRules: results.passes.map(v => v.id).sort(),
    baselineTests: [...new Set(applied.flatMap(rule => rule.tags.filter(tag => /^TT/.test(tag))))].sort(),
  };
}

// One line per violating node. The gate passes only when this list is empty at the Revised 508 tags.
function gateFailures(scan: Scan): string[] {
  return scan.violations.flatMap(v => v.nodes.map(n => `${v.rule} (${v.impact ?? 'no impact given'}) at ${n.target}: ${n.summary || v.help}`));
}

async function scan(page: Page, scans: Scan[], screen: string, width: string, scheme: string, settle = true, planted?: Scan['planted']) {
  // Let a pending render settle before axe reads the document, unless the scan is of a request held open.
  if (settle) await page.waitForLoadState('networkidle', { timeout: 5_000 }).catch(() => undefined);
  // Dark mode here is the prefers-color-scheme rule, so check the page really took the emulated scheme.
  const colorScheme = await page.evaluate(() => getComputedStyle(document.documentElement).colorScheme);
  expect(colorScheme.includes('dark'), `${screen} at ${width} follows the ${scheme} scheme`).toBe(scheme === 'dark');
  for (const tagSet of Object.keys(tagSets) as (keyof typeof tagSets)[]) {
    const tags = tagSets[tagSet];
    const results = await new AxeBuilder({ page }).withTags(tags).analyze();
    const result = record(results, { screen, width, scheme, tagSet, tags, planted });
    // A scan that checked almost nothing would pass for the wrong reason.
    // The later tags hold few rules, so that set only has to apply some.
    expect(result.rulesApplied, `${screen} at ${width} in ${scheme} mode applied axe rules for ${tagSet}`).toBeGreaterThan(tagSet === 'revised508' ? 5 : 0);
    scans.push(result);
    if (tagSet === 'revised508') {
      // Soft, so the journey goes on and every screen is scanned and kept even when one fails.
      expect.soft(gateFailures(result), `${screen} at ${width} in ${scheme} mode has no violation at ${tags.join(' and ')}`).toEqual([]);
    }
  }
}

// axe does not test placeholder text, so its contrast is computed here from the colors the page drew.
async function expectPlaceholderContrast(page: Page, label: string, where: string) {
  const field = page.getByLabel(label, { exact: true });
  // The stylesheet supplies the placeholder style even to a field that shows no placeholder.
  await expect(field).toHaveAttribute('placeholder', /\S/);
  // The field is disabled while the queue reloads after a change, on a lighter rule that is not this one.
  await expect(field).toBeEnabled();
  const drawn = await field.evaluate(node => {
    const field = getComputedStyle(node);
    const placeholder = getComputedStyle(node, '::placeholder');
    return { text: placeholder.color, opacity: placeholder.opacity, typed: field.color, background: field.backgroundColor };
  });
  // Both colors have to be opaque for the ratio to describe what is on screen.
  const luminance = (color: string) => {
    const channels = /^rgb\((\d+), (\d+), (\d+)\)$/.exec(color);
    expect(channels, `${color} is an opaque color`).not.toBeNull();
    const [red, green, blue] = channels!.slice(1).map(value => Number(value) / 255)
      .map(value => value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
  };
  expect(drawn.opacity, `the placeholder of ${label} is drawn at full opacity`).toBe('1');
  // A browser that did not read the placeholder style would hand back the style of typed text.
  expect(drawn.text, `the placeholder of ${label} has its own color`).not.toBe(drawn.typed);
  const [darker, lighter] = [luminance(drawn.text), luminance(drawn.background)].sort((a, b) => a - b);
  expect.soft((lighter + 0.05) / (darker + 0.05), `the placeholder of ${label} ${where} has a contrast of 4.5 to 1 or more`).toBeGreaterThanOrEqual(4.5);
}

async function assigneeOptions(page: Page) {
  const select = page.getByLabel('Assigned to', { exact: true });
  await expect(select).toBeVisible();
  return select.locator('option').evaluateAll(options =>
    (options as HTMLOptionElement[]).filter(o => o.value !== '').map(o => ({ value: o.value, label: o.label })));
}

async function signInAndCreate(page: Page, reference: string, whileQueueLoads?: () => Promise<void>) {
  // Hold the first queue request open when asked, so the loading state can be scanned before it ends.
  let release = () => {};
  if (whileQueueLoads) {
    const held = new Promise<void>(resolve => { release = resolve; });
    await page.route(url => url.pathname === '/api/exceptions', async route => { await held; await route.continue(); }, { times: 1 });
  }
  await page.getByLabel('Email address').fill('alex@northline.example');
  await page.getByLabel('Password', { exact: true }).fill(demoPassword!);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Shipment exceptions', exact: true })).toBeVisible();
  if (whileQueueLoads) {
    await expect(page.locator('.queue-panel').getByRole('status')).toHaveText('Loading exceptions...');
    await whileQueueLoads();
    release();
  }
  await expect(page.locator('.exception-row').first()).toBeVisible();
  return async (scanCreate?: () => Promise<void>) => {
    await page.getByRole('button', { name: 'New exception', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'New shipment exception', exact: true })).toBeVisible();
    await page.getByLabel('Shipment reference', { exact: true }).fill(reference);
    await page.getByLabel('Summary', { exact: true }).fill('Synthetic appointment paperwork needs review');
    await page.getByLabel('Exception details', { exact: true }).fill('The synthetic intake packet is missing the receiving appointment.');
    if (scanCreate) await scanCreate();
    await page.getByRole('button', { name: 'Create exception', exact: true }).click();
    const detail = page.getByRole('region', { name: 'Exception detail', exact: true });
    await expect(detail.locator('.detail-heading .reference')).toHaveText(reference);
    await expect(detail.locator('.record-meta')).toContainText('Version 1');
    return detail;
  };
}

// The server commits the change and only the answer to the browser is dropped.
async function dropFirstAssignAnswer(page: Page) {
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
}

// A page that loses its stylesheet fails the scheme check without saying why, so a failed or refused
// request for a bundled asset is kept with the test as an annotation.
function watchAssets(context: BrowserContext, testInfo: TestInfo) {
  context.on('requestfailed', request => {
    if (request.url().includes('/assets/')) testInfo.annotations.push({ type: 'asset request failed', description: `${request.url()} ${request.failure()?.errorText ?? ''}` });
  });
  context.on('response', response => {
    if (response.url().includes('/assets/') && response.status() >= 400) testInfo.annotations.push({ type: 'asset request refused', description: `${response.url()} ${response.status()}` });
  });
}

async function journey(context: BrowserContext, scans: Scan[], width: string, scheme: string) {
  const page = await context.newPage();
  await page.goto('/');
  await expect(page.getByLabel('Email address')).toBeVisible();
  await scan(page, scans, 'login', width, scheme);

  const reference = `A11Y-${width}-${scheme}-${Date.now().toString(36)}`;
  const create = await signInAndCreate(page, reference, () => scan(page, scans, 'queue-loading', width, scheme, false));
  await scan(page, scans, 'queue', width, scheme);
  const detail = await create(() => scan(page, scans, 'new-exception', width, scheme));
  await scan(page, scans, 'detail', width, scheme);
  await expectPlaceholderContrast(page, 'Resolution note', `at ${width} in ${scheme} mode`);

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
  await scan(second, scans, 'stale-conflict', width, scheme);
  await second.close();

  await dropFirstAssignAnswer(page);
  await page.getByLabel('Assigned to', { exact: true }).selectOption(options[1].value);
  await page.getByRole('button', { name: 'Save assignment', exact: true }).click();
  await expect(page.getByRole('button', { name: retryLabel, exact: true })).toBeVisible();
  await scan(page, scans, 'interrupted-response', width, scheme);
  await page.getByRole('button', { name: retryLabel, exact: true }).click();
  // Scoped to the workspace messages, because once earlier runs fill the first queue page the record can
  // fall outside it and the page then shows a second status note about that.
  await expect(page.locator('.workspace-messages').getByRole('status')).toHaveText('Assignment saved.');

  await page.getByLabel('Resolution note', { exact: true }).fill('Receiving confirmed the appointment and the synthetic packet is ready for handoff.');
  await page.getByRole('button', { name: 'Confirm resolution', exact: true }).click();
  await expect(detail.locator('.status-resolved').first()).toBeVisible();
  await expect(detail.locator('.resolution-text')).toBeVisible();
  await scan(page, scans, 'resolved-history', width, scheme);
  await page.close();
}

for (const size of widths) {
  for (const scheme of schemes) {
    test(`axe scans of the seven screens at ${size.name} in ${scheme} mode`, async ({ browser }, testInfo) => {
      const context = await browser.newContext({ viewport: { width: size.width, height: size.height }, colorScheme: scheme, baseURL });
      watchAssets(context, testInfo);
      const scans: Scan[] = [];
      try {
        await journey(context, scans, size.name, scheme);
      } finally {
        await mkdir(testInfo.outputDir, { recursive: true });
        await writeFile(testInfo.outputPath(scanFile), JSON.stringify(scans), 'utf-8');
        await context.close();
      }
    });
  }
}

// The planted run, built like the removed guards of tests/test_isolation.py. With the guard kept the
// served bundle is passed through unchanged. With it removed the retry button's only label is cut from
// the bundle, so the button has no accessible name. Both runs scan through scan(), the same gate the
// screens above pass, so the removed run is expected to fail there. check-report.mjs then confirms the
// gate's button-name finding on the retry button was the only reason it failed.
for (const guard of ['kept', 'removed'] as const) {
  test(`planted run with the retry button name ${guard}`, async ({ browser }, testInfo) => {
    test.fail(guard === 'removed', 'the gate must fail on the retry button once its name is removed');
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, colorScheme: 'light', baseURL });
    const scans: Scan[] = [];
    let labels = 0;
    await context.route('**/assets/*.js', async route => {
      const response = await route.fetch();
      const body = await response.text();
      labels += body.split(retryLabel).length - 1;
      await route.fulfill({ response, body: guard === 'removed' ? body.replaceAll(retryLabel, '') : body });
    });
    try {
      const page = await context.newPage();
      await page.goto('/');
      await expect(page.getByLabel('Email address')).toBeVisible();
      const create = await signInAndCreate(page, `A11Y-PLANTED-${guard}-${Date.now().toString(36)}`);
      await create();
      // The label must occur exactly once, so the removed run cuts that one label and nothing else.
      expect(labels, 'the retry label occurs once in the served bundle').toBe(1);
      const options = await assigneeOptions(page);
      await dropFirstAssignAnswer(page);
      await page.getByLabel('Assigned to', { exact: true }).selectOption(options[0].value);
      await page.getByRole('button', { name: 'Save assignment', exact: true }).click();
      const warning = page.locator('.workspace-messages [role="alert"]');
      await expect(warning).toContainText('The response was interrupted');
      const retry = warning.locator('button').first();
      await expect(retry).toBeEnabled();
      await expect(retry).toHaveAccessibleName(guard === 'kept' ? retryLabel : '');
      await scan(page, scans, 'interrupted-response', '1280px', 'light', true, guard);
      const result = scans.find(s => s.tagSet === 'revised508')!;
      const named = result.violations.filter(v => v.rule === 'button-name');
      if (guard === 'kept') {
        expect(named, 'with its name kept the retry button raises no button-name violation').toEqual([]);
      } else {
        // The gate in scan() has already failed this run. These checks pin that failure to one node.
        expect(gateFailures(result), 'the retry button is the only violation at the gate').toHaveLength(1);
        expect(named).toHaveLength(1);
        expect(named[0].nodes).toHaveLength(1);
        const reported = await page.locator(named[0].nodes[0].target).evaluate(
          node => node === document.querySelector('.workspace-messages [role="alert"] button'));
        expect(reported, 'axe reports the retry button').toBe(true);
      }
    } finally {
      await mkdir(testInfo.outputDir, { recursive: true });
      await writeFile(testInfo.outputPath(scanFile), JSON.stringify(scans), 'utf-8');
      await context.close();
    }
  });
}

test.afterAll(async ({}, testInfo) => {
  const scans: Scan[] = [];
  for (const entry of await readdir(testInfo.project.outputDir, { withFileTypes: true }).catch(() => [])) {
    if (!entry.isDirectory()) continue;
    const text = await readFile(join(testInfo.project.outputDir, entry.name, scanFile), 'utf-8').catch(() => null);
    if (text) scans.push(...(JSON.parse(text) as Scan[]));
  }
  const gated = scans.filter(s => !s.planted);
  const planted = scans.filter(s => s.planted);
  await mkdir(outputDirectory, { recursive: true });
  const screens = [...new Set(gated.map(s => s.screen))];
  await writeFile(join(outputDirectory, 'axe-results.json'), JSON.stringify({
    note: 'Automated axe results for the installed workflow. A violation at the revised508 tags fails the run. They cover part of the ICT Testing Baseline and no screen reader or zoom check.',
    tagSets,
    scans: gated,
    planted,
  }, null, 2) + '\n', 'utf-8');
  const lines = ['# Axe results', '', `${gated.length} scans over ${screens.length} screens: ${screens.join(', ')}.`, ''];
  for (const tagSet of Object.keys(tagSets) as (keyof typeof tagSets)[]) {
    const own = gated.filter(s => s.tagSet === tagSet);
    const total = own.reduce((sum, s) => sum + s.violations.length, 0);
    lines.push(`## ${tagSet} (${tagSets[tagSet].join(', ')})${tagSet === 'revised508' ? ', the gate' : ', reported only'}`, '', `${total} violating rule results over ${own.length} scans.`, '');
    for (const s of own.filter(x => x.violations.length)) {
      for (const v of s.violations) lines.push(`- ${s.screen}, ${s.width}, ${s.scheme}: ${v.rule} (${v.impact ?? 'no impact given'}), ${v.nodes.length} nodes`);
    }
    lines.push('');
  }
  lines.push('## Planted run', '');
  for (const s of planted) {
    const rules = s.violations.map(v => `${v.rule} (${v.nodes.length} nodes)`);
    lines.push(`- retry button name ${s.planted}, ${s.tagSet}: ${rules.length ? rules.join(', ') : 'no violation'}`);
  }
  if (!planted.length) lines.push('- not run');
  lines.push('');
  const baseline = [...new Set(gated.flatMap(s => s.baselineTests))].sort();
  lines.push('## ICT Testing Baseline tags that axe rules in these scans carry', '', baseline.join(', ') || 'none', '');
  await writeFile(join(outputDirectory, 'axe-summary.md'), lines.join('\n'), 'utf-8');
});
