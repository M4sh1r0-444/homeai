import { readdir, readFile, writeFile, mkdir } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';
import { chromium } from '@playwright/test';

const root = fileURLToPath(new URL('.', import.meta.url));
const diagrams = fileURLToPath(new URL('../../docs/diagrams/', import.meta.url));
const evidence = fileURLToPath(new URL('../../docs/test-reports/evidence/', import.meta.url));
await mkdir(`${diagrams}/rendered`, {recursive: true});
const server = await createServer({root, server: {host: '127.0.0.1', port: 5180, strictPort: true}});
await server.listen();
let browser;
const results = [];
try {
  browser = await chromium.launch({channel: 'chrome', headless: true});
  const page = await browser.newPage({viewport: {width: 1920, height: 1080}});
  await page.goto('http://127.0.0.1:5180');
  await page.waitForFunction(() => !!window.renderDiagram);
  for (const filename of (await readdir(diagrams)).filter(name => /^T02-.*\.mmd$/.test(name))) {
    const source = await readFile(`${diagrams}/${filename}`, 'utf8');
    const svg = await page.evaluate(async ({source, id}) => window.renderDiagram(source, id), {source, id: filename.replace(/\W/g, '_')});
    await writeFile(`${diagrams}/rendered/${filename.replace('.mmd', '.svg')}`, svg);
    const image = `${evidence}/${filename.replace('.mmd', '.png')}`;
    await page.locator('#diagram').screenshot({path: image});
    results.push({file: filename, parsed: true, rendered: true});
  }
  await writeFile(`${evidence}/t02-diagrams.json`, JSON.stringify({checkedAt: new Date().toISOString(), browser: browser.version(), results}, null, 2));
  console.log(`Parsed and rendered ${results.length} diagrams.`);
} finally { await browser?.close(); await server.close(); }
