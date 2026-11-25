const assert = require('node:assert/strict');
const { execFile } = require('node:child_process');
const path = require('node:path');
const { promisify } = require('node:util');
const { chromium } = require('playwright');

const origin = process.env.OFFCUT_URL || 'http://127.0.0.1:8000';
const database = process.env.OFFCUT_TEST_DATABASE_URL;
const api = path.resolve(__dirname, '../../apps/api');

async function seedFailure() {
  // Fault injection is restricted to the test subprocess. The production
  // supervisor reconstructs the outlines and persists the rejected evidence.
  const script = `
import json, sys
from threading import Event
sys.path.insert(0, "tests")
from test_worker import baseline_payload, owned, run_attempt, scripted, submit_job

job, _, operation = submit_job()
lease = owned(operation)
_, serialized = baseline_payload(lease)
layout = json.loads(serialized)
for part, x in zip(layout["placements"], (1, 50)):
    delta = x - part["x_mm"]
    part["x_mm"] = x
    part["outline_mm"] = [[px + delta, py] for px, py in part["outline_mm"]]
envelope = json.dumps({"result": layout})
child = "from pathlib import Path; import sys; (Path(sys.argv[1])/'result.json').write_text(" + repr(envelope) + ")"
run_attempt(lease, Event(), spawn=scripted(child))
print(json.dumps({"job": job["id"], "operation": operation["id"]}))
`;
  const { stdout } = await promisify(execFile)(process.env.OFFCUT_TEST_PYTHON || path.join(api, '.venv/bin/python'), ['-c', script], {
    cwd: api, timeout: 15000, env: { ...process.env, OFFCUT_DATABASE_URL: database },
  });
  return JSON.parse(stdout);
}

(async () => {
  assert.match(database || '', /\/offcut_test_[^/?]+(?:\?|$)/, 'Use an isolated test database shared with the running API.');
  const { job, operation } = await seedFailure();
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage();
    await page.goto(origin + '/solver-diagnostics.html?job=' + job);
    const card = page.locator(`article[data-operation="${operation}"]`);
    const open = card.getByRole('button', { name: 'Inspect placement issues' });
    const picker = page.locator('#placement-issue');
    const detail = page.locator('#placement-issue-detail');
    const highlighted = page.locator('#placement-diagnostics-canvas .placement-issue-highlight');
    await open.click();
    await detail.getByText(/Required 5 mm.*Measured 1 mm/).waitFor();
    assert.deepEqual(await highlighted.evaluateAll((paths) => paths.map((p) => p.dataset.instanceId)), ['panel:1']);
    assert.equal(await page.locator('#placement-diagnostics-canvas').isVisible(), true);
    assert.equal(await picker.evaluate((element) => document.activeElement === element), true);
    await picker.press('2');
    await detail.getByText(/panel:1, panel:2/).waitFor();
    assert.deepEqual(await highlighted.evaluateAll((paths) => paths.map((p) => p.dataset.instanceId)), ['panel:1', 'panel:2']);
    assert.equal(await card.getByRole('link', { name: 'View result' }).count(), 0);
    await page.reload();
    await open.click();
    await detail.getByText(/Measured 1 mm/).waitFor();
    assert.deepEqual(await highlighted.evaluateAll((paths) => paths.map((p) => p.dataset.instanceId)), ['panel:1']);
    console.log('PASS persisted validation diagnostics, keyboard selection, canonical highlights, and reload');
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
