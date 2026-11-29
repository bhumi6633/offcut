const assert = require('node:assert/strict');
const { access, mkdir, readFile, writeFile } = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require('../../tests/web/node_modules/playwright');

const [origin, output] = process.argv.slice(2);
assert.ok(origin && output, 'Pass the isolated API origin and capture directory.');
assert.equal(new URL(origin).hostname, '127.0.0.1');

async function capture(browser, manifest) {
  const viewport = { width: 1600, height: 1000 };
  const timeline = [];
  const progress = path.join(output, "timeline.json");
  const resume = process.env.OFFCUT_RESUME === '1'
    ? JSON.parse(await readFile(progress, 'utf8').catch(error => {
      if (error.code !== 'ENOENT') throw error;
      return '[]';
    })) : [];
  const frame = manifest.jobs[0];
  const result = run => '/part-details.html?' + new URLSearchParams({
    job: run.job, run: run.run, algorithm: run.algorithm ?? '',
  });

  const audit = await browser.newContext({ viewport });
  const probe = await audit.newPage();
  const pages = [];
  for (const route of ['/', '/workspace.html', '/part-details.html', '/solver.html',
    '/solver-diagnostics.html', '/solver-settings.html', '/stock.html', '/stock-register.html',
    '/stock-reports.html', '/toolpath.html', '/gcode.html']) {
    const response = await probe.goto(origin + route);
    assert.equal(response.status(), 200, route);
    const main = probe.locator('main').first();
    await main.waitFor();
    pages.push({ route, title: await probe.title(), headings: await main.locator('h1:visible,h2:visible').allTextContents() });
  }
  await writeFile(path.join(output, 'pages.json'), JSON.stringify(pages, null, 2));
  await audit.close();

  async function shot(name, route, label, caption, seconds, setup, action, still) {
    const previous = resume.find(shot => shot.name === name);
    if (previous) {
      await access(path.join(output, name + '.webm'));
      timeline.push(previous);
      return;
    }
    const context = await browser.newContext({ viewport, recordVideo: { dir: output, size: viewport } });
    const page = await context.newPage();
    const video = page.video();
    const opened = performance.now();
    const jump = async locator => {
      await locator.waitFor();
      await locator.evaluate(el => window.scrollBy(0, el.getBoundingClientRect().top - 112));
    };
    try {
      await page.goto(origin + route);
      await page.evaluate(() => document.fonts.ready);
      if (setup) await setup(page, jump);
      const start = (performance.now() - opened) / 1000;
      if (action) {
        await page.waitForTimeout(1150);
        await action(page);
      }
      await page.waitForTimeout(Math.max(500, (start + seconds + 0.5) * 1000 - (performance.now() - opened)));
      if (still) await still(page).screenshot({ path: path.join(output, name + '.png') });
      if (name === '05-stock') {
        await page.screenshot({ path: path.join(output, name + '.png'),
          clip: { x: 48, y: 110, width: 1504, height: 785 } });
      }
      timeline.push({ name, label, caption, start, seconds });
    } finally {
      await context.close();
      await video.saveAs(path.join(output, name + '.webm'));
      await video.delete();
    }
    await writeFile(progress, JSON.stringify(timeline, null, 2));
  }

  await shot('00-home', '/', 'ILLUSTRATIVE PREVIEW  /  OFFCUT',
    'A workspace for sheet-metal layouts and retained stock.', 5);

  await shot('01-exploded', '/', 'ILLUSTRATIVE PREVIEW  /  DESIGN',
    'Explore the illustrated sheet and split it into layers.', 9,
    async (p, jump) => { await jump(p.locator('#cad-view-toolbar')); await p.locator('[data-view-preset="iso"]').click(); },
    async p => {
      const mode = p.locator('[data-view-preset="exploded"]');
      await mode.click();
      assert.equal(await mode.getAttribute('aria-pressed'), 'true');
    }, p => p.locator('#cad-view-toolbar').locator('../../../..'));

  await shot('02-layout', result(manifest.jobs[1]), 'CALCULATED  /  EXPLORE LAYOUTS',
    'Inspect a validated layout built from three imported DXF profiles.', 8,
    async (p, jump) => { await jump(p.locator('#nesting-preview')); },
    async p => {
      const parts = p.locator('#nesting-outline [data-instance]');
      await parts.last().waitFor();
      await p.getByLabel('Placed instance').selectOption(await parts.last().getAttribute('data-instance'));
    },
    p => p.locator('#nesting-preview'));

  await shot('03-angled', result(frame), 'CALCULATED GEOMETRY  /  DISPLAY ONLY',
    'Tilt the layout to inspect the placement. The coordinates stay fixed.', 8,
    async (p, jump) => { await jump(p.locator('#nesting-preview')); },
    async p => p.getByRole('button', { name: '3D Isometric', exact: true }).click());

  await shot('04-comparison', '/workspace.html?job=' + frame.job, 'CALCULATED  /  COMPARE',
    'Rank compatible sheets by the layouts they can support.', 9,
    async (p, jump) => {
      await p.getByLabel('Saved job', { exact: true }).selectOption(frame.job);
      await p.getByRole('button', { name: 'Open job', exact: true }).click();
      await p.locator('#stock-comparison-open').click();
      const choices = p.locator('#stock-comparison-choices input[type=checkbox]');
      await choices.first().waitFor();
      assert.equal(await choices.count(), 3);
      for (const choice of await choices.all()) await choice.check();
      await p.locator('#stock-comparison-submit').click();
      await p.locator('#stock-comparison-results').getByText('Recommended among evaluated stock').waitFor({timeout: 30000});
      await jump(p.locator('#stock-comparison-panel'));
    }, null, p => p.locator('#stock-comparison-results'));

  await shot('05-stock', '/stock.html', 'SYNTHETIC INVENTORY  /  TRACK MATERIAL',
    'Browse sheets and an irregular remnant across multiple material groups.', 7,
    async (p, jump) => { await p.locator('#stock-list article').nth(4).waitFor(); await jump(p.locator('#stock-list')); },
    null);

  await shot('06-remnant', '/stock-register.html?completion=' + manifest.retained.completion_id,
    'CALCULATED REMAINDER  /  SIMULATED PHYSICAL CONFIRMATION',
    'Review the recorded remainder and retained geometry.', 5,
    async (p, jump) => { await jump(p.locator('#remnant-sheet')); });

  await shot('06-lineage', '/stock-register.html?lineage=' + manifest.retained.id,
    'RECORDED LINEAGE  /  SIMULATED PHYSICAL CONFIRMATION',
    'Follow the retained outline back to its consumed parent sheet.', 7,
    async (p, jump) => { await p.locator('#lineage-stocks li').nth(1).waitFor(); await jump(p.locator('#stock-lineage-panel')); },
    null, p => p.locator('#stock-lineage-panel'));

  await shot('07-reports', '/stock-reports.html', 'ILLUSTRATIVE PREVIEW  /  REPORT DESIGN',
    'Sample reporting chart. The plotted values are illustrative.', 8,
    async (p, jump) => { await jump(p.getByText('Material Reclamation & Scrap Cost Analytics', { exact: true })); },
    null, p => p.getByText('Material Reclamation & Scrap Cost Analytics', { exact: true }).locator('../../../..'));

  await shot('08-toolpath', '/toolpath.html', 'ILLUSTRATIVE PREVIEW  /  TOOLPATH',
    'Toggle the rapid-travel overlay on the sample drawing.', 8,
    async (p, jump) => { await jump(p.locator('#cnc-sim-svg')); },
    async p => {
      await p.locator('#layer-rapids').uncheck();
      await p.locator('#layer-g00-rapids').waitFor({ state: 'hidden' });
    }, p => p.locator('#cnc-sim-svg'));

  await shot('09-export', result(frame), 'CALCULATED  /  EXPORT',
    'Download the saved geometry as SVG, or export DXF, JSON or CSV.', 7,
    async (p, jump) => {
      await jump(p.locator('#layout-export'));
      await p.locator('#layout-export-format').selectOption('svg');
    },
    async p => {
      const [download] = await Promise.all([p.waitForEvent('download'), p.locator('#layout-export-download').click()]);
      await download.saveAs(path.join(output, 'layout.svg'));
      await p.goto('file://' + path.resolve(output, 'layout.svg'));
    });

  await shot('10-remnant-layout', result(manifest.reused), 'CALCULATED  /  REMNANT REUSE',
    'Plan layouts. Compare stock. Track and reuse remnants.', 7,
    async (p, jump) => { await jump(p.locator('#nesting-preview')); },
    null, p => p.locator('#nesting-preview'));
  await writeFile(path.join(output, 'timeline.json'), JSON.stringify(timeline, null, 2));
}

(async () => {
  await mkdir(output, { recursive: true });
  const manifest = JSON.parse(await readFile(path.join(output, 'seed.json'), 'utf8'));
  const browser = await chromium.launch({ channel: 'chrome' });
  try { await capture(browser, manifest); } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
