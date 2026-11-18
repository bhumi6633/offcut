const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const path = require('node:path');

const origin = process.env.OFFCUT_URL || 'http://127.0.0.1:8000';
const fixture = (name) => path.resolve(__dirname, '../../fixtures/dxf', name + '.dxf');

(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    const parentCode = 'CUT-' + randomUUID().slice(0, 8).toUpperCase();
    const childCode = parentCode + '-R';
    const material = 'S235-' + parentCode;
    await page.goto(origin + '/stock-register.html');
    const stockForm = page.locator('#sheet-form');
    for (const [label, value] of [
      ['Stock code', parentCode], ['Material grade', material], ['Thickness (mm)', '1.250'],
      ['Width (mm)', '200'], ['Height (mm)', '100'], ['Location', parentCode],
    ]) await stockForm.getByLabel(label, { exact: true }).fill(value);
    await stockForm.getByRole('button', { name: 'Save sheet' }).click();
    await page.getByText('Saved ' + parentCode + '.', { exact: true }).waitFor();
    await page.goto(origin + '/workspace.html');
    await page.locator('#dxf-file').setInputFiles(fixture('rectangle'));
    await page.getByText('Imported rectangle.dxf.', { exact: true }).waitFor();
    await page.getByLabel('Job name').fill(parentCode);
    await page.getByLabel('Job material grade').fill(material);
    await page.getByLabel('Job thickness (mm)').fill('1.250');
    await page.getByRole('button', { name: 'Find compatible sheets' }).click();
    await page.getByLabel('Compatible sheet').selectOption({ label: parentCode + ' · 200 × 100 mm' });
    const parentId = await page.getByLabel('Compatible sheet').inputValue();
    await page.getByRole('button', { name: 'Save job', exact: true }).click();
    await page.getByText('Saved ' + parentCode + '.', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Solve saved job' }).click();
    await page.getByText('Opened validated saved run.', { exact: true }).waitFor();
    await page.getByRole('link', { name: 'Inspect placement' }).click();
    await page.getByRole('button', { name: 'Preview nominal remainder' }).click();
    await page.getByText(/14,000 mm² · 1 connected regions/).waitFor();
    assert.equal((await (await page.request.get(origin + '/api/stock/' + parentId)).json()).status, 'available');
    await page.getByRole('link', { name: 'Review retained pieces' }).click();

    await page.getByRole('button', { name: 'Retain region-1' }).click();
    await page.getByLabel('Retained stock code').fill('UNUSED-TEST');
    await page.getByRole('button', { name: 'Validate retained pieces' }).click();
    await page.getByText(/Validated proposed area 14,000 mm²/).waitFor();
    await page.getByRole('button', { name: 'Remove retained piece' }).click();
    await page.locator('#retained-file').setInputFiles(fixture('interlocking_b'));
    await page.getByText(/Outline imported/).waitFor();
    await page.getByLabel('Retained stock code').fill(childCode);
    await page.getByLabel('Retained location').fill(parentCode);
    await page.getByLabel('X (mm)', { exact: true }).fill('100');
    await page.getByLabel('Rotation', { exact: false }).selectOption('90');
    await page.getByRole('button', { name: 'Validate retained pieces' }).click();
    await page.getByText(/Validated proposed area 3,600 mm²/).waitFor();
    for (const checkbox of await page.locator('#remnant-inputs input[type=checkbox]:visible').all()) {
      await checkbox.check();
    }

    const endpoint = '**/api/remnants/proposals/*/confirm';
    let originalKey;
    await page.route(endpoint, async (route) => {
      originalKey = route.request().postDataJSON().idempotency_key;
      const response = await route.fetch();
      assert.equal(response.status(), 200);
      await route.fulfill({ status: 408, json: { message: 'Confirmation response timed out' } });
    });
    await page.getByRole('button', { name: 'Confirm cut and register retained pieces' }).click();
    await page.getByText(/Confirmation outcome is unknown/).waitFor();
    await page.unroute(endpoint);
    await page.reload();
    await page.getByText(/An earlier confirmation is pending/).waitFor();
    const retried = page.waitForRequest((request) => request.url().endsWith('/confirm'));
    await page.getByRole('button', { name: 'Retry original confirmation' }).click();
    assert.equal((await retried).postDataJSON().idempotency_key, originalKey);
    await page.getByText(/Confirmed retained area 3,600 mm²/).waitFor();
    await page.getByRole('link', { name: 'Stock library', exact: true }).last().click();
    await page.locator('#stock-filters').getByLabel('Location').fill(parentCode);
    await page.getByRole('button', { name: 'Filter sheets' }).click();
    const parent = page.locator('article').filter({ has: page.getByRole('heading', { name: parentCode, exact: true }) });
    const child = page.locator('article').filter({ has: page.getByRole('heading', { name: childCode, exact: true }) });
    await parent.getByText(/· consumed/).waitFor();
    await child.getByText(/· available/).waitFor();
    assert.match(await child.getByRole('link', { name: 'Load to nest bed' }).getAttribute('href'), /workspace\.html\?stock=/);
    await child.getByRole('link', { name: 'Open source saved run' }).click();
    await page.locator('#nesting-inspector-summary').getByText(/Validated · Saved run/).waitFor();
    assert.match(page.url(), /part-details\.html\?job=.*&run=/);
    assert.deepEqual(errors, []);
    console.log('Passed stock registration, saved layout, read-only proposal, alignment and review, lost-response retry, consumed parent, confirmed child and source-run lineage.');
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
