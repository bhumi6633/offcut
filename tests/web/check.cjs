const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const root = path.resolve(__dirname, '../..');
const upload = (name) => path.join(root, 'fixtures/dxf', name + '.dxf');

(async () => {
  const browser = await chromium.launch({
    channel: 'chrome',
    headless: true,
  });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const consoleErrors = [];
    const pageErrors = [];
    const missingResources = [];
    page.on('response', (response) => {
      if (response.status() === 404 && !new URL(response.url()).pathname.endsWith('/favicon.ico')) {
        missingResources.push(response.url());
      }
    });
    page.on('pageerror', (error) => pageErrors.push(error.message));
    page.on('console', (message) => {
      if (message.type() === 'error') consoleErrors.push(message.text());
    });
    const origin = process.env.OFFCUT_URL || 'http://127.0.0.1:8000';
    const endpoint = '**/api/parts/import-dxf';
    const status = page.locator('#dxf-status');
    await page.goto(origin + '/');
    await page.getByRole('button', { name: 'About Offcut' }).click();
    await page.getByRole('button', { name: 'Try It Now' }).click();
    await page.getByRole('link', { name: /Import DXF Part Files/ }).click();
    console.log('Opened workspace from homepage');
    assert.match(page.url(), /workspace\.html/);
    await page.getByText('NO IMPORTED PARTS').waitFor();
    await page.getByRole('button', { name: 'View sample', exact: true }).click();
    await page.getByText('DEMO QUEUE (4 ENTRIES)').waitFor();
    const choose = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: /Import Profile/ }).click();
    await (await choose).setFiles(upload('translated'));
    await page.getByText('Imported translated.dxf.', { exact: true }).waitFor();
    assert.equal(await page.locator('#dxf-outline polygon').getAttribute('points'), '0,60 100,60 100,0 0,0');
    assert.equal(await page.getByText('HEAD TRAVEL:', { exact: false }).isVisible(), false);
    assert.equal(await page.getByText('DEMO STOCK YIELD:').isVisible(), false);
    await page.locator('#dxf-preview').getByRole('link', { name: 'Part inspector' }).click();
    await page.locator('#dxf-area').getByText('6,000 mm²', { exact: true }).waitFor();
    assert.equal(await page.locator('#dxf-width').innerText(), '100 mm');
    assert.equal(await page.locator('#dxf-height').innerText(), '60 mm');
    assert.equal(await page.locator('#dxf-vertices').innerText(), '4');
    assert.equal(await page.getByText('Stock Yield Engine').isVisible(), false);
    await page.locator('#dxf-inspector').getByRole('link', { name: 'Back to workspace' }).click();
    await page.locator('#dxf-preview-filename').getByText('translated.dxf').waitFor();
    await page.locator('#dxf-file').setInputFiles(upload('self_intersecting'));
    await status.getByText(/intersect or touch/).waitFor();
    assert.equal(await page.locator('#dxf-preview-filename').innerText(), 'translated.dxf');

    const concave = require('node:fs').readFileSync(upload('concave'), 'base64');
    await page.locator('#dxf-upload').evaluate((target, data) => {
      const transfer = new DataTransfer();
      const bytes = Uint8Array.from(atob(data), (char) => char.charCodeAt(0));
      transfer.items.add(new File([bytes], 'dropped-concave.dxf'));
      target.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: transfer }));
    }, concave);
    await status.getByText('Imported dropped-concave.dxf.').waitFor();
    assert.equal((await page.locator('#dxf-outline polygon').getAttribute('points')).split(' ').length, 6);

    await page.locator('#dxf-file').setInputFiles(upload('unitless'));
    await page.getByLabel('Drawing units').selectOption('in');
    await page.getByRole('button', { name: 'Retry import' }).click();
    await status.getByText('Imported unitless.dxf.').waitFor();
    await page.locator('#dxf-preview').getByRole('link', { name: 'Part inspector' }).click();
    await page.locator('#dxf-width').getByText('2,540 mm').waitFor();
    await page.locator('#dxf-inspector').getByRole('link', { name: 'Back to workspace' }).click();

    await page.locator('#dxf-preview-filename').getByText('unitless.dxf').waitFor();
    await page.route(endpoint, route => route.abort());
    await page.locator('#dxf-file').setInputFiles(upload('rectangle'));
    await status.getByText(/import API is unavailable/).waitFor();
    assert.equal(await page.locator('#dxf-preview-filename').innerText(), 'unitless.dxf');
    await page.unroute(endpoint);

    let release;
    let firstIntercepted;
    let requestCount = 0;
    const gate = new Promise(resolve => { release = resolve; });
    const arrived = new Promise(resolve => { firstIntercepted = resolve; });
    await page.route(endpoint, async route => {
      if (++requestCount === 1) {
        firstIntercepted();
        await gate;
      }
      await route.continue().catch(() => {});
    });
    await page.locator('#dxf-file').setInputFiles(upload('rectangle'));
    await Promise.race([
      arrived,
      new Promise((_, reject) => {
        const timer = setTimeout(() => reject(new Error('First upload did not reach the endpoint')), 5000);
        timer.unref();
      }),
    ]);
    assert.equal(await page.locator('#dxf-upload').getAttribute('aria-busy'), 'true');
    await page.locator('#dxf-file').setInputFiles(upload('inches'));
    await status.getByText('Imported inches.dxf.').waitFor();
    release();
    await page.unrouteAll({ behavior: 'wait' });
    assert.equal(await page.locator('#dxf-preview-filename').innerText(), 'inches.dxf');

    await page.getByRole('button', { name: 'Show demo layout' }).click();
    await page.getByText('DEMO · DRY-RUN SIM').waitFor();
    await page.getByRole('button', { name: 'translated.dxf · Imported DXF' }).click();
    await page.locator('#dxf-preview-filename').getByText('translated.dxf').waitFor();

    const pages = ['workspace','part-details','solver','solver-settings','solver-diagnostics','toolpath','gcode','stock','stock-register','stock-reports'];
    for (const name of pages) {
      const response = await page.goto(origin + '/' + name + '.html');
      assert.equal(response.status(), 200, name);
      assert.ok(await page.locator('main').count(), name);
    }
    await page.getByText('Illustrative savings and reports · sample figures only').waitFor();
    await page.setViewportSize({ width: 390, height: 850 });
    await page.goto(origin + '/workspace.html');
    const uploadButton = page.getByRole('button', { name: /Import Profile/ });
    await page.locator('#dxf-upload:enabled').waitFor();
    await uploadButton.focus();
    const keyboardPicker = page.waitForEvent('filechooser');
    await uploadButton.press('Enter');
    await (await keyboardPicker).setFiles(upload('rectangle'));
    await status.getByText('Imported rectangle.dxf.').waitFor();
    for (const name of ['workspace', 'part-details', 'solver', 'solver-settings', 'stock-register', 'gcode']) {
      await page.goto(origin + '/' + name + '.html');
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name);
    }

    const unexpected = consoleErrors.filter(text => !/ERR_FAILED|status of (404|422)|ERR_CERT_AUTHORITY_INVALID/.test(text));
    assert.deepEqual(unexpected, []);
    assert.deepEqual(pageErrors, []);
    assert.deepEqual(missingResources, []);
    console.log('Passed browser checks for homepage and all ten workspace pages, file picker, drag-and-drop, Y-up SVG, native metrics, navigation persistence, unit retry, failed import, API unavailable, stale response, and demo selection.');
    console.log('Browser console errors observed:', consoleErrors);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
