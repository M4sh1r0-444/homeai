import { test, expect } from '@playwright/test';

test('真实登录、刷新恢复、退出、失效 cookie 与错误口令', async ({page, context, browser}, info) => {
  await page.goto('/home');
  await expect(page.getByRole('heading', {name: '登录家居控制台'})).toBeVisible();
  await page.getByLabel('账号', {exact: true}).fill(process.env.BOOTSTRAP_ADMIN_USERNAME);
  await page.getByLabel('密码', {exact: true}).fill('incorrect-password');
  await page.getByRole('button', {name: '登录', exact: true}).click();
  await expect(page.getByRole('alert')).toHaveText('账号或密码错误');
  await page.getByLabel('密码', {exact: true}).fill(process.env.BOOTSTRAP_ADMIN_PASSWORD);
  await page.getByRole('button', {name: '登录', exact: true}).click();
  await expect(page.getByRole('heading', {name: `你好，${process.env.BOOTSTRAP_ADMIN_USERNAME}`})).toBeVisible();
  await expect(page.getByText('当前角色：')).toContainText('管理员');
  const cookie = (await context.cookies()).find(item => item.name === 'session');
  expect(cookie.httpOnly).toBe(true); expect(cookie.sameSite).toBe('Strict');
  await page.reload();
  await expect(page.getByRole('button', {name: '退出登录'})).toBeVisible();
  expect(await page.evaluate(() => localStorage.length)).toBe(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({path: `../docs/test-reports/evidence/${process.env.E2E_EVIDENCE_PREFIX || 'stage3'}-auth-${info.project.name}.png`});
  test.info().annotations.push({type: 'browserVersion', description: browser.version()});
  await page.getByRole('button', {name: '退出登录'}).click();
  await expect(page.getByRole('heading', {name: '登录家居控制台'})).toBeVisible();
  await context.addCookies([cookie]);
  await page.reload();
  await expect(page.getByRole('heading', {name: '登录家居控制台'})).toBeVisible();
});

test('成员身份、真实越权与 CSRF 拒绝', async ({page, baseURL}) => {
  await page.goto('/login');
  await page.getByLabel('账号', {exact: true}).fill(process.env.BOOTSTRAP_MEMBER_USERNAME);
  await page.getByLabel('密码', {exact: true}).fill(process.env.BOOTSTRAP_MEMBER_PASSWORD);
  await page.getByRole('button', {name: '登录', exact: true}).click();
  await expect(page.getByText('当前角色：')).toContainText('家庭成员');
  const statuses = await page.evaluate(async origin => {
    const session = await (await fetch('/api/auth/me')).json();
    const denied = await fetch('/api/categories', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': session.csrfToken, 'X-Role': 'admin'}, body: JSON.stringify({code: 'fake'})});
    const csrf = await fetch('/api/auth/logout', {method: 'POST'});
    return [denied.status, csrf.status, location.origin === origin];
  }, baseURL);
  expect(statuses).toEqual([403, 403, true]);
  await page.getByRole('button', {name: '退出登录'}).click();
  await expect(page.getByRole('heading', {name: '登录家居控制台'})).toBeVisible();
});
