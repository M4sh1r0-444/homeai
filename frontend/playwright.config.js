import { defineConfig } from '@playwright/test';
import { readFileSync } from 'node:fs';

const env = Object.fromEntries(readFileSync(new URL('../' + (process.env.E2E_ENV_FILE || '.env.test'), import.meta.url), 'utf8').split(/\r?\n/).filter(line => line && !line.startsWith('#')).map(line => { const at = line.indexOf('='); return [line.slice(0, at), line.slice(at + 1)]; }));
if (env.APP_ENV !== 'test' || !env.MYSQL_DATABASE.endsWith('_test') || !env.COMPOSE_PROJECT_NAME.endsWith('-test')) throw new Error('E2E requires an explicit independent test configuration');
for (const key of ['BOOTSTRAP_ADMIN_USERNAME', 'BOOTSTRAP_ADMIN_PASSWORD', 'BOOTSTRAP_MEMBER_USERNAME', 'BOOTSTRAP_MEMBER_PASSWORD']) process.env[key] = env[key];
export default defineConfig({
  testDir: './tests', workers: 1, fullyParallel: false,
  use: {baseURL: env.APP_ORIGIN, trace: 'off', screenshot: 'off'},
  reporter: [['list'], ['json', {outputFile: `../docs/test-reports/evidence/${process.env.E2E_EVIDENCE_PREFIX || 'stage3'}-playwright.json`}]],
  projects: ['chrome', 'msedge'].flatMap(channel => [{width: 1366, height: 768}, {width: 1920, height: 1080}].map(viewport => ({name: `${channel}-${viewport.width}`, use: {channel, viewport,
    launchOptions: channel === 'chrome' && process.env.CHROME_FOR_TESTING ? {executablePath: process.env.CHROME_FOR_TESTING} : {}
  }}))),
});
