import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { performance } from 'node:perf_hooks';
import { setTimeout as delay } from 'node:timers/promises';
import { chromium } from '@playwright/test';
import { createServer } from 'vite';

const evidenceDir = fileURLToPath(new URL('../../docs/test-reports/evidence/', import.meta.url));
await mkdir(evidenceDir, { recursive: true });
const server = await createServer({ server: { host: '127.0.0.1', port: 5179, strictPort: true } });
await server.listen();
const results = [];
try {
  for (const channel of ['chrome', 'msedge']) {
    const browser = await chromium.launch({ channel, headless: true });
    try {
      const page = await browser.newPage({ viewport: { width: 1366, height: 768 } });
      const errors = [];
      page.on('pageerror', (error) => errors.push(error.message));
      await page.goto('http://127.0.0.1:5179', { waitUntil: 'networkidle' });
      await page.waitForFunction(() => !!window.t00Probe);
      assert.equal(await page.locator('[data-object-id]').count(), 50);
      // Add a type as data; no renderer changes or type-name branches.
      await page.evaluate(() => {
        const p = window.t00Probe;
        p.setTypes({ generic: { name: '家具' }, humidifier: { name: '加湿器' } });
        const doc = p.getDocument();
        doc.objects[0].typeId = 'humidifier';
        doc.objects[0].rotationDeg = 90;
        p.setDocument(doc);
      });
      await page.locator('[data-type-id="humidifier"]').waitFor();
      assert.equal(await page.locator('[data-type-id="humidifier"] text').textContent(), '加湿器');
      const before = await page.evaluate(() => JSON.stringify(window.t00Probe.getDocument()));
      await page.evaluate(() => window.t00Probe.setDeviceOverlay({ 'probe-0': { power: true } }));
      await page.locator('[data-overlay]').waitFor();
      assert.equal(await page.evaluate(() => JSON.stringify(window.t00Probe.getDocument())), before);
      const origin = await page.locator('[data-object-id="probe-0"]').evaluate((element) => {
        const point = new DOMPoint(0, 0).matrixTransform(element.getScreenCTM());
        const svg = element.ownerSVGElement.getScreenCTM();
        return { x: point.x, y: point.y, scale: svg.a };
      });
      await page.mouse.move(origin.x, origin.y);
      await page.mouse.down();
      await page.mouse.move(origin.x + 20 * origin.scale, origin.y + 30 * origin.scale, { steps: 5 });
      await page.mouse.up();
      const moved = await page.evaluate(() => window.t00Probe.getDocument().objects[0]);
      assert(Math.abs(moved.xCm - 110) < 0.1 && Math.abs(moved.yCm - 130) < 0.1);
      assert.equal(await page.locator('#selection').textContent(), 'probe-0');
      // A 10-second real pointer drag on the generic fallback, measured per second.
      await page.evaluate(() => {
        window.fpsSamples = [];
        let last = performance.now(), frames = 0;
        const sample = (now) => {
          frames++;
          if (now - last >= 1000) {
            window.fpsSamples.push(Number((frames * 1000 / (now - last)).toFixed(2)));
            last = now; frames = 0;
          }
          if (window.fpsSamples.length < 10) requestAnimationFrame(sample);
        };
        requestAnimationFrame(sample);
      });
      const start = { x: origin.x + 20 * origin.scale, y: origin.y + 30 * origin.scale };
      await page.mouse.move(start.x, start.y);
      await page.mouse.down();
      const time = performance.now();
      while (performance.now() - time < 10400) {
        const t = (performance.now() - time) / 1000;
        await page.mouse.move(start.x + 35 * Math.sin(t * 3), start.y + 20 * Math.sin(t * 2));
        await delay(12);
      }
      await page.mouse.up();
      const fps = await page.evaluate(() => window.fpsSamples);
      assert.equal(fps.length, 10);
      assert(Math.min(...fps) >= 30, `minimum prototype FPS ${Math.min(...fps)}`);
      assert.deepEqual(errors, []);
      if (channel === 'chrome') await page.screenshot({ path: `${evidenceDir}/t00-svg.png` });
      results.push({ channel, browserVersion: browser.version(), viewport: { width: 1366, height: 768 },
        headless: true, objectCount: 50, genericNewTypeRendered: true, selectionAndCmDragPassed: true,
        rotationDeg: moved.rotationDeg, overlayLeavesDocumentUnchanged: true,
        dragDurationSeconds: 10.4, fpsPerSecond: fps, minimumFps: Math.min(...fps), pageErrors: errors,
        scope: 'isolated SVG feasibility probe; not N01/T16 product acceptance' });
    } finally { await browser.close(); }
  }
} finally { await server.close(); }
const evidence = { checkedAt: new Date().toISOString(), results };
await writeFile(`${evidenceDir}/t00-browser.json`, `${JSON.stringify(evidence, null, 2)}\n`);
console.log(JSON.stringify(evidence, null, 2));
