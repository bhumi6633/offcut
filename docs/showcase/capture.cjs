const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const { mkdir, writeFile } = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require('../../tests/web/node_modules/playwright');

const origin = process.env.OFFCUT_URL;
const out = process.env.OFFCUT_SHOWCASE_OUTPUT;
assert.ok(origin && out, 'Set OFFCUT_URL and OFFCUT_SHOWCASE_OUTPUT for an isolated synthetic instance.');
const fixture = name => path.join(__dirname, '../../fixtures/dxf', name + '.dxf');

(async () => {
  await mkdir(out, { recursive: true });
  const browser = await chromium.launch({ channel: 'chrome' });
  const context = await browser.newContext({
    viewport: { width: 1440, height: 1000 },
    deviceScaleFactor: 1,
    recordVideo: { dir: out, size: { width: 1440, height: 1000 } },
  });
  const page = await context.newPage();
  const recording = page.video();
  const start = performance.now();
  const marks = {};
  const mark = name => { marks[name] = (performance.now() - start) / 1000; };
  try {
    page.setDefaultTimeout(14000);
    await page.goto(origin + '/workspace.html');
    for (const [name, count] of [['rectangle', 3], ['interlocking_a', 2], ['concave', 4]]) {
      const picker = page.waitForEvent('filechooser');
      await page.getByRole('button', { name: /Import Profile/ }).click();
      await (await picker).setFiles(fixture(name));
      await page.getByText('Imported ' + name + '.dxf.', { exact: true }).waitFor();
      await page.getByLabel('Quantity for ' + name + '.dxf').fill(String(count));
      await page.getByLabel('Allow 90° for ' + name + '.dxf').check();
    }
    const note = page.locator('#dxf-preview');
    await note.locator('h2').evaluate(el => el.scrollIntoView({block:'center'}));
    await note.screenshot({path:path.join(out,'imported-profile.png')});
    const name = 'Synthetic mixed parts ' + randomUUID().slice(0,4).toUpperCase();
    await page.getByLabel('Sheet width (mm)').fill('300');
    await page.getByLabel('Sheet height (mm)').fill('170');
    await page.getByLabel('Edge margin (mm)').fill('3');
    await page.getByLabel('Part spacing (mm)').fill('3');
    await page.getByLabel('Job name').fill(name);
    await page.getByLabel('Job material grade').fill('S235');
    await page.getByLabel('Job thickness (mm)').fill('2');
    await page.getByRole('button', {name:'Save job',exact:true}).click();
    await page.getByText('Saved ' + name + '.', {exact:true}).waitFor();
    await page.getByRole('link', {name:'Solve in background'}).click();
    await page.locator('#background-job option:checked').filter({hasText:name}).waitFor({state:'attached'});
    const accepted = page.waitForResponse(r => r.request().method()==='POST' && r.url().endsWith('/solve-operations') && r.status()===202);
    const [response] = await Promise.all([accepted,page.getByRole('button',{name:'Submit background solve'}).click()]);
    const op = (await response.json()).id;
    const card=page.locator('article[data-operation="'+op+'"]');
    await card.getByRole('link',{name:'View result'}).click({timeout:30000});
    await page.locator('#nesting-heading').getByText(/Validated · Saved run/).waitFor();
    const canvas=page.locator('#nesting-preview');
    const polygons=canvas.locator('[data-instance]');
    assert.ok(await polygons.count() >= 5);
    const params = new URL(page.url()).searchParams;
    const fetched = await page.request.get(origin+'/api/jobs/'+params.get('job')+'/runs/'+params.get('run'));
    assert.ok(fetched.ok());
    const run = await fetched.json();
    const result = [run.result,run.result.shelf,run.result.contour].find(r => r?.algorithm === (params.get('algorithm') || run.result.recommended_algorithm));
    assert.equal(result.validation_status,'validated');
    assert.equal(result.metrics.placed_count,await polygons.count());
    await page.getByLabel('Placed instance').selectOption(await polygons.last().getAttribute('data-instance'));
    await page.evaluate(()=>scrollTo(0,0));
    mark('hero');
    await canvas.screenshot({path:path.join(out,'mixed-layout.png')});
    await page.waitForTimeout(3800);
    mark('angled');
    await canvas.getByRole('button',{name:'3D Isometric',exact:true}).click();
    await page.waitForTimeout(3100);
    mark('fit');
    await canvas.getByRole('button',{name:'Fit Bed',exact:true}).click();
    await page.waitForTimeout(3300);
    mark('end');
    await writeFile(path.join(out,'mixed-run.json'),JSON.stringify({op,run:run.id,algorithm:result.algorithm,metrics:result.metrics,marks},null,2)+'\n');
  } finally {
    await context.close();
    await recording.saveAs(path.join(out,'mixed-layout.webm'));
    await recording.delete();
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
