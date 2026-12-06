import { test, expect } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import { light, login, headersFor } from './helpers';

test('离线禁用、失败不变确认值、慢响应timeout后迟到确认', async ({page}) => {
  await login(page);
  await page.getByRole('button', {name: '模拟离线', exact: true}).click();
  await expect(page.getByRole('button', {name: /^开关：/})).toBeDisabled();
  await page.getByRole('button', {name: '清除模拟故障', exact: true}).click();
  await expect(page.getByRole('button', {name: /^开关：/})).toBeEnabled();
  const before = await page.getByTestId('panel-power').textContent(), target = before === '开启' ? '关闭' : '开启';
  await page.getByRole('button', {name: '模拟失败', exact: true}).click();
  await page.getByRole('button', {name: `开关：${target}`, exact: true}).click();
  await expect(page.getByTestId('command-feedback').first()).toContainText('设备执行失败');
  for (const id of ['floor-power', 'list-power', 'panel-power']) await expect(page.getByTestId(id)).toHaveText(before);
  await page.getByRole('button', {name: '模拟慢响应', exact: true}).click();
  await page.getByRole('button', {name: `开关：${target}`, exact: true}).click();
  await expect(page.getByTestId('command-feedback').first()).toContainText('等待确认超时');
  await expect(page.getByTestId('pending-power')).toHaveCount(0);
  for (const id of ['floor-power', 'list-power', 'panel-power']) await expect(page.getByTestId(id)).toHaveText(target);
  await expect(page.getByTestId('command-feedback').first()).toContainText('等待确认超时');
  await page.getByRole('button', {name: '清除模拟故障', exact: true}).click();
});

test('真实WS重复乱序事件与旧快照不回退设备或命令', async ({page}) => {
  let route, initial, oldPending, latestDevice, latestCommand;
  await page.routeWebSocket('**/ws/state', socket => {
    route = socket;
    const server = socket.connectToServer();
    server.onMessage(message => {
      const event = JSON.parse(message);
      if (event.type === 'state.snapshot' && !initial) initial = event;
      if (event.type === 'command.updated' && event.data.status === 'pending') oldPending = event;
      if (event.type === 'command.updated' && event.data.status === 'success') latestCommand = event;
      if (event.type === 'device.updated') latestDevice = event;
      socket.send(message);
    });
  });
  await login(page);
  const target = (await page.getByTestId('panel-power').textContent()) === '开启' ? '关闭' : '开启';
  await page.getByRole('button', {name: `开关：${target}`, exact: true}).click();
  await expect(page.getByTestId('command-feedback').first()).toContainText('执行成功');
  await expect.poll(() => !!(initial && oldPending && latestCommand && latestDevice)).toBe(true);
  route.send(JSON.stringify(latestDevice));
  route.send(JSON.stringify({ ...initial, type: 'device.updated', data: initial.data.devices[0] }));
  route.send(JSON.stringify(oldPending));
  route.send(JSON.stringify(initial));
  route.send(JSON.stringify(latestCommand));
  await expect(page.getByTestId('panel-power')).toHaveText(target);
  await expect(page.getByTestId('command-feedback').first()).toContainText('执行成功');
  await expect(page.getByTestId('pending-power')).toHaveCount(0);
});

test('两次断WS后真实轮询并在恢复后快照对齐', async ({page}) => {
  await page.addInitScript(() => {
    const NativeSocket = window.WebSocket;
    window.WebSocket = class extends NativeSocket {
      constructor(...args) {
        if (window.__denySocketConstruction) throw new DOMException('Injected connection denial', 'SecurityError');
        super(...args);
      }
    };
  });
  let block = false, current;
  await page.routeWebSocket('**/ws/state', socket => {
    if (block) { socket.close({code: 1013}); return; }
    current = socket;
    socket.connectToServer();
  });
  await login(page);
  block = true;
  await page.evaluate(() => { window.__denySocketConstruction = true; });
  await current.close({code: 1013});
  await expect(page.getByTestId('connection')).toContainText('轮询模式', {timeout: 8000});
  const headers = await headersFor(page), requestId = randomUUID();
  const before = (await (await page.request.get(`/api/devices/${light}`)).json()).state.power;
  expect((await page.request.post(`/api/devices/${light}/commands`, {headers, data: {requestId, capability: 'power', value: !before}})).status()).toBe(202);
  await expect(page.getByTestId('panel-power')).toHaveText(before ? '关闭' : '开启', {timeout: 5000});
  await page.route('**/api/state', route => route.abort());
  await expect(page.getByRole('button', {name: /^开关：/})).toBeDisabled({timeout: 5000});
  await page.unroute('**/api/state');
  await expect(page.getByRole('button', {name: /^开关：/})).toBeEnabled({timeout: 5000});
  block = false;
  await page.evaluate(() => { window.__denySocketConstruction = false; });
  await expect(page.getByTestId('connection')).toHaveText('实时连接', {timeout: 10000});
  const confirmed = await (await page.request.get(`/api/devices/${light}`)).json();
  for (const id of ['floor-power', 'list-power', 'panel-power']) await expect(page.getByTestId(id)).toHaveText(confirmed.state.power ? '开启' : '关闭');
});

test('命令详情不可达不无限spinner，也不把物理目标当作命令成功', async ({page}) => {
  let suppress = false;
  await page.routeWebSocket('**/ws/state', socket => {
    const server = socket.connectToServer();
    server.onMessage(message => {
      const event = JSON.parse(message);
      if (!suppress || event.type !== 'command.updated') socket.send(message);
    });
  });
  await login(page);
  suppress = true;
  await page.route('**/api/commands/*', route => route.abort());
  const target = (await page.getByTestId('panel-power').textContent()) === '开启' ? '关闭' : '开启';
  await page.getByRole('button', {name: `开关：${target}`, exact: true}).click();
  await expect(page.getByTestId('panel-power')).toHaveText(target);
  await expect(page.getByTestId('pending-power')).toContainText('尚无执行终态', {timeout: 11000});
  await expect(page.getByTestId('command-feedback').first()).not.toContainText('执行成功');
  await page.unroute('**/api/commands/*');
  await page.getByRole('button', {name: '查询未完成命令', exact: true}).click();
  await expect(page.getByTestId('pending-power')).toHaveCount(0);
  await expect(page.getByTestId('command-feedback').first()).toContainText('执行成功');
});

test('成员没有故障入口，401后停止重连并回登录', async ({page}) => {
  await login(page, true);
  await expect(page.getByRole('button', {name: '模拟离线', exact: true})).toHaveCount(0);
  const headers = await headersFor(page);
  expect((await page.request.post('/api/auth/logout', {headers})).status()).toBe(204);
  await expect(page.getByRole('heading', {name: '登录家居控制台'})).toBeVisible({timeout: 5000});
  await expect(page.getByTestId('connection')).toHaveCount(0);
});

test('刷新恢复自己的未完成requestId，不重新下发', async ({page}) => {
  await login(page);
  await page.getByRole('button', {name: '模拟慢响应', exact: true}).click();
  const accepted = page.waitForResponse(response => response.request().method() === 'POST' && response.url().endsWith(`/api/devices/${light}/commands`));
  const target = (await page.getByTestId('panel-power').textContent()) === '开启' ? '关闭' : '开启';
  await page.getByRole('button', {name: `开关：${target}`, exact: true}).click();
  const command = await (await accepted).json();
  let posts = 0;
  page.on('request', request => { if (request.method() === 'POST' && request.url().endsWith('/commands')) posts += 1; });
  await page.reload();
  await expect(page.getByTestId('connection')).toHaveText('实时连接');
  await expect(page.getByTestId('command-feedback').first()).toContainText(command.requestId);
  await expect(page.getByTestId('command-feedback').first()).toContainText('等待确认超时');
  expect(posts).toBe(0);
  await page.getByRole('button', {name: '清除模拟故障', exact: true}).click();
});
