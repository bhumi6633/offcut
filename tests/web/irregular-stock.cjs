const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const path = require('node:path');

const origin = process.env.OFFCUT_URL || 'http://127.0.0.1:8000';
const arm = path.resolve(__dirname, '../../fixtures/dxf/remnant_arm.dxf');

async function post(page, endpoint, data) {
  const response = await page.request.post(origin + endpoint, { data });
  assert.ok(response.ok(), await response.text());
  return response.json();
}

async function seedRemnant(page, trade) {
  const root = await post(page, '/api/stock', {
    code: trade + '-ROOT', grade: trade, thickness_mm: '2.500',
    width_mm: 100, height_mm: 100, location: trade,
  });
  const job = await post(page, '/api/jobs', {
    name: trade + ' first cut', grade: trade, thickness_mm: '2.500', stock_id: root.id,
    sheet: { width_mm: 100, height_mm: 100 }, edge_margin_mm: 0, part_spacing_mm: 0,
    parts: [{ part_id: 'square', filename: 'fixture-square.dxf', outline_mm: [[0, 0], [60, 0], [60, 60], [0, 60]],
      quantity: 1, allowed_rotations: [0] }],
  });
  const run = await post(page, '/api/jobs/' + job.id + '/runs', { revision: job.revision, mode: 'baseline' });
  const proposal = await post(page, '/api/jobs/' + job.id + '/runs/' + run.id + '/remnant-proposals', {});
  const completion = await post(page, '/api/remnants/proposals/' + proposal.id + '/confirm', {
    idempotency_key: randomUUID(),
    attestation: { layout_matches_cut: true, parent_was_used: true, pieces_are_separate: true, outlines_are_usable: true },
    pieces: [{ kind: 'component', component_id: 'region-1', code: trade + '-MID', location: trade }],
  });
  return completion.retained[0].stock_id;
}

(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    const trade = 'REUSE-' + randomUUID().slice(0, 8).toUpperCase();
    const remnantId = await seedRemnant(page, trade);
    await page.goto(origin + '/stock.html');
    await page.locator('#stock-filters').getByLabel('Location').fill(trade);
    await page.getByRole('button', { name: 'Filter sheets' }).click();
    const card = page.locator('article').filter({ has: page.getByRole('heading', { name: trade + '-MID', exact: true }) });
    await card.getByText(/6,400 mm²/).waitFor();
    await card.getByRole('link', { name: 'Load to nest bed' }).click();
    await page.getByRole('heading', { name: 'Selected remnant outline' }).waitFor();
    await page.getByText(/6,400 mm² actual stock area/).waitFor();
    assert.equal((await page.locator('polygon.nesting-stock-polygon').getAttribute('points')).split(' ').length, 6);
    assert.equal(await page.getByLabel('Compatible sheet').inputValue(), remnantId);
    await page.locator('#dxf-file').setInputFiles(arm);
    await page.getByText('Imported remnant_arm.dxf.', { exact: true }).waitFor();
    await page.getByLabel('Job name').fill(trade + ' second cut');
    await page.getByRole('button', { name: 'Save job', exact: true }).click();
    await page.getByText('Saved ' + trade + ' second cut.', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Solve saved job' }).click();
    await page.getByText('Opened validated saved run.', { exact: true }).waitFor();
    await page.locator('#nesting-summary').getByText(/62.5% utilization.*6,400 mm² actual stock area/).waitFor();
    await page.getByRole('link', { name: 'Compare nesting strategies' }).click();
    await page.getByText('Shelf baseline · Not applicable', { exact: true }).waitFor();
    await page.getByText(/Contour on remnant · Validated · 62.5%/).waitFor();
    assert.equal(await page.getByRole('button', { name: 'Run comparison' }).isDisabled(), true);

    const reopened = await browser.newPage();
    reopened.on('pageerror', (error) => errors.push(error.message));
    await reopened.goto(origin + '/workspace.html');
    await reopened.getByLabel('Saved job', { exact: true }).selectOption({ label: trade + ' second cut' });
    await reopened.getByRole('button', { name: 'Open job', exact: true }).click();
    await reopened.getByText('Opened ' + trade + ' second cut.', { exact: true }).waitFor();
    await reopened.getByRole('button', { name: 'Open saved run' }).click();
    await reopened.getByText('Opened validated saved run.', { exact: true }).waitFor();
    await reopened.getByRole('link', { name: 'Inspect placement' }).click();
    await reopened.locator('#nesting-position-y').getByText('60 mm', { exact: true }).waitFor();
    await reopened.getByRole('button', { name: 'Preview nominal remainder' }).click();
    await reopened.getByText(/2,400 mm² · 1 connected regions/).waitFor();
    assert.equal(await reopened.locator('#remnant-inspector-svg path.remnant-stock').count(), 1);
    await reopened.getByRole('link', { name: 'Review retained pieces' }).click();
    await reopened.getByRole('button', { name: 'Retain region-1' }).click();
    await reopened.getByLabel('Retained stock code').fill(trade + '-CHILD');
    for (const checkbox of await reopened.locator('#remnant-inputs input[type=checkbox]:visible').all()) await checkbox.check();
    await reopened.getByRole('button', { name: 'Confirm cut and register retained pieces' }).click();
    await reopened.getByText(/Confirmed retained area 2,400 mm²/).waitFor();
    await reopened.getByRole('link', { name: 'View generation history for ' + trade + '-CHILD' }).click();
    const lineage = reopened.locator('#lineage-stocks');
    await lineage.getByText(trade + '-ROOT · consumed').waitFor();
    await lineage.getByText(trade + '-MID · consumed').waitFor();
    await lineage.getByText(trade + '-CHILD · available').waitFor();
    await lineage.getByText('Local origin in parent: (60, 0) mm', { exact: true }).waitFor();
    assert.deepEqual(errors, []);
    console.log('Passed irregular stock selection, actual contour and utilization, baseline applicability, saved run reload, second completion and three-generation lineage.');
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
