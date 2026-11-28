const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { execFile } = require('node:child_process');
const { randomUUID } = require('node:crypto');
const path = require('node:path');
const { promisify } = require('node:util');

const origin = process.env.OFFCUT_URL || 'http://127.0.0.1:8000';
const isolated = process.env.OFFCUT_TEST_DATABASE_URL;
const api = path.resolve(__dirname, '../../apps/api');
const python = process.env.OFFCUT_TEST_PYTHON || path.join(api, '.venv/bin/python');

async function runWorker(operation) {
  const script = [
    'import sys',
    'from threading import Event',
    'from uuid import UUID, uuid4',
    'from offcut_api.solve_queue import claim',
    'from offcut_api.worker import run_attempt',
    'lease = claim(uuid4(), operation_id=UUID(sys.argv[1]))',
    'assert lease is not None',
    'run_attempt(lease, Event())',
  ].join('\n');
  await promisify(execFile)(python, ['-c', script, operation], {
    cwd: api, env: { ...process.env, OFFCUT_DATABASE_URL: isolated }, timeout: 15000,
  });
}

(async () => {
  assert.ok(isolated && /\/offcut_test_[^/?]+(?:\?|$)/.test(isolated),
    'Set OFFCUT_TEST_DATABASE_URL and point the local API at that dedicated test database.');
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    const seed = await page.request.post(origin + '/api/jobs', { data: {
      name: 'Background browser ' + randomUUID() + ' ' + 'W'.repeat(60), grade: 'S235', thickness_mm: '1.250',
      sheet: { width_mm: 100, height_mm: 60 }, part_spacing_mm: 0, edge_margin_mm: 0,
      parts: [{ part_id: 'panel', filename: 'rectangle.dxf', quantity: 1, allowed_rotations: [0],
        outline_mm: [[0,0],[100,0],[100,60],[0,60]] }],
    } });
    assert.equal(seed.status(), 201);
    const job = await seed.json();
    const settings = origin + '/solver-settings.html?job=' + job.id;
    const endpoint = '**/api/jobs/' + job.id + '/solve-operations';
    await page.setViewportSize({ width: 390, height: 850 });
    await page.goto(settings);
    await page.locator('#background-job').selectOption(job.id);
    const widths = await page.evaluate(() => ({
      viewport: innerWidth,
      content: document.documentElement.scrollWidth,
    }));
    assert.ok(widths.content <= widths.viewport, 'Saved-job picker overflowed the narrow viewport');
    await page.setViewportSize({ width: 1280, height: 720 });
    await page.getByLabel('Strategy').selectOption('baseline');
    let operation;
    let idempotencyKey;
    await page.route(endpoint, async (route) => {
      if (route.request().method() !== 'POST') {
        await route.continue();
        return;
      }
      idempotencyKey = route.request().postDataJSON().idempotency_key;
      const response = await route.fetch();
      assert.equal(response.status(), 202);
      operation = await response.json();
      await route.fulfill({ status: 408, json: { message: 'Submission response lost' } });
    });
    await page.getByRole('button', { name: 'Submit background solve' }).click();
    await page.getByText(/Submission outcome is unknown/).waitFor();
    await page.unroute(endpoint);
    await page.goto(origin + '/index.html');
    await page.goto(settings);
    const retryRequest = page.waitForRequest((request) => request.method() === 'POST' && request.url().endsWith('/solve-operations'));
    await page.getByRole('button', { name: 'Retry original submission' }).click();
    assert.equal((await retryRequest).postDataJSON().idempotency_key, idempotencyKey);
    const card = page.locator('[data-operation="' + operation.id + '"]');
    await card.getByRole('heading', { name: 'Queued' }).waitFor();
    await page.getByRole('link', { name: 'View solve operations' }).click();
    await card.getByRole('heading', { name: 'Queued' }).waitFor();

    await page.route('**/api/jobs/' + job.id + '/solve-operations?*', (route) => route.abort());
    await page.getByRole('button', { name: 'Refresh operations' }).click();
    await page.getByText(/Connection interrupted/).waitFor();
    assert.equal(await card.getByRole('heading', { name: 'Queued' }).isVisible(), true);
    await page.unrouteAll({ behavior: 'wait' });
    await runWorker(operation.id);
    await card.getByRole('heading', { name: 'Validated result saved' }).waitFor();
    await card.getByRole('link', { name: 'View result' }).click();
    await page.locator('#nesting-heading').getByText(/Validated · Saved run/).waitFor();
    await page.locator('#nesting-summary').getByText(/100% utilization/).waitFor();
    assert.match(page.url(), /part-details\.html\?job=.*&run=/);

    await page.goto(settings);
    await page.getByRole('button', { name: 'Submit background solve' }).click();
    const queued = page.locator('article').filter({ has: page.getByRole('heading', { name: 'Queued', exact: true }) });
    await queued.getByRole('button', { name: 'Cancel solve' }).click();
    await page.getByRole('heading', { name: 'Cancelled', exact: true }).waitFor();
    assert.deepEqual(errors, []);
    console.log('Passed durable submission with same-key retry, navigation, interrupted polling, real background solve, result view and cancellation.');
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
