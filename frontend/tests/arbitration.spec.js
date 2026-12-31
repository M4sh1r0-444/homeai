import { test, expect } from '@playwright/test';
import { login, headersFor } from './helpers';

test('T13 设置绑定、睡眠保护、手动倒计时、恢复自动与到期', async ({ page, browser }, info) => {
  test.setTimeout(90000);
  info.annotations.push({ type: 'browserVersion', description: browser.version() });
  await login(page);
  const headers = await headersFor(page);
  const read = async (path) => {
    const r = await page.request.get('/api' + path);
    expect(r.ok()).toBeTruthy();
    return r.json();
  };
  const write = async (path, data, method = 'post') => {
    const r = await page.request[method]('/api' + path, { headers, data });
    expect(r.ok(), await r.text()).toBeTruthy();
    return r.json();
  };
  const settings = await read('/settings/strategy'),
    bindings = await read('/automation-bindings'),
    room = bindings.rooms.find((b) => b.hvac && b.lights.length);
  expect(room).toBeTruthy();
  const floor = await read('/floorplans/home'),
    name = floor.rooms.find((r) => r.id === room.roomId).name;
  const light = room.lights[0].deviceId,
    hvac = room.hvac.deviceId;
  const device = await read('/devices/' + hvac);
  const pause = async (paused) => {
    const s = await read('/simulator');
    return write('/simulator', { expectedVersion: s.version, paused, speed: 1, seed: s.seed }, 'put');
  };
  try {
    await pause(true);
    await page.getByRole('link', { name: '策略与绑定', exact: true }).click();
    await expect(page.getByRole('heading', { name: '策略设置与语义绑定' })).toBeVisible();
    await page.getByRole('tab', { name: '接管与光照优先级', exact: true }).click();
    await page.getByLabel('手动接管 真实秒', { exact: true }).fill('10');
    await page.getByRole('tab', { name: '温控系数与滞回', exact: true }).click();
    await page.getByLabel('最短启停 仿真秒', { exact: true }).fill('0');
    await page.getByRole('button', { name: '保存策略设置', exact: true }).click();
    await expect(page.getByRole('status')).toContainText('策略设置已保存');
    await page.getByRole('tab', { name: '房间绑定', exact: true }).click();
    await page.getByLabel(name + '湿度传感器', { exact: true }).selectOption('');
    await page.getByRole('button', { name: '保存语义绑定', exact: true }).click();
    await expect(page.getByRole('status')).toContainText('语义绑定已保存');
    expect(
      (await read('/automation-bindings')).rooms.find((b) => b.roomId === room.roomId).sensors.humidity,
    ).toBeNull();
    const sensor = room.sensors.humidity;
    await page
      .getByLabel(name + '湿度传感器', { exact: true })
      .selectOption(sensor.deviceId + '/' + sensor.capability);
    await page.getByRole('button', { name: '保存语义绑定', exact: true }).click();
    await expect(page.getByRole('status')).toContainText('语义绑定已保存');
    await expect(page.locator('.binding-light').filter({ hasText: device.name })).toHaveCount(0);
    await expect(page.locator('.binding-light input:checked').first()).toBeVisible();
    expect(
      (await read('/automation-bindings')).rooms.find((b) => b.roomId === room.roomId).sensors.humidity,
    ).toEqual(sensor);
    await page.screenshot({
      path: `../docs/test-reports/evidence/${process.env.E2E_EVIDENCE_PREFIX||''}t13-settings-${info.project.name}.png`,
      fullPage: true,
    });
    const s = await read('/simulator');
    await write('/simulator/profile', {
      expectedVersion: s.version,
      profile: 'sleep_conflict',
      seed: 42,
      simulationTime: '2026-07-01T15:30:00Z',
    });
    for (const [metric, value] of [
      ['temperature', 32],
      ['humidity', 80],
      ['outdoorTemperature', 30],
      ['illuminance', 0],
      ['presence', true],
    ])
      await write('/simulator/rooms/' + room.roomId + '/reading', {
        metric,
        value,
        valid: true,
        durationSeconds: 120,
      });
    for (const id of [light, hvac])
      await write('/devices/' + id + '/resume-auto', { requestId: crypto.randomUUID() });
    await pause(false);
    await page.getByRole('link', { name: '场景与执行', exact: true }).click();
    await page.getByRole('button', { name: '执行睡眠', exact: true }).click();
    await expect(page.getByTestId('execution-status')).toHaveText('成功', { timeout: 12000 });
    await page.waitForTimeout(1400);
    expect((await read('/devices/' + light)).state[room.lights[0].powerKey]).toBe(false);
    await page.getByRole('link', { name: '环境与温控', exact: true }).click();
    await page.getByLabel('筛选设备').selectOption(light);
    await expect(page.getByTestId('decision-explanation').first()).toContainText('低光照自动照明', {
      timeout: 12000,
    });
    await expect(
      page.getByTestId('decision-explanation').filter({ hasText: '场景接管，外来环境动作让位' }).first(),
    ).toBeVisible({ timeout: 10000 });
    await expect(page.getByTestId('decision-explanation').first()).toContainText(
      '场景接管，外来环境动作让位',
    );
    await page.screenshot({
      path: `../docs/test-reports/evidence/${process.env.E2E_EVIDENCE_PREFIX||''}t13-explanation-${info.project.name}.png`,
      fullPage: true,
    });
    await expect
      .poll(async () => (await read('/devices/' + hvac)).state[room.hvac.powerKey], { timeout: 12000 })
      .toBe(true);
    await page.goto('/home?device=' + hvac);
    await expect(page.locator('#panel')).toContainText(device.name);
    await page.getByRole('button', { name: '开关：关闭', exact: true }).click();
    await expect(page.getByTestId('panel-confirmed')).toContainText('开关：关闭');
    await expect(page.getByTestId('lease-countdown')).toContainText('手动接管');
    await write('/simulator/rooms/' + room.roomId + '/reading', {
      metric: 'temperature',
      value: 26,
      valid: true,
      durationSeconds: 120,
    });
    const start = await page.getByTestId('lease-countdown').textContent();
    await page.waitForTimeout(1400);
    expect(await page.getByTestId('lease-countdown').textContent()).not.toBe(start);
    expect((await read('/devices/' + hvac)).state[room.hvac.powerKey]).toBe(false);
    await page.screenshot({
      path: `../docs/test-reports/evidence/${process.env.E2E_EVIDENCE_PREFIX||''}t13-countdown-${info.project.name}.png`,
      fullPage: true,
    });
    await page.getByRole('button', { name: '恢复自动', exact: true }).click();
    await expect
      .poll(
        async () => {
          const d = await read('/devices/' + hvac);
          return [d.state[room.hvac.powerKey], d.state[room.hvac.modeKey]];
        },
        { timeout: 12000 },
      )
      .toEqual([true, room.hvac.dryValue]);
    await page.getByRole('button', { name: '开关：关闭', exact: true }).click();
    await expect(page.getByTestId('lease-countdown')).toContainText('手动接管');
    await expect
      .poll(
        async () => {
          const d = await read('/devices/' + hvac);
          return [d.lease, d.state[room.hvac.powerKey]];
        },
        { timeout: 16000 },
      )
      .toEqual([null, true]);
    await page.reload();
    await expect(page.locator('#panel')).toContainText(device.name);
    await expect(page.getByTestId('panel-confirmed')).toContainText('开关：开启');
  } finally {
    await pause(true);
    const b = await read('/automation-bindings');
    await write('/automation-bindings', { expectedVersion: b.version, rooms: bindings.rooms }, 'put');
    const s = await read('/settings/strategy');
    await write('/settings/strategy', { expectedVersion: s.version, values: settings.values }, 'put');
    for (const id of [light, hvac])
      await write('/devices/' + id + '/resume-auto', { requestId: crypto.randomUUID() });
  }
});
