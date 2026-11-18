const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');

const origin = process.env.OFFCUT_URL || 'http://127.0.0.1:8000';

(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    const code = "BROWSER-" + randomUUID().slice(0, 8).toUpperCase();
    await page.goto(origin + '/stock.html');
    await page.getByRole('link', { name: 'Register sheet' }).click();
    const form = page.locator('#sheet-form');
    for (const [label, value] of [
      ['Stock code', code], ['Material grade', 'S235'], ['Thickness (mm)', '1.250'],
      ['Width (mm)', '210'], ['Height (mm)', '130'], ['Location', code],
    ]) await form.getByLabel(label, { exact: true }).fill(value);
    await form.getByRole('button', { name: 'Save sheet' }).click();
    await page.getByText('Saved ' + code + '.', { exact: true }).waitFor();
    await page.getByRole('link', { name: 'Back to stock library' }).click();
    const filters = page.locator('#stock-filters');
    await filters.getByLabel('Location').fill(code);
    await filters.getByRole('button', { name: 'Filter sheets' }).click();
    const card = page.locator('article').filter({ has: page.getByRole('heading', { name: code }) });
    await card.getByRole('link', { name: 'Edit sheet' }).click();
    await page.getByText('Loaded saved sheet.').waitFor();
    await form.getByLabel('Width (mm)').fill('220');
    await form.getByRole('button', { name: 'Save sheet' }).click();
    await page.getByText('Saved ' + code + '.', { exact: true }).waitFor();
    await page.getByRole('link', { name: 'Back to stock library' }).click();
    await filters.getByLabel('Location').fill(code);
    await filters.getByRole('button', { name: 'Filter sheets' }).click();
    await card.getByText(/220 × 130/).waitFor();
    await card.getByRole('button', { name: 'Archive sheet' }).click();
    await card.getByText(code + ' · archived').waitFor();
    assert.deepEqual(errors, []);
    console.log('Passed stock registration, filtering, edit and archive in Chrome.');
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
