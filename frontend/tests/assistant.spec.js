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

test('家庭助手 · 切换页面与刷新后保留对话记录，清空与退出后重置', async ({ page }, info) => {
  await login(page, info.project.name.startsWith('msedge'));
  const headers = await headersFor(page);
  const bindings = await (await page.request.get('/api/automation-bindings')).json();
  const room = bindings.rooms.find(b => b.hvac && b.lights.length);
  const hvac = room.hvac.deviceId;
  await page.getByRole('link', { name: '家庭助手', exact: true }).click();
  try {
    await page.getByLabel('控制指令').fill('把客厅空调调到25度');
    await page.getByRole('button', { name: '发送指令' }).click();
    await expect(page.getByTestId('nl-result')).toHaveText('成功');

    // 切换到其他页面再返回，对话与执行结果完整保留
    await page.getByRole('link', { name: '空间与控制', exact: true }).click();
    await expect(page.getByRole('heading', { name: '空间与控制' })).toBeVisible();
    await page.getByRole('link', { name: '家庭助手', exact: true }).click();
    await expect(page.getByText('把客厅空调调到25度')).toBeVisible();
    await expect(page.getByTestId('nl-result')).toHaveText('成功');

    // 在家庭助手页刷新后停留在当前页且对话仍保留
    await page.reload();
    await expect(page.getByRole('heading', { name: '家庭助手', level: 1 })).toBeVisible();
    await expect(page.getByText('把客厅空调调到25度')).toBeVisible();
    await expect(page.getByTestId('nl-result')).toHaveText('成功');

    // 清空对话后切页返回仍保持空态
    await page.getByRole('button', { name: '清空对话' }).click();
    await expect(page.getByText('把客厅空调调到25度')).toHaveCount(0);
    await page.getByRole('link', { name: '设备与历史', exact: true }).click();
    await page.getByRole('link', { name: '家庭助手', exact: true }).click();
    await expect(page.getByText('把客厅空调调到25度')).toHaveCount(0);
  } finally {
    const r = await page.request.post('/api/devices/' + hvac + '/resume-auto', {
      headers,
      data: { requestId: crypto.randomUUID() },
    });
    expect(r.ok()).toBeTruthy();
  }
});

test('家庭助手 · 权限控制管理与成员越权拦截', async ({ page }) => {
  const loginAs = async (username, password) => {
    const logoutBtn = page.getByRole('button', { name: '退出登录' });
    if (await logoutBtn.isVisible().catch(() => false)) {
      await logoutBtn.click();
      await expect(page.getByRole('heading', { name: '登录家居控制台' })).toBeVisible();
    } else {
      await page.goto('/login');
    }
    await page.getByLabel('账号', { exact: true }).fill(username);
    await page.getByLabel('密码', { exact: true }).fill(password);
    await page.getByRole('button', { name: '登录', exact: true }).click();
    await expect(page.getByRole('heading', { name: '空间与控制', level: 1 })).toBeVisible();
  };

  // 1. 成员尝试越权新增房间被拦截
  await loginAs(process.env.BOOTSTRAP_MEMBER_USERNAME, process.env.BOOTSTRAP_MEMBER_PASSWORD);
  await page.getByRole('link', { name: '家庭助手', exact: true }).click();
  await expect(page.getByTestId('assistant-role-scope')).toContainText('成员');
  await page.getByLabel('控制指令').fill('在客厅右侧加一个300×300的书房');
  await page.getByRole('button', { name: '发送指令' }).click();
  await expect(page.getByText('权限拦截', { exact: true })).toBeVisible();
  await expect(page.getByTestId('ai-permission-denied')).toContainText('权限不足');
  if (process.env.E2E_EVIDENCE_PREFIX) {
    await page.screenshot({ path: `../docs/test-reports/evidence/${process.env.E2E_EVIDENCE_PREFIX}member-denied.png`, fullPage: true });
  }

  // 2. 管理员查看越权审计并关闭成员设备控制权限
  await loginAs(process.env.BOOTSTRAP_ADMIN_USERNAME, process.env.BOOTSTRAP_ADMIN_PASSWORD);
  try {
    await page.getByRole('link', { name: '家庭助手', exact: true }).click();
    await expect(page.getByTestId('assistant-role-scope')).toContainText('管理员');
    await page.getByRole('button', { name: '权限管理', exact: true }).click();
    await expect(page.getByTestId('ai-permissions-panel')).toBeVisible();
    await expect(page.getByTestId('ai-permission-audit')).toContainText('新增房间');
    if (process.env.E2E_EVIDENCE_PREFIX) {
      await page.screenshot({ path: `../docs/test-reports/evidence/${process.env.E2E_EVIDENCE_PREFIX}admin-panel.png`, fullPage: true });
    }

    const ctrlToggle = page.getByLabel('成员允许控制设备', { exact: true });
    await ctrlToggle.uncheck();
    await page.getByRole('button', { name: '保存权限策略', exact: true }).click();
    await expect(page.getByText(/权限策略已保存/)).toBeVisible();

    // 3. 成员再次尝试控制设备即被后端拦截
    await loginAs(process.env.BOOTSTRAP_MEMBER_USERNAME, process.env.BOOTSTRAP_MEMBER_PASSWORD);
    await page.getByRole('link', { name: '家庭助手', exact: true }).click();
    await page.getByLabel('控制指令').fill('把客厅空调调到25度');
    await page.getByRole('button', { name: '发送指令' }).click();
    await expect(page.getByText('权限拦截', { exact: true })).toBeVisible();
    await expect(page.getByTestId('ai-permission-denied')).toContainText('禁止家庭成员通过家庭助手控制设备');
  } finally {
    await loginAs(process.env.BOOTSTRAP_ADMIN_USERNAME, process.env.BOOTSTRAP_ADMIN_PASSWORD);
    const h = await headersFor(page);
    const cur = await (await page.request.get('/api/ai/permissions')).json();
    await page.request.put('/api/ai/permissions', {
      headers: h,
      data: {
        expectedVersion: cur.version,
        memberPolicy: {
          controlDevice: true,
          runScene: true,
          personalModelConfig: true,
          allowedRoomIds: [],
        },
      },
    });
    await page.request.delete('/api/ai/permissions/audit', { headers: h });
  }
});
