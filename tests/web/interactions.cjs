const assert = require('node:assert/strict');
const { chromium } = require('playwright');

const origin = process.env.OFFCUT_URL || 'http://127.0.0.1:8000';
const navigation = {
  workspace: ['header', 'toolpath'],
  'part-details': ['.offcut-subnav', 'workspace'],
  solver: ['.offcut-subnav', 'solver-settings'],
  'solver-settings': ['.offcut-subnav', 'solver-diagnostics'],
  'solver-diagnostics': ['.offcut-subnav', 'solver'],
  stock: ['.offcut-subnav', 'stock-register'],
  'stock-register': ['.offcut-subnav', 'stock-reports'],
  'stock-reports': ['.offcut-subnav', 'stock'],
  toolpath: ['.offcut-subnav', 'gcode'],
  gcode: ['.offcut-subnav', 'toolpath'],
};

async function go(page, path) {
  const response = await page.goto(origin + path, { waitUntil: 'load' });
  assert.ok(response.ok(), path);
}

async function checkHomepage(page) {
  await go(page, '/');
  const about = page.getByRole('button', { name: /^About Offcut$/i });
  assert.equal(await page.locator('#modal-about button').first().evaluate((button) => {
    button.focus();
    return document.activeElement === button;
  }), false);
  await about.focus();
  await page.keyboard.press('Enter');
  const aboutDialog = page.getByRole('dialog', { name: 'About Offcut' });
  await aboutDialog.waitFor();
  assert.ok(await aboutDialog.evaluate((dialog) => dialog.contains(document.activeElement)));
  await aboutDialog.getByRole('button', { name: 'Try It Now' }).click();
  const getStarted = page.getByRole('dialog', { name: 'Get started with Offcut' });
  await getStarted.getByRole('button', { name: 'Read Specs First' }).click();
  await aboutDialog.waitFor();
  await page.keyboard.press('Escape');
  assert.equal(await getStarted.getByRole('button', { name: 'Read Specs First' })
    .evaluate((button) => button === document.activeElement), true);
  await page.keyboard.press('Escape');
  assert.equal(await about.evaluate((button) => button === document.activeElement), true);
}

async function checkSampleSearch(page) {
  const rows = page.locator('#gcode-scroll-body > div > div');
  const all = await rows.count();
  const search = page.getByRole('textbox', { name: 'Find in sample G-code' });
  await search.fill('  m102 ');
  const matches = await rows.filter({ visible: true }).allTextContents();
  assert.ok(matches.length > 0 && matches.length < all);
  assert.ok(matches.every((line) => line.includes('M102')));
  await search.fill('no-matching-program-line');
  await page.getByText('No matching sample lines', { exact: true }).waitFor();
  assert.equal(await rows.filter({ visible: true }).count(), 0);
  await search.clear();
  assert.equal(await rows.filter({ visible: true }).count(), all);
}

(async () => {
  const browser = await chromium.launch({ channel: 'chrome' });
  try {
    for (const width of [1440, 390]) {
      const page = await browser.newPage({ viewport: { width, height: 900 } });
      page.setDefaultTimeout(8000);
      const issues = [];
      page.on('pageerror', (error) => issues.push(error.message));
      page.on('console', (message) => {
        if (message.type() === 'error' && !message.location().url.endsWith('/favicon.ico')) {
          issues.push(message.text());
        }
      });
      page.on('requestfailed', (request) => {
        if (request.failure()?.errorText !== 'net::ERR_ABORTED') issues.push(request.url());
      });
      page.on('response', (response) => {
        if (response.status() >= 400 && !response.url().endsWith('/favicon.ico')) {
          issues.push(response.status() + ' ' + response.url());
        }
      });

      await checkHomepage(page);
      for (const [name, [nav, destination]] of Object.entries(navigation)) {
        await go(page, '/' + name + '.html');
        const status = page.getByRole('button', { name: /System Status/ });
        if (width === 1440) {
          await status.click();
          const dialog = page.getByRole('dialog', { name: 'System Status' });
          await dialog.getByText('API and database are ready.', { exact: true }).waitFor();
          await page.keyboard.press('Escape');
          await dialog.waitFor({ state: 'hidden' });
          assert.equal(await status.evaluate((button) => button === document.activeElement), true);
        }
        for (const tool of ['Sheet Clamps', 'Kerf & Lead-in']) {
          assert.equal(await page.getByRole('button', { name: tool + ' (preview only)' }).isDisabled(), true);
        }
        if (name === 'workspace') {
          const mirrorButtons = page.getByRole('button', { name: 'Mirror sample part (preview only)' });
          assert.equal(await mirrorButtons.count(), 2);
          for (const mirror of await mirrorButtons.all()) assert.equal(await mirror.isDisabled(), true);
        }
        if (name === 'stock-register') {
          await page.getByText('SCANNER UNAVAILABLE · PREVIEW ONLY').waitFor();
          assert.equal(await page.getByRole('button', { name: /Trigger Recalibration/ }).isDisabled(), true);
          assert.equal(await page.getByRole('button', { name: 'Save sheet' }).isEnabled(), true);
        }
        if (name === 'gcode') {
          await checkSampleSearch(page);
          const config = page.getByTitle('Configure Post / Controller Settings');
          await config.click();
          const preview = page.getByRole('dialog', { name: /Machine post-processor/i });
          await preview.getByText(/Preview only\. Offcut cannot apply/).waitFor();
          assert.equal(await preview.getByRole('button', { name: /Apply.*re-generate G-code/i }).isDisabled(), true);
          await page.keyboard.press('Escape');
          await preview.waitFor({ state: 'hidden' });
          assert.equal(await config.evaluate((button) => button === document.activeElement), true);
        }
        if (name === 'toolpath') {
          assert.equal(await page.locator('#layer-cuts').isDisabled(), true);
          await page.locator('#layer-rapids').uncheck();
          await page.locator('#layer-g00-rapids').waitFor({ state: 'hidden' });
          await page.locator('#layer-rapids').check();
          await page.locator('#layer-g00-rapids').waitFor({ state: 'visible' });
          await page.locator('#btn-play-pause').click();
          await page.locator('#btn-play-pause').getByText('RESUME').waitFor();
        }
        await page.locator(nav).locator(`a[href="${destination}.html"]`).click();
        assert.equal(new URL(page.url()).pathname, `/${destination}.html`);
      }
      assert.deepEqual(issues, [], 'Browser errors at ' + width + 'px');
      if (width === 1440) {
        await go(page, '/workspace.html');
        let finishCheck;
        const heldCheck = new Promise((resolve) => { finishCheck = resolve; });
        await page.route('**/ready', async (route) => {
          await heldCheck;
          await route.fulfill({ status: 503, contentType: 'application/json', body: '{}' });
        });
        await page.getByRole('button', { name: /System Status/ }).click();
        const readiness = page.getByRole('dialog', { name: 'System Status' });
        try {
          await readiness.getByText('Checking API and database…').waitFor();
        } finally {
          finishCheck();
        }
        await readiness.getByText(/Readiness check failed/).waitFor();
        await readiness.getByRole('button', { name: 'Close' }).click();
        await readiness.waitFor({ state: 'hidden' });
      }
      await page.close();
      console.log('Interaction checks passed on all eleven pages at ' + width + ' px');
    }
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
