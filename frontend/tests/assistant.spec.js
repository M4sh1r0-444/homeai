import { test, expect } from '@playwright/test';
import { login, headersFor } from './helpers';

test('家庭助手 · 关键词、澄清、确认与真实回执', async ({ page, browser }, info) => {
  info.annotations.push({ type: 'browserVersion', description: browser.version() });
  await login(page, info.project.name.startsWith('msedge'));
  const headers = await headersFor(page);
  const bindings = await (await page.request.get('/api/automation-bindings')).json();
  const room = bindings.rooms.find(b => b.hvac && b.lights.length);
  const hvac = room.hvac.deviceId, light = room.lights[0].deviceId;
  const capture = name => page.screenshot({ path: '../docs/test-reports/evidence/' + (process.env.E2E_EVIDENCE_PREFIX || '') + 't14-' + name + '-' + info.project.name + '.png', fullPage: true });
  await page.getByRole('link', {name:'家庭助手'}).click();
  const send = async text => {
    await page.getByLabel('控制指令').fill(text);
    await page.getByRole('button', {name:'发送指令'}).click();
  };
  const read = async id => (await page.request.get('/api/devices/' + id)).json();
  try {
    await send('把客厅空调调到26度');
    await expect(page.getByTestId('nl-result')).toHaveText('成功');
    expect((await read(hvac)).state.target_temp).toBe(26);
    await expect(page.getByText('关键词降级', {exact:true})).toBeVisible();
    await expect(page.getByText(/降级原因：未配置模型/)).toBeVisible();
    await capture('fallback');
    await page.getByLabel('解析方式').selectOption('keyword');
    await send('打开灯');
    await expect(page.getByText(/找到多个匹配项/)).toBeVisible();
    await expect(page.getByText('关键词解析', {exact:true})).toBeVisible();
    await capture('choice');
    await page.getByRole('button').filter({hasText:light.slice(-8)}).click();
    await expect(page.getByTestId('nl-result')).toHaveText('成功');
    expect((await read(light)).state.power).toBe(true);
    await send('把空调调到16度');
    await page.getByRole('button', {name:'取消',exact:true}).click();
    await expect(page.getByText(/已取消，未下发/)).toBeVisible();
    expect((await read(hvac)).state.target_temp).toBe(26);
    await send('把空调调到17度，把窗帘开合40%');
    const confirm = page.getByRole('button', {name:'确认执行'});
    await expect(confirm).toBeVisible();
    await capture('confirm');
    await confirm.click();
    await expect(page.getByTestId('nl-result')).toHaveText(['成功','成功']);
    expect((await read(hvac)).state.target_temp).toBe(17);
    expect((await read(room.curtain.deviceId)).state.position).toBe(40);
  } finally {
    for (const id of [light, hvac, room.curtain.deviceId]) {
      const r = await page.request.post('/api/devices/' + id + '/resume-auto', {headers, data:{requestId:crypto.randomUUID()}});
      expect(r.ok()).toBeTruthy();
    }
  }
});
