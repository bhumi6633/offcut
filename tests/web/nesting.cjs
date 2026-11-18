const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');

const origin = process.env.OFFCUT_URL || 'http://127.0.0.1:8000';
const rectangle = path.resolve(__dirname, '../../fixtures/dxf/rectangle.dxf');
const endpoint = '**/api/nesting/solve';

(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage();
    const pageErrors = [];
    page.on('pageerror', (error) => pageErrors.push(error.message));
    await page.goto(origin + '/workspace.html');
    await page.locator('#dxf-file').setInputFiles(rectangle);
    await page.getByText('Imported rectangle.dxf.', { exact: true }).waitFor();

    const generate = page.locator('#nesting-generate');
    const quantity = page.getByLabel('Quantity for rectangle.dxf');
    const width = page.getByLabel('Sheet width (mm)');
    const height = page.getByLabel('Sheet height (mm)');
    const summary = page.locator('#nesting-summary');
    await quantity.fill('4');
    await width.fill('210');
    await height.fill('130');
    await page.getByLabel('Edge margin (mm)').fill('5');
    await generate.click();
    await summary.getByText(/87\.9120879% utilization · 4\/4 placed · 0 unplaced/).waitFor();
    assert.equal(await page.locator('.nesting-instance').count(), 4);
    assert.equal(await page.locator('.nesting-sheet').getAttribute('width'), '210');
    assert.equal(await page.locator('.nesting-instance').first().getAttribute('points'), '5,125 105,125 105,65 5,65');
    await page.getByRole('button', { name: 'rectangle.dxf · part-1:4' }).click();
    await page.getByRole('link', { name: 'Inspect placement' }).click();
    await page.getByText('rectangle.dxf · part-1:4', { exact: true }).last().waitFor();
    assert.equal(await page.locator('#nesting-instance').inputValue(), 'part-1:4');
    assert.equal(await page.locator('#nesting-position-x').innerText(), '105 mm');
    assert.equal(await page.locator('#nesting-position-y').innerText(), '65 mm');
    assert.equal(await page.locator('#nesting-rotation').innerText(), '0°');
    await page.locator('#nesting-inspector').getByRole('link', { name: 'Back to workspace' }).click();
    assert.equal(await quantity.inputValue(), '4');
    assert.equal(await width.inputValue(), '210');
    assert.equal(await page.getByRole('button', { name: 'rectangle.dxf · part-1:4' }).getAttribute('aria-pressed'), 'true');

    await quantity.fill('5');
    await page.getByRole('heading', { name: /Previous result · Inputs changed/ }).waitFor();
    assert.equal(await page.locator('.nesting-instance').count(), 4);
    await page.route(endpoint, (route) => route.abort());
    await generate.click();
    await page.getByText(/nesting API is unavailable/).waitFor();
    assert.equal(await page.locator('.nesting-instance').count(), 4);
    await page.unroute(endpoint);

    let release;
    const gate = new Promise((resolve) => { release = resolve; });
    await page.route(endpoint, async (route) => {
      await gate;
      await route.continue().catch(() => {});
    });
    const firstRequest = page.waitForRequest((request) => request.url().endsWith('/api/nesting/solve'));
    await generate.click();
    await firstRequest;
    await quantity.fill('6');
    release();
    await page.unrouteAll({ behavior: 'wait' });
    assert.equal(await page.locator('#nesting-heading').innerText(), 'Baseline · Validated · Previous result · Inputs changed');
    await summary.getByText(/4\/4 placed/).waitFor();

    await generate.click();
    await summary.getByText(/Partial layout.*4\/6 placed · 2 unplaced/).waitFor();
    await page.getByText('2 × rectangle.dxf · Baseline found no placement').waitFor();
    await quantity.fill('1');
    await width.fill('60');
    await height.fill('100');
    await page.getByLabel('Edge margin (mm)').fill('0');
    await generate.click();
    await summary.getByText(/No instances placed.*0\/1 placed/).waitFor();
    await page.getByLabel('Allow 90° for rectangle.dxf').check();
    await generate.click();
    await summary.getByText(/100% utilization · 1\/1 placed/).waitFor();
    await page.getByRole('link', { name: 'Inspect placement' }).click();
    await page.locator('#nesting-rotation').getByText('90°', { exact: true }).waitFor();
    assert.deepEqual(pageErrors, []);
    console.log('Passed DXF import, quantity and sheet setup, validated polygons and metrics, selection, navigation, stale response, API failure, partial/empty layout, and rotation checks.');
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
