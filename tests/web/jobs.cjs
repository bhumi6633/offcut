const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const path = require('node:path');

const origin = process.env.OFFCUT_URL || 'http://127.0.0.1:8000';
const fixture = path.resolve(__dirname, '../../fixtures/dxf/translated.dxf');

(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    const code = 'JOB-' + randomUUID().slice(0, 8).toUpperCase();
    const material = 'S235-' + code;
    const name = 'Run ' + code;
    await page.goto(origin + '/stock-register.html');
    const stockForm = page.locator('#sheet-form');
    for (const [label, value] of [
      ['Stock code', code], ['Material grade', material], ['Thickness (mm)', '1.250'],
      ['Width (mm)', '210'], ['Height (mm)', '130'], ['Location', 'Test rack'],
    ]) await stockForm.getByLabel(label, { exact: true }).fill(value);
    await stockForm.getByRole('button', { name: 'Save sheet' }).click();
    await page.getByText('Saved ' + code + '.', { exact: true }).waitFor();
    await page.goto(origin + '/workspace.html');
    await page.locator('#dxf-file').setInputFiles(fixture);
    await page.getByText('Imported translated.dxf.', { exact: true }).waitFor();
    await page.getByLabel('Quantity for translated.dxf').fill('4');
    await page.getByLabel('Edge margin (mm)').fill('5');
    await page.getByLabel('Job name').fill(name);
    await page.getByLabel('Job material grade').fill(material);
    await page.getByLabel('Job thickness (mm)').fill('1.250');
    await page.getByRole('button', { name: 'Find compatible sheets' }).click();
    await page.getByText('1 compatible sheets shown.').waitFor();
    await page.getByLabel('Compatible sheet').selectOption({ label: code + ' · 210 × 130 mm' });
    await page.getByRole('button', { name: 'Save job', exact: true }).click();
    await page.getByText('Saved ' + name + '.', { exact: true }).waitFor();
    const jobId = await page.getByLabel('Saved job', { exact: true }).inputValue();
    assert.ok(jobId);
    await page.getByRole('button', { name: 'Solve saved job' }).click();
    await page.getByText('Opened validated saved run.', { exact: true }).waitFor();
    await page.locator('#nesting-summary').getByText(/4\/4 placed/).waitFor();
    const geometry = await page.locator('.nesting-instance').first().getAttribute('points');

    // A fresh context has no copy of the working draft or the layout.
    const fresh = await browser.newPage();
    fresh.on('pageerror', (error) => errors.push(error.message));
    await fresh.goto(origin + '/workspace.html');
    await fresh.getByLabel('Saved job', { exact: true }).selectOption({ label: name });
    await fresh.getByRole('button', { name: 'Open job', exact: true }).click();
    await fresh.getByText('Opened ' + name + '.', { exact: true }).waitFor();
    assert.equal(await fresh.getByLabel('Quantity for translated.dxf').inputValue(), '4');
    await fresh.getByRole('button', { name: 'Open saved run' }).click();
    await fresh.getByText('Opened validated saved run.', { exact: true }).waitFor();
    assert.equal(await fresh.locator('.nesting-instance').first().getAttribute('points'), geometry);

    await page.getByLabel('Quantity for translated.dxf').fill('3');
    await page.getByRole('button', { name: 'Save job', exact: true }).click();
    await page.getByText('Saved draft · revision 2').waitFor();
    await fresh.getByLabel('Quantity for translated.dxf').fill('2');
    await fresh.getByRole('button', { name: 'Save job', exact: true }).click();
    await fresh.getByText(/A newer revision exists/).waitFor();
    assert.equal(await fresh.getByLabel('Quantity for translated.dxf').inputValue(), '2');
    await fresh.getByLabel('Saved job', { exact: true }).selectOption(jobId);
    fresh.once('dialog', (dialog) => dialog.dismiss());
    await fresh.getByRole('button', { name: 'Open job', exact: true }).click();
    assert.equal(await fresh.getByLabel('Quantity for translated.dxf').inputValue(), '2');
    fresh.once('dialog', (dialog) => dialog.accept());
    await fresh.getByRole('button', { name: 'Reload saved job' }).click();
    await fresh.getByText('Saved draft · revision 2').waitFor();
    assert.equal(await fresh.getByLabel('Quantity for translated.dxf').inputValue(), '3');
    const runList = fresh.getByLabel('Saved run', { exact: true });
    await runList.locator('option').filter({ hasText: 'Historical' }).waitFor({ state: 'attached' });
    await runList.selectOption({ index: 1 });
    await fresh.getByRole('button', { name: 'Open saved run' }).click();
    await fresh.getByText(/Opened historical run/).waitFor();
    assert.equal(await fresh.locator('.nesting-instance').first().getAttribute('points'), geometry);
    assert.deepEqual(errors, []);
    console.log('Passed register stock, import DXF, save, compare and persist, reopen in a fresh browser, preserve dirty draft on revision conflict, and inspect historical layout.');
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
