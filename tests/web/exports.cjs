const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const { readFile } = require('node:fs/promises');
const { chromium } = require('playwright');

const origin = process.env.OFFCUT_URL || 'http://127.0.0.1:8000';

(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage({ acceptDownloads: true, viewport: { width: 1920, height: 1080 } });
    async function post(route, data) {
      const response = await page.request.post(origin + route, { data });
      assert.ok(response.ok(), await response.text());
      return response.json();
    }
    const job = await post('/api/jobs', {
      name: 'Export check ' + randomUUID(), grade: 'S235', thickness_mm: '2.000',
      sheet: { width_mm: 60, height_mm: 100 }, edge_margin_mm: 0, part_spacing_mm: 0,
      parts: [{ part_id: 'panel', filename: 'panel.dxf', quantity: 2, allowed_rotations: [0, 90],
        outline_mm: [[0, 0], [100, 0], [100, 60], [0, 60]] }],
    });
    const run = await post(`/api/jobs/${job.id}/runs`, { revision: job.revision, mode: 'baseline' });
    const button = page.getByRole('button', { name: 'Download', exact: true });
    await page.goto(origin + '/workspace.html');
    assert.equal(await button.isDisabled(), true);
    await page.goto(`${origin}/part-details.html?job=${job.id}&run=${run.id}`);
    const canvas = page.locator('#nesting-preview');
    const placement = page.locator('#nesting-inspector');
    await canvas.getByText(/1\/2 placed/).waitFor();
    assert.equal(await page.locator('main').getByText(/% utilization/).filter({ visible: true }).count(), 1);
    const stockText = await canvas.locator('#nesting-stock-details').innerText();
    assert.equal(await page.locator('main').getByText(stockText, { exact: true })
      .filter({ visible: true }).count(), 1);
    assert.equal(await placement.getByText(/utilization|mm stock/).count(), 0);
    const svg = canvas.locator('svg');
    const svgBox = await svg.boundingBox();
    const placementBox = await placement.boundingBox();
    assert.ok(svgBox.x + svgBox.width < placementBox.x);
    assert.ok(svgBox.y + svgBox.height < 1040, 'Layout should fit above the desktop footer');
    const instance = svg.getByRole('button', { name: 'panel.dxf · panel:1' });
    const points = await instance.getAttribute('points');
    const bounds = await svg.getAttribute('viewBox');
    await instance.click();
    assert.equal(await placement.locator('#nesting-instance').inputValue(), 'panel:1');
    await canvas.getByRole('button', { name: 'Zoom In', exact: true }).click();
    assert.notEqual(await svg.getAttribute('viewBox'), bounds);
    await canvas.getByRole('button', { name: 'Fit Bed', exact: true }).click();
    assert.equal(await svg.getAttribute('viewBox'), bounds);
    assert.equal(await instance.getAttribute('points'), points);
    await page.setViewportSize({ width: 390, height: 900 });
    assert.ok(await svg.evaluate((el) => el.getBoundingClientRect().bottom) <
      await placement.evaluate((el) => el.getBoundingClientRect().top));
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.setViewportSize({ width: 1920, height: 1080 });
    await page.getByText('Saved run details', { exact: true }).click();
    await page.locator('.workbench-run-details').getByText(run.id, { exact: true }).waitFor();
    const format = page.getByLabel('Format', { exact: true });
    for (const extension of ['dxf', 'svg', 'json', 'csv']) {
      await format.selectOption(extension);
      const pending = page.waitForEvent('download');
      await button.click();
      const download = await pending;
      assert.equal(download.suggestedFilename(), `offcut-${run.id}-shelf_baseline_v1.${extension}`);
      const content = await readFile(await download.path(), 'utf8');
      if (extension === 'dxf') assert.match(content, /LWPOLYLINE/);
      if (extension === 'svg') assert.match(content, /<svg[\s>]/);
      if (extension === 'csv') assert.match(content, /panel,panel:1,90/);
      if (extension === 'json') {
        const audit = JSON.parse(content);
        assert.equal(audit.run_id, run.id);
        assert.equal(audit.placements[0].rotation_deg, 90);
        assert.equal(audit.unplaced.length, 1);
      }
    }
    await page.route('**/export/csv?*', (route) => route.fulfill({
      status: 422, json: { code: 'invalid_saved_layout', message: 'The saved layout failed validation.' },
    }));
    await button.click();
    await page.getByText('The saved layout failed validation.').waitFor();

    for (const name of ['gcode', 'toolpath']) {
      await page.goto(`${origin}/${name}.html`);
      assert.equal(await page.locator('#btn-export-nc').isDisabled(), true);
      assert.equal(await page.locator('#btn-send-dnc').isDisabled(), true);
      assert.equal(await page.locator('#btn-setup-sheet').isDisabled(), true);
    }
    console.log('Saved layout downloads and machine preview controls passed.');
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
