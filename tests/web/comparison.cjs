const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');

const origin = process.env.OFFCUT_URL || 'http://127.0.0.1:8000';
const fixture = (name) => path.resolve(__dirname, '../../fixtures/dxf', name + '.dxf');

(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    await page.goto(origin + '/workspace.html');
    for (const name of ['interlocking_a', 'interlocking_b']) {
      await page.locator('#dxf-file').setInputFiles(fixture(name));
      await page.getByText('Imported ' + name + '.dxf.', { exact: true }).waitFor();
    }
    await page.getByLabel('Sheet width (mm)').fill('100');
    await page.getByLabel('Sheet height (mm)').fill('100');
    await page.getByRole('link', { name: 'Compare nesting strategies' }).click();
    await page.getByRole('button', { name: 'Run comparison' }).click();
    const shelf = page.locator('article').filter({ has: page.getByRole('heading', { name: 'Shelf baseline' }) });
    const contour = page.locator('article').filter({ has: page.getByRole('heading', { name: 'Contour candidate' }) });
    await shelf.getByText('64%', { exact: true }).waitFor();
    await contour.getByText('100%', { exact: true }).waitFor();
    await contour.getByText('Recommended', { exact: true }).waitFor();
    assert.equal(await shelf.locator('polygon').count(), 1);
    assert.equal(await contour.locator('polygon').count(), 2);
    await shelf.getByRole('button', { name: 'Select Shelf baseline' }).click();
    await page.getByRole('heading', { name: 'Shelf baseline preview' }).waitFor();
    assert.equal(await page.locator('#compare-preview polygon').count(), 1);
    await contour.getByRole('button', { name: 'Select Contour candidate' }).click();
    await page.getByRole('heading', { name: 'Contour candidate preview' }).waitFor();
    await page.getByRole('button', { name: 'Apply to workspace' }).click();
    await page.getByRole('heading', { name: 'Contour candidate · Validated' }).waitFor();
    await page.getByRole('button', { name: 'interlocking_b.dxf · part-2:1' }).click();
    await page.getByRole('link', { name: 'Inspect placement' }).click();
    await page.locator('#nesting-part-name').getByText(/interlocking_b\.dxf/).waitFor();
    assert.equal(await page.locator('#nesting-position-x').innerText(), '40 mm');
    assert.equal(await page.locator('#nesting-position-y').innerText(), '40 mm');
    await page.locator('#nesting-inspector').getByRole('link', { name: 'Back to workspace' }).click();
    await page.getByLabel('Sheet width (mm)').fill('110');
    await page.getByRole('link', { name: 'Compare nesting strategies' }).click();
    await page.getByText(/Workspace inputs changed/).waitFor();
    assert.equal(await page.getByRole('button', { name: 'Apply to workspace' }).isDisabled(), true);
    await page.route('**/api/nesting/compare', (route) => route.abort());
    await page.getByRole('button', { name: 'Run comparison' }).click();
    await page.getByText(/comparison API is unavailable/).waitFor();
    assert.equal(await page.getByRole('button', { name: 'Apply to workspace' }).isDisabled(), true);
    assert.deepEqual(errors, []);
    console.log('Passed DXF import, strategy metrics and thumbnails, preview selection, apply, placement inspection, stale comparison and failed request checks.');
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
