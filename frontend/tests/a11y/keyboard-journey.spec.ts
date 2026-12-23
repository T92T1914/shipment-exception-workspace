import { expect, test, type Locator, type Page } from '@playwright/test';

// A keyboard only journey through the installed workflow. The operator signs in, creates a record,
// meets a stale edit, refreshes, retries an interrupted response and resolves the record using only
// Tab, arrow keys, typing and Enter. Every Tab stop on the way is asserted, and so is where focus
// lands after each action. Each message is checked against the region that would announce it. A
// warning sits in a role="alert" region. A status message lands in a polite live region that was
// already in the page before the action, since a region added together with its text is often not read.
// This shows what the page exposes to assistive technology. It does not show what a screen reader says.

const demoPassword = process.env.WORKSPACE_DEMO_PASSWORD;
if (!demoPassword) throw new Error('WORKSPACE_DEMO_PASSWORD must be set for the synthetic seeded accounts.');

test.setTimeout(120_000);

const baseURL = process.env.WORKSPACE_BASE_URL ?? 'http://127.0.0.1:8765';
const widths = [{ name: '1280px', width: 1280, height: 900 }, { name: '390px', width: 390, height: 844 }];
const liveRegions = '[aria-live], [role="status"], [role="alert"], [role="log"]';

async function tabTo(page: Page, target: Locator, step: string) {
  await page.keyboard.press('Tab');
  await expect(target, `Tab reaches ${step}`).toBeFocused();
}

// Mark every live region present now, so a later message can be traced to a region that existed first.
async function markLiveRegions(page: Page) {
  await page.evaluate(selector => {
    for (const node of document.querySelectorAll(selector)) node.setAttribute('data-live-before', '');
  }, liveRegions);
}

async function expectAlert(page: Page, text: string) {
  const alert = page.getByRole('alert').filter({ hasText: text });
  await expect(alert, `the warning "${text}" is in a role="alert" region`).toBeVisible();
  return alert;
}

async function expectStatus(page: Page, text: string) {
  const status = page.getByRole('status').filter({ hasText: text });
  await expect(status, `the message "${text}" is in a role="status" region`).toBeVisible();
  const announcer = await status.evaluate((node, selector) => {
    for (let current: Element | null = node; current; current = current.parentElement) {
      if (current.matches(selector) && current.hasAttribute('data-live-before')) {
        return { live: current.getAttribute('aria-live') ?? current.getAttribute('role') };
      }
    }
    return null;
  }, liveRegions);
  expect(announcer, `the live region that carries "${text}" was in the page before the action`).not.toBeNull();
  expect(['polite', 'status'], `"${text}" is announced politely`).toContain(announcer!.live);
  // Live regions nested in one another can read one message twice.
  const layers = await status.evaluate((node, selector) => {
    let count = node.querySelectorAll(selector).length;
    for (let current: Element | null = node; current; current = current.parentElement) {
      if (current.matches(selector)) count += 1;
    }
    return count;
  }, liveRegions);
  expect(layers, `"${text}" sits in one live region and no more`).toBe(1);
}

// Focus the app moves to a heading has to show, so the heading must draw an outline while it has focus.
async function expectFocusShown(target: Locator, step: string) {
  await expect(target, step).toBeFocused();
  const outline = await target.evaluate(node => {
    const style = getComputedStyle(node);
    return { style: style.outlineStyle, width: parseFloat(style.outlineWidth) };
  });
  expect(outline.style !== 'none' && outline.width > 0, `${step} shows a focus outline`).toBe(true);
}

async function chooseNextOption(page: Page, select: Locator) {
  const before = await select.inputValue();
  await page.keyboard.press('ArrowDown');
  await expect(select, 'the arrow key chose another teammate').not.toHaveValue(before);
}

for (const size of widths) {
  test(`keyboard only journey at ${size.name}`, async ({ browser }) => {
    const context = await browser.newContext({ viewport: { width: size.width, height: size.height }, colorScheme: 'light', baseURL });
    try {
      const page = await context.newPage();
      await page.goto('/');
      const email = page.getByLabel('Email address', { exact: true });
      await expect(email).toBeVisible();

      // Sign in.
      await tabTo(page, email, 'the email field first');
      await page.keyboard.press('Control+A');
      await page.keyboard.type('alex@northline.example');
      await tabTo(page, page.getByLabel('Password', { exact: true }), 'the password field');
      await page.keyboard.type(demoPassword!);
      await tabTo(page, page.getByRole('button', { name: 'Sign in', exact: true }), 'the sign in button');
      await page.keyboard.press('Enter');
      const title = page.getByRole('heading', { name: 'Shipment exceptions', exact: true, level: 1 });
      await expectFocusShown(title, 'focus moves to the workspace title after signing in');
      await expect(page.locator('.exception-row').first()).toBeVisible();

      // Create a record.
      await tabTo(page, page.getByRole('button', { name: 'Refresh workspace', exact: true }), 'Refresh workspace');
      await tabTo(page, page.getByRole('button', { name: 'New exception', exact: true }), 'New exception');
      await page.keyboard.press('Enter');
      await expect(page.getByRole('heading', { name: 'New shipment exception', exact: true }), 'focus moves to the new exception form title').toBeFocused();
      const reference = `KEY-${size.name}-${Date.now().toString(36)}`;
      await tabTo(page, page.getByLabel('Shipment reference', { exact: true }), 'the reference field');
      await page.keyboard.type(reference);
      await tabTo(page, page.getByLabel('Summary', { exact: true }), 'the summary field');
      await page.keyboard.type('Synthetic dock appointment missing');
      await tabTo(page, page.getByLabel('Exception details', { exact: true }), 'the details field');
      await page.keyboard.type('The synthetic receiving appointment was not attached to the intake packet.');
      await tabTo(page, page.getByLabel('Priority', { exact: true }), 'the priority field');
      await tabTo(page, page.getByRole('button', { name: 'Create exception', exact: true }), 'Create exception');
      await markLiveRegions(page);
      await page.keyboard.press('Enter');
      await expectStatus(page, 'Exception created.');
      const recordTitle = page.locator('.detail-heading h2');
      await expect(page.locator('.detail-heading .reference')).toHaveText(reference);
      await expectFocusShown(recordTitle, 'focus moves to the new record title');
      await expect(page.locator('.record-meta')).toContainText('Version 1');

      // Another tab saves version 2 while this one still shows version 1. That tab is not the keyboard user.
      const other = await context.newPage();
      await other.goto(page.url());
      await expect(other.locator('.record-meta')).toContainText('Version 1');
      const otherSelect = other.getByLabel('Assigned to', { exact: true });
      // The teammates arrive with the queue, which can land after the record itself.
      const teammates = () => otherSelect.locator('option').evaluateAll(options =>
        (options as HTMLOptionElement[]).filter(o => o.value !== '').map(o => o.value));
      await expect.poll(async () => (await teammates()).length, { message: 'the other tab lists at least two teammates' }).toBeGreaterThanOrEqual(2);
      const members = await teammates();
      await otherSelect.selectOption(members[members.length - 1]);
      await other.getByRole('button', { name: 'Save assignment', exact: true }).click();
      await expect(other.locator('.record-meta')).toContainText('Version 2');
      await other.close();
      await page.bringToFront();
      await expect(page.locator('.record-meta')).toContainText('Version 1');

      // The stale edit.
      const assignee = page.getByLabel('Assigned to', { exact: true });
      const saveAssignment = page.getByRole('button', { name: 'Save assignment', exact: true });
      await expect(recordTitle).toBeFocused();
      // Coming back to this tab can check the session again, which disables the field for a moment.
      await expect(assignee).toBeEnabled();
      await tabTo(page, assignee, 'the assignee field');
      await chooseNextOption(page, assignee);
      await tabTo(page, saveAssignment, 'Save assignment');
      await markLiveRegions(page);
      await page.keyboard.press('Enter');
      const stale = await expectAlert(page, 'Someone changed this exception');
      await expect(stale.getByRole('button', { name: 'Refresh record', exact: true }), 'focus reaches the stale edit warning').toBeFocused();

      // Refresh.
      await markLiveRegions(page);
      await page.keyboard.press('Enter');
      await expectStatus(page, 'Showing the first queue page and the latest saved record');
      await expect(page.locator('.record-meta')).toContainText('Version 2');
      await expect(recordTitle, 'focus moves to the refreshed record title').toBeFocused();

      // The interrupted response. The server commits the change and only the answer is dropped.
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
      await tabTo(page, assignee, 'the assignee field again');
      // The refreshed record is assigned to the last teammate, so the one above it is another teammate.
      await expect(assignee).toHaveValue(members[members.length - 1]);
      await page.keyboard.press('ArrowUp');
      await expect(assignee).toHaveValue(members[members.length - 2]);
      await tabTo(page, saveAssignment, 'Save assignment again');
      await markLiveRegions(page);
      await page.keyboard.press('Enter');
      const interrupted = await expectAlert(page, 'The response was interrupted');
      await expect(interrupted.getByRole('button', { name: 'Retry same change', exact: true }), 'focus reaches the interrupted response warning').toBeFocused();

      // Retry the same change.
      await markLiveRegions(page);
      await page.keyboard.press('Enter');
      await expectStatus(page, 'Assignment saved.');
      expect(attempts).toBe(2);
      await expect(page.locator('.record-meta')).toContainText('Version 3');
      await expect(recordTitle, 'focus moves to the record title after the retry').toBeFocused();

      // Resolve. The disabled Save assignment button is skipped.
      await tabTo(page, assignee, 'the assignee field on the way to the resolution');
      await tabTo(page, page.getByLabel('Resolution note', { exact: true }), 'the resolution note');
      await page.keyboard.type('Receiving attached the synthetic appointment and the packet is ready for handoff.');
      await tabTo(page, page.getByRole('button', { name: 'Confirm resolution', exact: true }), 'Confirm resolution');
      await markLiveRegions(page);
      await page.keyboard.press('Enter');
      await expectStatus(page, 'Exception resolved.');
      await expect(page.locator('.detail-heading .status-resolved')).toBeVisible();
      await expect(page.locator('.record-meta')).toContainText('Version 4');
      await expect(recordTitle, 'focus moves to the resolved record title').toBeFocused();
    } finally {
      await context.close();
    }
  });
}

// Opening the new exception form while a record is still loading cuts that load short. The focus move
// has to wait for the form and not for a record load that will never finish.
test('focus reaches the new exception form when it opens while a record loads', async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 }, colorScheme: 'light', baseURL });
  let release = () => {};
  const held = new Promise<void>(resolve => { release = resolve; });
  try {
    const page = await context.newPage();
    await page.goto('/');
    await page.getByLabel('Email address', { exact: true }).fill('alex@northline.example');
    await page.getByLabel('Password', { exact: true }).fill(demoPassword!);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    const row = page.locator('.exception-row').first();
    await expect(row).toBeVisible();
    await page.route(url => /^\/api\/exceptions\/[^/]+$/.test(url.pathname), async route => {
      await held;
      await route.continue().catch(() => undefined);
    }, { times: 1 });
    await row.focus();
    await page.keyboard.press('Enter');
    await expect(page.getByRole('status').filter({ hasText: 'Loading record...' })).toBeVisible();
    await page.getByRole('button', { name: 'New exception', exact: true }).focus();
    await page.keyboard.press('Enter');
    await expect(page.getByRole('heading', { name: 'New shipment exception', exact: true }), 'focus moves to the new exception form title').toBeFocused();
  } finally {
    release();
    await context.close();
  }
});
