import { expect } from '@playwright/test';

export const light = '88888888-8888-4888-8888-888888888888';
export async function login(page, member = false) {
  await page.goto('/home');
  await page.getByLabel('账号', {exact: true}).fill(process.env[member ? 'BOOTSTRAP_MEMBER_USERNAME' : 'BOOTSTRAP_ADMIN_USERNAME']);
  await page.getByLabel('密码', {exact: true}).fill(process.env[member ? 'BOOTSTRAP_MEMBER_PASSWORD' : 'BOOTSTRAP_ADMIN_PASSWORD']);
  await page.getByRole('button', {name: '登录', exact: true}).click();
  await expect(page.getByTestId('connection')).toHaveText('实时连接');
  const row = page.getByRole('row').filter({has: page.getByRole('cell', {name: '客厅灯', exact: true})});
  if (await row.count()) await row.getByRole('button', {name: '选择设备', exact: true}).click();
  await expect(page.getByTestId('panel-power')).not.toHaveText('—');
}

export async function headersFor(page) {
  const session = await (await page.request.get('/api/auth/me')).json();
  return {'Origin': new URL(page.url()).origin, 'X-CSRF-Token': session.csrfToken};
}
