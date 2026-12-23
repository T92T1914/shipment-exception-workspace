// Reads the report and the axe results that playwright.a11y.config.ts leaves behind and fails unless
// every accessibility test ran once with the status it should have, the planted run with the retry
// button name removed failed only because the gate found button-name on that button, and the stored
// axe results hold every scan with no violation at wcag2a and wcag2aa.
// Run it from frontend after the tests: node tests/a11y/check-report.mjs
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const directory = process.argv[2] ?? 'test-results-a11y';
const report = JSON.parse(readFileSync(join(directory, 'results.json'), 'utf-8'));
const axe = JSON.parse(readFileSync(join(directory, 'axe', 'axe-results.json'), 'utf-8'));
const problems = [];
const plain = text => (text ?? '').replace(/\u001b\[[0-9;]*m/g, '');

// Every test in every file, so a title used twice cannot hide behind the count.
const runs = [];
const walk = suite => {
  for (const spec of suite.specs ?? []) for (const run of spec.tests) runs.push({ title: spec.title, run });
  for (const child of suite.suites ?? []) walk(child);
};
report.suites.forEach(walk);
const tests = new Map(runs.map(({ title, run }) => [title, run]));

const widths = ['1280px', '390px'];
const schemes = ['light', 'dark'];
const removedTitle = 'planted run with the retry button name removed';
const expected = [
  ...widths.flatMap(width => schemes.map(scheme => [`axe scans of the seven screens at ${width} in ${scheme} mode`, 'passed'])),
  ['planted run with the retry button name kept', 'passed'],
  [removedTitle, 'failed'],
  ...widths.map(width => [`keyboard only journey at ${width}`, 'passed']),
  ['focus reaches the new exception form when it opens while a record loads', 'passed'],
];
for (const [title, status] of expected) {
  const run = tests.get(title);
  const results = run?.results ?? [];
  if (!run) problems.push(`${title} did not run`);
  else if (run.expectedStatus !== status || results.length !== 1 || results[0].status !== status) {
    problems.push(`${title} ran ${results.length} times and ended ${results.at(-1)?.status ?? 'without a result'}, and one ${status} run was expected`);
  }
}
if (runs.length !== expected.length || tests.size !== runs.length) problems.push(`the report holds ${runs.length} tests under ${tests.size} titles and ${expected.length} were expected`);

const gateLabel = 'interrupted-response at 1280px in light mode has no violation at wcag2a and wcag2aa';
const errors = (tests.get(removedTitle)?.results?.[0]?.errors ?? []).map(error => plain(error.message));
if (errors.length !== 1 || !errors[0].includes(gateLabel) || !errors[0].includes('button-name')) {
  problems.push(`the removed planted run must fail with one error, the gate finding button-name, and it reported ${errors.length} errors`);
  for (const message of errors) problems.push(`  ${message.split('\n').slice(0, 3).join(' / ')}`);
}

const screens = ['login', 'queue-loading', 'queue', 'new-exception', 'detail', 'stale-conflict', 'interrupted-response', 'resolved-history'];
const tagSets = Object.keys(axe.tagSets);
for (const width of widths) for (const scheme of schemes) for (const screen of screens) for (const tagSet of tagSets) {
  const found = axe.scans.filter(s => s.width === width && s.scheme === scheme && s.screen === screen && s.tagSet === tagSet);
  if (found.length !== 1) problems.push(`${screen} at ${width} in ${scheme} mode for ${tagSet} appears ${found.length} times in the axe results`);
}
const expectedScans = widths.length * schemes.length * screens.length * tagSets.length;
if (axe.scans.length !== expectedScans) problems.push(`the axe results hold ${axe.scans.length} scans and ${expectedScans} were expected`);
for (const s of axe.scans.filter(s => s.tagSet === 'revised508' && s.violations.length)) {
  problems.push(`${s.screen} at ${s.width} in ${s.scheme} mode has violations at the gate: ${s.violations.map(v => v.rule).join(', ')}`);
}

const planted = guard => axe.planted.filter(s => s.planted === guard && s.tagSet === 'revised508');
const kept = planted('kept');
const removed = planted('removed');
if (kept.length !== 1 || kept[0].violations.length !== 0) problems.push('the kept planted run must leave one gate scan with no violation');
if (removed.length !== 1 || removed[0].violations.length !== 1 || removed[0].violations[0].rule !== 'button-name' || removed[0].violations[0].nodes.length !== 1) {
  problems.push('the removed planted run must leave one gate scan with a single button-name violation on one node');
}

if (problems.length) {
  console.error(problems.join('\n'));
  process.exit(1);
}
console.log(`${expected.length} tests ran as expected. ${axe.scans.length} scans hold no violation at the gate, and the planted run failed only on button-name.`);
