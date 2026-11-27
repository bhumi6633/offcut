const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const path = require('node:path');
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

async function checkWorkspace(page) {
  await go(page, '/workspace.html');
  const navFitsHeader = await page.locator('header').evaluate((header) => {
    const bounds = header.getBoundingClientRect();
    return [...header.querySelectorAll('nav a')].every((link) => {
      const box = link.getBoundingClientRect();
      return box.top >= bounds.top && box.bottom <= bounds.bottom;
    });
  });
  assert.ok(navFitsHeader, 'Main navigation clipped vertically');
  const profile = page.getByRole('button', { name: 'Local workspace menu' });
  const menu = page.locator('#local-workspace');
  const home = menu.getByRole('link', { name: 'Home' });
  await profile.click();
  await menu.getByText('Local workspace', { exact: true }).waitFor();
  assert.equal(await home.evaluate((link) => document.activeElement === link), true);
  await page.keyboard.press('Tab');
  assert.equal(await menu.getByRole('link', { name: 'Settings' }).evaluate(
    (link) => document.activeElement === link), true);
  await page.keyboard.press('Escape');
  await menu.waitFor({ state: 'hidden' });
  assert.equal(await profile.evaluate((button) => document.activeElement === button), true);
  await profile.press('Enter');
  await menu.waitFor();
  await page.mouse.click(200, 70);
  await menu.waitFor({ state: 'hidden' });

  await page.getByRole('button', { name: 'View sample', exact: true }).click();
  const mirrorButtons = page.getByRole('button', { name: 'Mirror sample part (preview only)' });
  assert.equal(await mirrorButtons.count(), 2);
  for (const mirror of await mirrorButtons.all()) assert.equal(await mirror.isDisabled(), true);
  const flat = page.getByRole('button', { name: /2D Flat Layout/ });
  const iso = page.getByRole('button', { name: /3D Isometric/ });
  const kerf = page.getByRole('button', { name: /Kerf Overlay/ });
  const plate = page.locator('svg[viewBox="0 0 540 270"]');
  await kerf.click();
  assert.match(await plate.evaluate((svg) => svg.style.filter), /drop-shadow/);
  await iso.click();
  assert.equal(await plate.evaluate((svg) => svg.style.filter), '');
  assert.equal(await iso.getAttribute('aria-pressed'), 'true');
  assert.match(await plate.evaluate((svg) => svg.style.transform), /perspective/);
  await page.getByRole('button', { name: 'Zoom In', exact: true }).click();
  assert.equal(await page.locator('#demo-zoom').textContent(), '115%');
  await page.getByRole('button', { name: 'Zoom Out', exact: true }).click();
  assert.equal(await page.locator('#demo-zoom').textContent(), '100%');
  await page.getByRole('button', { name: /Fit Bed/ }).click();
  assert.equal(await flat.getAttribute('aria-pressed'), 'true');
  await kerf.click();
  await page.getByRole('button', { name: 'Reset Origin' }).click();
  assert.equal(await plate.evaluate((svg) => svg.style.filter), '');
  assert.equal(await page.getByRole('button', { name: 'Clear Bed (preview only)' }).isDisabled(), true);
  assert.equal(await page.getByRole('button', { name: 'Align Common Lines (preview only)' }).isDisabled(), true);
  const generate = page.getByRole('button', { name: /Generate baseline layout/ });
  await generate.click();
  await page.getByText('Import a DXF part before generating a baseline layout.').waitFor();

  const name = 'Navigation browser ' + randomUUID();
  const nameField = page.getByLabel('Job name');
  await nameField.fill(name);
  await profile.click();
  await home.click();
  assert.equal(new URL(page.url()).pathname, '/index.html');
  await page.goBack();
  assert.equal(await nameField.inputValue(), name);
  await page.getByText('Unsaved draft', { exact: true }).waitFor();

  const upload = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: /Import Profile/ }).click();
  await (await upload).setFiles(path.join(__dirname, '../../fixtures/dxf/rectangle.dxf'));
  await page.getByText('Imported rectangle.dxf.').waitFor();
  await generate.click();
  await page.locator('#nesting-heading').getByText(/Baseline · Validated/).waitFor();

  const layout = page.locator('#nesting-preview');
  const stock = layout.locator('.nesting-sheet');
  const instance = layout.locator('[data-instance]');
  const bounds = await layout.locator('svg').getAttribute('viewBox');
  const outline = await instance.getAttribute('points');
  const id = await instance.getAttribute('data-instance');
  await layout.getByRole('button', { name: 'Zoom In', exact: true }).click();
  assert.notEqual(await layout.locator('svg').getAttribute('viewBox'), bounds);
  await layout.getByRole('button', { name: '3D Isometric', exact: true }).click();
  assert.notEqual(await layout.locator('svg').evaluate((svg) => getComputedStyle(svg).transform), 'none');
  await layout.getByRole('button', { name: 'Fit Bed', exact: true }).click();
  assert.equal(await layout.locator('svg').getAttribute('viewBox'), bounds);
  assert.equal(await instance.getAttribute('points'), outline);
  assert.equal(await stock.getAttribute('width'), '200');
  await layout.getByRole('button', { name: 'Clear Bed', exact: true }).click();
  await page.getByRole('heading', { name: 'Bed cleared' }).waitFor();
  await page.reload();
  await page.getByRole('heading', { name: 'Bed cleared' }).waitFor();
  assert.equal(await layout.isVisible(), false);
  assert.equal(await page.getByText('DEMO QUEUE (4 ENTRIES)').isVisible(), false);
  await page.getByRole('button', { name: 'Show baseline layout' }).click();
  assert.equal(await instance.getAttribute('data-instance'), id);
  assert.equal(await instance.getAttribute('points'), outline);

  const rename = page.getByRole('textbox', { name: 'Part name for rectangle.dxf' });
  await rename.fill('Demo panel');
  await rename.press('Tab');
  await page.getByRole('button', { name: 'Demo panel · Imported DXF' }).waitFor();
  await page.getByRole('button', { name: 'Remove Demo panel', exact: true }).click();
  await page.getByRole('button', { name: 'Undo part removal' }).click();
  await page.getByRole('button', { name: 'Demo panel · Imported DXF' }).waitFor();
  await page.locator('#dxf-preview').getByRole('group', { name: 'Canvas view' }).waitFor();

  await page.getByLabel('Material grade').fill('S235');
  await page.getByLabel('Thickness (mm)').fill('2');
  await page.getByLabel('Part spacing (mm)').fill('3');
  const save = page.waitForResponse((response) => response.request().method() === 'POST' &&
    new URL(response.url()).pathname === '/api/jobs');
  await page.getByRole('button', { name: 'Save job', exact: true }).click();
  const job = await (await save).json();
  await page.getByText('Saved ' + name + '.', { exact: true }).waitFor();
  const settings = page.getByRole('link', { name: 'Solver settings', exact: true });
  await settings.click();
  assert.equal(new URL(page.url()).searchParams.get('job'), job.id);
  await page.locator('#background-job').locator('option:checked').filter({ hasText: name }).waitFor({ state: 'attached' });
  await page.goBack();
  assert.equal(await page.getByLabel('Part spacing (mm)').inputValue(), '3');
  await profile.click();
  await menu.getByRole('link', { name: 'Settings' }).click();
  assert.equal(new URL(page.url()).searchParams.get('job'), job.id);
  const response = await page.request.get(origin + '/api/jobs/' + job.id);
  assert.ok(response.ok());
  const saved = await response.json();
  assert.equal(Number(saved.part_spacing_mm), 3);
  assert.equal(saved.parts[0].filename, 'Demo panel');
  assert.equal(saved.parts[0].part_id, id.split(':')[0]);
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
        const home = page.getByRole('link', { name: 'Offcut home', exact: true });
        await home.click();
        assert.equal(new URL(page.url()).pathname, '/index.html');
        await page.goBack();
        assert.equal(new URL(page.url()).pathname, '/' + name + '.html');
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
      await checkWorkspace(page);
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
