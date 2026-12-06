import { test, expect } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import { light, login } from './helpers';

test('真实页面单灯闭环：pending、ACK三处更新、刷新保留', async ({page, browser}, info) => {
  await login(page);
  const before = await page.getByTestId('panel-power').textContent();
  const target = before === '开启' ? '关闭' : '开启';
  const accepted = page.waitForResponse(response => response.url().endsWith(`/api/devices/${light}/commands`) && response.request().method() === 'POST');
  await page.getByRole('button', {name: `开关：${target}`, exact: true}).click();
  expect((await accepted).status()).toBe(202);
  // Observe all three projections together, immediately after real HTTP acceptance.
  const atAcceptance = await page.evaluate(() => ({values: ['floor-power', 'list-power', 'panel-power'].map(id => document.querySelector(`[data-testid="${id}"]`).textContent), pending: !!document.querySelector('[data-testid="pending-power"]')}));
  expect(atAcceptance.values).toEqual([before, before, before]);
  expect(atAcceptance.pending).toBe(true);
  for (const id of ['floor-power', 'list-power', 'panel-power']) await expect(page.getByTestId(id)).toHaveText(target);
  await expect(page.getByTestId('pending-power')).toHaveCount(0);
  await expect(page.getByTestId('command-feedback').first()).toContainText('执行成功');
  await page.reload();
  await expect(page.getByTestId('connection')).toHaveText('实时连接');
  for (const id of ['floor-power', 'list-power', 'panel-power']) await expect(page.getByTestId(id)).toHaveText(target);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({path: `../docs/test-reports/evidence/${process.env.E2E_EVIDENCE_PREFIX || 'stage3'}-${info.project.name}.png`, fullPage: true});
  test.info().annotations.push({type: 'browserVersion', description: browser.version()});
});

test('真实HTTP：同号重放、不同值冲突、成员可控制且不能管理', async ({page}) => {
  await login(page, true);
  const session = await (await page.request.get('/api/auth/me')).json();
  const headers = {'Origin': new URL(page.url()).origin, 'X-CSRF-Token': session.csrfToken};
  const requestId = randomUUID(), body = {requestId, capability: 'brightness', value: 43};
  const send = data => page.request.post(`/api/devices/${light}/commands`, {headers, data});
  expect((await send(body)).status()).toBe(202);
  await expect.poll(async () => (await (await page.request.get(`/api/commands/${requestId}`)).json()).status).toBe('success');
  const before = await (await page.request.get(`/api/devices/${light}`)).json();
  const replay = await send(body);
  expect(replay.status()).toBe(202); expect((await replay.json()).status).toBe('success');
  const after = await (await page.request.get(`/api/devices/${light}`)).json();
  expect(after.state).toEqual(before.state); expect(after.stateVersion).toBe(before.stateVersion); expect(after.lease).toEqual(before.lease);
  expect((await send({...body, value: 44})).status()).toBe(409);
  expect((await page.request.post('/api/categories', {headers, data: {code: 'forbidden'}})).status()).toBe(403);
});
