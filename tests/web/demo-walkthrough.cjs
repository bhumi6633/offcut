const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const { mkdir, readFile } = require('node:fs/promises');
const { execFile } = require('node:child_process');
const { promisify } = require('node:util');
const path = require('node:path');

const origin = process.env.OFFCUT_URL || 'http://127.0.0.1:8000';
const acceptance = process.env.OFFCUT_DEMO_COMPARE_STOCK === '1';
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

async function solve(page, job, revision) {
  await page.getByRole('link', { name: 'Solve in background' }).click();
  await page.locator('#background-submit').getByLabel('Saved job').selectOption({ label: job + ' · rev ' + revision });
  await page.getByLabel('Strategy').selectOption('comparison');
  const accepted = page.waitForResponse((response) => response.request().method() === 'POST' &&
    response.url().endsWith('/solve-operations') && response.status() === 202);
  await page.getByRole('button', { name: 'Submit background solve' }).click();
  const { id } = await (await accepted).json();
  const card = page.locator('#background-list article[data-operation="' + id + '"]');
  await card.getByRole('link', { name: 'View result' }).waitFor({ timeout: 30000 });
  await page.getByRole('link', { name: 'View solve operations' }).click();
  await page.reload();
  await card.getByRole('link', { name: 'View result' }).click();
  await page.locator('#nesting-heading').getByText(/Validated · Saved run/).waitFor();
}

async function registerSheet(page, code, grade, thickness, location, height) {
  const sheet = page.locator('#sheet-form');
  for (const [label, value] of [
    ['Stock code', code], ['Material grade', grade], ['Thickness (mm)', thickness],
    ['Width (mm)', '100'], ['Height (mm)', height], ['Location', location],
  ]) await sheet.getByLabel(label, { exact: true }).fill(value);
  await sheet.getByRole('button', { name: 'Save sheet' }).click();
  await page.getByText('Saved ' + code + '.', { exact: true }).waitFor();
}

async function downloadLayout(page, format) {
  await page.getByLabel('Format', { exact: true }).selectOption(format);
  const pending = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Download', exact: true }).click();
  const download = await pending;
  assert.ok(download.suggestedFilename().endsWith('.' + format));
  return download.path();
}

async function compareAndChoose(page, stockCode, alternative, expectedPlaced, expectedUtilization, alternativeUtilization) {
  const open = page.getByRole('button', { name: 'Compare stock', exact: true });
  await open.click();
  for (const code of [stockCode, alternative]) await page.getByRole('checkbox', { name: new RegExp(code) }).check();
  await page.getByRole('button', { name: 'Evaluate selected stock' }).click();
  await page.getByText('Comparison submitted.').waitFor();
  await page.reload();
  await open.click();
  const results = page.locator('#stock-comparison-results article');
  const winner = results.first();
  await winner.getByRole('heading', { name: stockCode, exact: true }).waitFor();
  await winner.getByText('Recommended among evaluated stock').waitFor({ timeout: 30000 });
  await winner.getByText(expectedPlaced + ' placed · ' + expectedUtilization + '% utilization').waitFor();
  const runnerUp = results.nth(1);
  await runnerUp.getByRole('heading', { name: alternative, exact: true }).waitFor();
  await runnerUp.getByText(expectedPlaced + ' placed · ' + alternativeUtilization + '% utilization').waitFor();
  assert.equal(await results.count(), 2);
  await winner.getByRole('link', { name: 'Open layout' }).click();
  await page.locator('#nesting-summary').getByText(new RegExp(expectedPlaced + ' placed')).waitFor();
  const link = page.url();
  const before = JSON.parse(await readFile(await downloadLayout(page, 'json'), 'utf8'));
  await page.goBack();
  await open.click();
  await winner.getByRole('button', { name: 'Use ' + stockCode + ' in draft' }).click();
  await page.getByText('Stock selected in the draft. Choose Save job to keep the change.').waitFor();
  await page.getByRole('button', { name: 'Save job', exact: true }).click();
  await page.getByText('Saved draft · revision 2', { exact: true }).waitFor();
  return { link, before };
}

async function verifyDownloadedGeometry(files) {
  const python = process.env.OFFCUT_TEST_PYTHON || path.join(__dirname, '../../apps/api/.venv/bin/python');
  const script = `
import csv, json, sys
from xml.etree import ElementTree as ET
import ezdxf

dxf, svg, audit, csv_path = sys.argv[1:]
with open(audit) as stream:
    data = json.load(stream)
sheet = data["stock"]["outline_mm"]
placements = data["placements"]
expected = [sheet, *(item["outline_mm"] for item in placements)]
document = ezdxf.readfile(dxf)
assert document.units == ezdxf.units.MM
paths = document.modelspace().query("LWPOLYLINE")
assert all(item.closed for item in paths)
assert [item.dxf.layer for item in paths] == ["OFFCUT_STOCK", "OFFCUT_PARTS"]
assert [[list(point) for point in item.get_points("xy")] for item in paths] == expected
root = ET.parse(svg)
polygons = root.findall(".//{http://www.w3.org/2000/svg}polygon")
assert [[[float(coord) for coord in pair.split(",")] for pair in item.attrib["points"].split()]
        for item in polygons] == expected
with open(csv_path, newline="") as stream:
    rows = list(csv.DictReader(stream))
assert len(rows) == len(placements)
for row, placement in zip(rows, placements):
    assert row["run_id"] == data["run_id"] and row["stock_id"] == data["stock"]["id"]
    assert row["instance_id"] == placement["instance_id"]
    assert float(row["area_mm2"]) == placement["area_mm2"]
`;
  await promisify(execFile)(python, ['-c', script, ...files], { timeout: 10000 });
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
    const alternative = tag + '-LARGER';
    const grade = acceptance ? tag : 'S235';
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
    await registerSheet(page, parent, grade, thickness, tag, '140');
    if (acceptance) {
      await page.goto(origin + '/stock-register.html');
      await registerSheet(page, alternative, grade, thickness, tag, '150');
    }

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
    const quantity = page.getByLabel('Quantity for interlocking_a.dxf');
    const rotation = page.getByLabel('Allow 90° for interlocking_a.dxf');
    await quantity.fill('2');
    await rotation.check();
    assert.equal(await quantity.inputValue(), '2');
    assert.equal(await rotation.isChecked(), true);
    await quantity.fill('1');
    await rotation.uncheck();
    await checkInputs(page, ['interlocking_a', 'interlocking_b']);
    await page.getByLabel('Job name').fill(first);
    await page.getByLabel('Job material grade').fill(grade);
    await page.getByLabel('Job thickness (mm)').fill(thickness);
    if (!acceptance) {
      await page.getByRole('button', { name: 'Find compatible sheets' }).click();
      await page.getByLabel('Compatible sheet').selectOption({ label: parent + ' · 100 × 140 mm' });
    }
    await page.getByRole('button', { name: 'Save job', exact: true }).click();
    await page.getByText('Saved ' + first + '.', { exact: true }).waitFor();
    const comparison = acceptance ? await compareAndChoose(page, parent, alternative, '2/2', '71.43', '66.67') : null;
    await solve(page, first, acceptance ? 2 : 1);
    await page.locator('#nesting-heading').getByText(/Contour/).waitFor();
    await page.locator('#nesting-summary').getByText(/71\.428/).waitFor();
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
    await page.getByText('Simulated physical confirmation', { exact: true }).waitFor();
    await page.getByRole('link', { name: 'View generation history for ' + child }).click();
    const lineage = page.locator('#lineage-stocks');
    await lineage.getByText(parent + ' · consumed').waitFor();
    await lineage.getByText(child + ' · available').waitFor();
    await shot(page.locator('#stock-lineage-panel'), 'stock-lineage');
    if (comparison) {
      await page.goto(comparison.link);
      await page.locator('#layout-export-run').getByText(/Historical/).waitFor();
      const historical = JSON.parse(await readFile(await downloadLayout(page, 'json'), 'utf8'));
      assert.equal(historical.context.current_stock.status, 'consumed');
      for (const key of ['stock', 'placements', 'job_name', 'job_revision', 'input_fingerprint'])
        assert.deepEqual(historical[key], comparison.before[key]);
    }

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
    if (acceptance) await compareAndChoose(reuse, child, alternative, '1/1', '100', '26.67');
    await solve(reuse, second, acceptance ? 2 : 1);
    await reuse.locator('#nesting-heading').getByText(/Contour on remnant/).waitFor();
    await reuse.locator('#nesting-summary').getByText(/100%/).waitFor();
    await reuse.reload();
    await reuse.locator('#nesting-heading').getByText(/Contour on remnant/).waitFor();
    await reuse.locator('#nesting-summary').getByText(/100%/).waitFor();

    const files = [];
    for (const format of ['dxf', 'svg', 'json', 'csv']) {
      const file = await downloadLayout(reuse, format);
      files.push(file);
      const bytes = await readFile(file, 'utf8');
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
    if (acceptance) await verifyDownloadedGeometry(files);
    assert.deepEqual(errors, []);
    console.log('PASS browser-only synthetic walkthrough, real background jobs, remnant reuse, reload, and four downloads');
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
