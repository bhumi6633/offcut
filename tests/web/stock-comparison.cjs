const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const path = require('node:path');
const { chromium } = require('playwright');

const origin = process.env.OFFCUT_URL || 'http://127.0.0.1:8000';

(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const tag = 'COMPARE-' + randomUUID().slice(0, 8).toUpperCase();
    const page = await browser.newPage();
    const codes = { small: tag + '-SMALL', best: tag + '-BEST', large: tag + '-LARGE' };
    for (const [code, width, height] of [[codes.small, '110', '65'], [codes.best, '210', '65'], [codes.large, '270', '100']]) {
      await page.goto(origin + '/stock-register.html');
      const sheet = page.locator('#sheet-form');
      for (const [label, value] of [
        ['Stock code', code], ['Material grade', tag], ['Thickness (mm)', '1.250'],
        ['Width (mm)', width], ['Height (mm)', height], ['Location', tag],
      ]) await sheet.getByLabel(label, { exact: true }).fill(value);
      await sheet.getByRole('button', { name: 'Save sheet' }).click();
      await page.getByText('Saved ' + code + '.', { exact: true }).waitFor();
    }

    await page.goto(origin + '/workspace.html');
    await page.locator('#dxf-upload:enabled').waitFor();
    await page.locator('#dxf-file').setInputFiles(path.join(__dirname, '../../fixtures/dxf/rectangle.dxf'));
    await page.getByText('Imported rectangle.dxf.', { exact: true }).waitFor();
    await page.getByLabel('Quantity for rectangle.dxf').fill('2');
    await page.getByLabel('Job name').fill(tag);
    await page.getByLabel('Job material grade').fill(tag);
    await page.getByLabel('Job thickness (mm)').fill('1.250');
    await page.getByRole('button', { name: 'Save job', exact: true }).click();
    await page.getByText('Saved ' + tag + '.', { exact: true }).waitFor();

    const open = page.getByRole('button', { name: 'Compare stock', exact: true });
    await open.click();
    for (const code of Object.values(codes)) await page.getByRole('checkbox', { name: new RegExp(code) }).check();
    await page.getByText('3 of 5 selected').waitFor();
    await page.getByRole('button', { name: 'Evaluate selected stock' }).click();
    const results = page.locator('#stock-comparison-results article');
    const card = (code) => results.filter({ has: page.getByRole('heading', { name: code, exact: true }) });
    const best = card(codes.best);
    await best.getByText('Recommended among evaluated stock').waitFor({ timeout: 30000 });
    await card(codes.small).getByText(/1\/2 placed · 83.92% utilization/).waitFor();
    await card(codes.large).getByText(/2\/2 placed · 44.44% utilization/).waitFor();
    await best.getByText(/2\/2 placed · 87.91% utilization/).waitFor();
    assert.deepEqual(await results.locator('h3').allTextContents(), [codes.best, codes.large, codes.small]);
    assert.equal(await page.getByLabel('Compatible sheet').inputValue(), '');
    await best.getByRole('link', { name: 'Open layout' }).click();
    await page.locator('#nesting-inspector-summary').getByText(/2\/2 placed/).waitFor();

    await page.goBack();
    await open.click();
    const use = best.getByRole('button', { name: 'Use ' + codes.best + ' in draft' });
    await page.getByLabel('Job name').fill(tag + ' unsaved');
    assert.equal(await use.isDisabled(), true);
    await page.getByLabel('Job name').fill(tag);
    await use.click();
    await page.getByText('Stock selected in the draft. Choose Save job to keep the change.').waitFor();
    assert.match(await page.getByLabel('Compatible sheet').locator('option:checked').innerText(), new RegExp(codes.best));
    await page.reload();
    await page.getByRole('button', { name: 'Save job', exact: true }).click();
    await page.getByText('Saved ' + tag + '.', { exact: true }).waitFor();
    await open.click();
    await best.getByText(/Historical/).waitFor();
    assert.equal(await use.count(), 0);

    await page.goto(origin + '/stock.html');
    const filters = page.locator('#stock-filters');
    await filters.getByLabel('Location').fill(tag);
    await filters.getByRole('button', { name: 'Filter sheets' }).click();
    for (const code of Object.values(codes)) {
      await page.locator('article').filter({ has: page.getByRole('heading', { name: code, exact: true }) })
        .getByText(tag + ' · available', { exact: true }).waitFor();
    }
    console.log('PASS real stock comparison, ranked layouts, draft protection, selection, save, and unchanged inventory');
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
