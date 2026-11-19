const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const { mkdir, readFile } = require('node:fs/promises');
const path = require('node:path');

const origin = process.env.OFFCUT_URL || 'http://127.0.0.1:8000';
const fixture = (file) => path.join(__dirname, '../../fixtures/dxf', file + '.dxf');

async function upload(page, file, status) {
  await page.locator('#dxf-upload:enabled').waitFor();
  const picker = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: /Import Profile/ }).click();
  await (await picker).setFiles(fixture(file));
  await page.locator('#dxf-status').getByText(status).waitFor();
}

async function checkInputs(page, files) {
  for (const file of files) {
    assert.equal(await page.getByLabel('Quantity for ' + file + '.dxf').inputValue(), '1');
    assert.equal(await page.getByLabel('Allow 90° for ' + file + '.dxf').isChecked(), false);
  }
  assert.equal(await page.getByLabel('Edge margin (mm)').inputValue(), '0');
  assert.equal(await page.getByLabel('Part spacing (mm)').inputValue(), '0');
}

async function solve(page, job) {
  await page.getByRole('link', { name: 'Solve in background' }).click();
  await page.locator('#background-submit').getByLabel('Saved job').selectOption({ label: job + ' · rev 1' });
  await page.getByText('No background solves for this job.').waitFor();
  await page.getByLabel('Strategy').selectOption('comparison');
  await page.getByRole('button', { name: 'Submit background solve' }).click();
  const card = page.locator('#background-list article').filter({
    has: page.getByRole('heading', { name: 'Validated result saved' }),
  });
  await card.getByRole('link', { name: 'View result' }).waitFor({ timeout: 30000 });
  await page.getByRole('link', { name: 'View solve operations' }).click();
  await page.reload();
  await card.getByRole('link', { name: 'View result' }).click();
  await page.locator('#nesting-inspector-summary').getByText(/Validated · Saved run/).waitFor();
}

(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  const screenshots = process.env.OFFCUT_DEMO_SCREENSHOTS;
  if (screenshots) await mkdir(screenshots, { recursive: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, acceptDownloads: true });
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    const tag = 'SYNTHETIC-' + randomUUID().slice(0, 6).toUpperCase();
    const first = tag + ' Interlock';
    const second = tag + ' Reuse';
    const parent = tag + '-SHEET';
    const child = tag + '-REMNANT';
    const grade = 'S235';
    const thickness = '2.000';
    const shot = async (locator, name) => {
      if (screenshots) await locator.screenshot({ path: path.join(screenshots, name + '.png') });
    };
    const stockFilters = page.locator('#stock-filters');

    await page.goto(origin + '/stock.html');
    await stockFilters.getByLabel('Location').fill(tag);
    await stockFilters.getByRole('button', { name: 'Filter sheets' }).click();
    await page.getByText('No saved sheets match these filters.').waitFor();
    await page.getByRole('link', { name: 'Register sheet' }).click();
    const sheet = page.locator('#sheet-form');
    for (const [label, value] of [
      ['Stock code', parent], ['Material grade', grade], ['Thickness (mm)', thickness],
      ['Width (mm)', '100'], ['Height (mm)', '140'], ['Location', tag],
    ]) await sheet.getByLabel(label, { exact: true }).fill(value);
    await sheet.getByRole('button', { name: 'Save sheet' }).click();
    await page.getByText('Saved ' + parent + '.', { exact: true }).waitFor();

    await page.goto(origin + '/');
    await page.getByRole('button', { name: 'About Offcut' }).click();
    await page.getByRole('button', { name: 'Try It Now' }).click();
    await page.getByRole('link', { name: /Import DXF Part Files/ }).click();
    await upload(page, 'malformed', /valid ASCII DXF|DXF.*could not|malformed/i);
    await page.route('**/api/parts/import-dxf', async (route) => {
      await page.locator('#dxf-status').getByText(/Uploading and inspecting/).waitFor();
      await route.continue();
    }, { times: 1 });
    await upload(page, 'interlocking_a', 'Imported interlocking_a.dxf.');
    await page.locator('#dxf-preview').getByRole('link', { name: 'Part inspector' }).click();
    await page.locator('#dxf-width').getByText('100 mm', { exact: true }).waitFor();
    await page.locator('#dxf-height').getByText('100 mm', { exact: true }).waitFor();
    await page.locator('#dxf-area').getByText('6,400 mm²', { exact: true }).waitFor();
    await shot(page.locator('#dxf-inspector'), 'part-inspection');
    await page.locator('#dxf-inspector').getByRole('link', { name: 'Back to workspace' }).click();
    await upload(page, 'interlocking_b', 'Imported interlocking_b.dxf.');
    await checkInputs(page, ['interlocking_a', 'interlocking_b']);
    await page.getByLabel('Job name').fill(first);
    await page.getByLabel('Job material grade').fill(grade);
    await page.getByLabel('Job thickness (mm)').fill(thickness);
    await page.getByRole('button', { name: 'Find compatible sheets' }).click();
    await page.getByLabel('Compatible sheet').selectOption({ label: parent + ' · 100 × 140 mm' });
    await page.getByRole('button', { name: 'Save job', exact: true }).click();
    await page.getByText('Saved ' + first + '.', { exact: true }).waitFor();
    await solve(page, first);
    await page.locator('#nesting-inspector-summary').getByText(/Contour.*71\.428/).waitFor();
    const savedRun = new URL(page.url()).searchParams.get('run');
    await page.goto(origin + '/workspace.html');
    await page.getByLabel('Saved job', { exact: true }).selectOption({ label: first });
    await page.getByRole('button', { name: 'Open job', exact: true }).click();
    await page.getByText('Opened ' + first + '.', { exact: true }).waitFor();
    await page.getByLabel('Saved run', { exact: true }).selectOption(savedRun);
    await page.getByRole('button', { name: 'Open saved run' }).click();
    const recorded = page.locator('#job-run-strategy');
    await recorded.selectOption('shelf');
    await page.locator('#nesting-heading').getByText(/Baseline/).waitFor();
    await page.locator('#nesting-summary').getByText(/45\.714.*1\/2 placed/).waitFor();
    await recorded.selectOption('contour');
    await page.locator('#nesting-summary').getByText(/2\/2 placed/).waitFor();
    await page.getByRole('link', { name: 'Inspect placement' }).click();
    await page.getByRole('button', { name: 'Preview nominal remainder' }).click();
    await page.getByText(/4,000 mm² · 1 connected regions/).waitFor();
    await shot(page.locator('#remnant-inspector'), 'nominal-remainder');
    await page.getByRole('link', { name: 'Review retained pieces' }).click();
    await page.getByRole('button', { name: 'Retain region-1' }).click();
    await page.getByLabel('Retained stock code').fill(child);
    await page.getByLabel('Retained location').fill(tag);
    await page.getByLabel('Confirmation notes').fill('SIMULATED PHYSICAL CONFIRMATION — synthetic browser demo. No cut took place.');
    await page.getByRole('button', { name: 'Validate retained pieces' }).click();
    await page.getByText(/Validated proposed area 4,000 mm²/).waitFor();
    for (const checkbox of await page.locator('#remnant-inputs input[type=checkbox]:visible').all()) await checkbox.check();
    await page.getByRole('button', { name: 'Confirm cut and register retained pieces' }).click();
    await page.getByText(/Confirmed retained area 4,000 mm²/).waitFor();
    await page.getByRole('link', { name: 'View generation history for ' + child }).click();
    const lineage = page.locator('#lineage-stocks');
    await lineage.getByText(parent + ' · consumed').waitFor();
    await lineage.getByText(child + ' · available').waitFor();
    await shot(page.locator('#stock-lineage-panel'), 'stock-lineage');

    // A fresh browser context starts the second job with an empty upload queue.
    const reuse = await browser.newPage({ viewport: { width: 1440, height: 1000 }, acceptDownloads: true });
    reuse.on('pageerror', (error) => errors.push(error.message));
    await reuse.goto(origin + '/stock.html');
    await reuse.locator('#stock-filters').getByLabel('Location').fill(tag);
    await reuse.getByRole('button', { name: 'Filter sheets' }).click();
    await reuse.locator('article').filter({ has: reuse.getByRole('heading', { name: child, exact: true }) })
      .getByRole('link', { name: 'Load to nest bed' }).click();
    await reuse.getByRole('heading', { name: 'Selected remnant outline' }).waitFor();
    await upload(reuse, 'remnant_arm', 'Imported remnant_arm.dxf.');
    await checkInputs(reuse, ['remnant_arm']);
    await reuse.getByLabel('Job name').fill(second);
    await reuse.getByRole('button', { name: 'Save job', exact: true }).click();
    await reuse.getByText('Saved ' + second + '.', { exact: true }).waitFor();
    await solve(reuse, second);
    await reuse.locator('#nesting-inspector-summary').getByText(/Contour on remnant.*100%/).waitFor();
    await reuse.reload();
    await reuse.locator('#nesting-inspector-summary').getByText(/Contour on remnant.*100%/).waitFor();

    const formats = reuse.getByLabel('Format', { exact: true });
    for (const format of ['dxf', 'svg', 'json', 'csv']) {
      await formats.selectOption(format);
      const pending = reuse.waitForEvent('download');
      await reuse.getByRole('button', { name: 'Download', exact: true }).click();
      const download = await pending;
      assert.ok(download.suggestedFilename().endsWith('.' + format));
      const bytes = await readFile(await download.path(), 'utf8');
      if (format === 'dxf') assert.match(bytes, /LWPOLYLINE/);
      if (format === 'svg') assert.match(bytes, /<svg[\s>]/);
      if (format === 'csv') assert.match(bytes, /run_id,stock_id,part_id/);
      if (format === 'json') {
        const audit = JSON.parse(bytes);
        assert.equal(audit.algorithm, 'contour_stock_v2');
        assert.equal(audit.metrics.placed_area_mm2, 4000);
        assert.equal(audit.metrics.sheet_area_mm2, 4000);
      }
    }
    assert.deepEqual(errors, []);
    console.log('PASS browser-only synthetic walkthrough, real background jobs, remnant reuse, reload, and four downloads');
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
