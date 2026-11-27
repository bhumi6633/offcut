const assert = require('node:assert/strict');
const { chromium } = require('playwright');

const origin = process.env.OFFCUT_URL || 'http://127.0.0.1:8000';

async function captureFrame(canvas) {
  // Read after Three.js renders and before the browser clears the drawing buffer.
  return canvas.evaluate((element) => new Promise((resolve) => {
    requestAnimationFrame(() => resolve(element.toDataURL()));
  }));
}

async function changedPixels(page, first, second) {
  return page.evaluate(async ([before, after]) => {
    async function pixels(url) {
      const response = await fetch(url);
      const bitmap = await createImageBitmap(await response.blob());
      const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
      const context = canvas.getContext('2d');
      context.drawImage(bitmap, 0, 0);
      bitmap.close();
      return context.getImageData(0, 0, canvas.width, canvas.height).data;
    }
    const [left, right] = await Promise.all([pixels(before), pixels(after)]);
    let changed = 0;
    for (let i = 0; i < left.length; i += 4) {
      if (Math.abs(left[i] - right[i]) + Math.abs(left[i + 1] - right[i + 1]) +
          Math.abs(left[i + 2] - right[i + 2]) + Math.abs(left[i + 3] - right[i + 3]) > 24) {
        changed += 1;
      }
    }
    return changed;
  }, [first, second]);
}

(async () => {
  const browser = await chromium.launch({ channel: 'chrome', args: ['--enable-unsafe-swiftshader'] });
  try {
    for (const width of [1440, 390]) {
      const page = await browser.newPage({ viewport: { width, height: 900 } });
      page.setDefaultTimeout(8000);
      const errors = [];
      page.on('pageerror', (error) => errors.push(error.message));
      page.on('console', (message) => {
        if (message.type() === 'error' && !message.location().url.endsWith('/favicon.ico')) {
          errors.push(message.text());
        }
      });
      page.on('requestfailed', (request) => errors.push(request.url()));
      await page.goto(origin + '/');
      const toolbar = page.getByRole('group', { name: '3D view' });
      const canvas = page.locator('#threejs-container-ANIMATION_38 canvas');
      const status = page.locator('#cad-view-status');
      const frames = {};
      for (const [mode, label] of [
        ['Iso Top', 'Isometric projection'],
        ['Ortho 2D', 'Top-down projection'],
        ['Zero-Kerf Seam', 'Illustrative seam · no cutting or kerf calculation'],
        ['Exploded 3D', 'Illustrative exploded view'],
      ]) {
        const button = toolbar.getByRole('button', { name: '[' + mode + ']', exact: true });
        await button.click();
        assert.equal(await button.getAttribute('aria-pressed'), 'true');
        assert.equal(await toolbar.getByRole('button', { pressed: true }).count(), 1);
        assert.equal(await status.textContent(), label);
        frames[mode] = await captureFrame(canvas);
      }
      assert.ok(await changedPixels(page, frames['Iso Top'], frames['Ortho 2D']) > 1000);
      assert.ok(await changedPixels(page, frames['Ortho 2D'], frames['Zero-Kerf Seam']) > 20);
      assert.ok(await changedPixels(page, frames['Iso Top'], frames['Exploded 3D']) > 1000);

      for (const mode of ['Iso Top', 'Exploded 3D', 'Ortho 2D', 'Zero-Kerf Seam']) {
        await toolbar.getByRole('button', { name: '[' + mode + ']', exact: true }).click();
        assert.equal(await changedPixels(page, frames[mode], await captureFrame(canvas)), 0,
          mode + ' should return to the same view');
      }
      assert.deepEqual(errors, []);
      await page.close();
      console.log('Homepage preset render and repeated switching passed at ' + width + ' px');
    }
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
