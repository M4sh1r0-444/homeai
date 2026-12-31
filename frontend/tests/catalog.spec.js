import { test, expect } from '@playwright/test';
import { login, headersFor } from './helpers';

test('T07 管理界面注册加湿器、通用图布放和动态能力真实控制', async ({page}) => {
  await login(page); await page.getByRole('link', {name:'类型管理',exact:true}).click();
  const code=`humidifier_${Date.now()}`, name=`加湿器${Date.now()}`;
  await page.getByLabel('类型编码',{exact:true}).fill(code);
  await page.getByLabel('类型名称',{exact:true}).fill(name);
  await page.getByRole('button',{name:'添加字段',exact:true}).click();
  await page.getByLabel('字段1键',{exact:true}).fill('power'); await page.getByLabel('字段1标签',{exact:true}).fill('开关');
  await page.getByRole('button',{name:'添加字段',exact:true}).click();
  await page.getByLabel('字段2键',{exact:true}).fill('humidity_target'); await page.getByLabel('字段2标签',{exact:true}).fill('目标湿度');
  await page.getByLabel('字段2类型',{exact:true}).selectOption('number');
  await page.getByLabel('字段2min',{exact:true}).fill('20'); await page.getByLabel('字段2max',{exact:true}).fill('80');
  await page.getByLabel('字段2step',{exact:true}).fill('5'); await page.getByLabel('字段2默认值',{exact:true}).fill('50');
  await page.getByRole('button',{name:'保存类型',exact:true}).click(); await expect(page.getByRole('status')).toHaveText('类型已保存');
  await page.getByRole('button',{name:'家具模板',exact:true}).click();
  await page.getByLabel('类型编码',{exact:true}).fill(`${code}_item`);await page.getByLabel('类型名称',{exact:true}).fill(`${name}模板`);
  await page.getByLabel('关联设备类型',{exact:true}).selectOption({label:name});
  await page.getByRole('button',{name:'保存类型',exact:true}).click();
  await expect(page.getByRole('row').filter({hasText:`${code}_item`})).toBeVisible();
  await page.getByRole('link',{name:'空间与控制',exact:true}).click();
  await page.getByRole('button',{name:/布放/}).click();
  await page.getByRole('button',{name:new RegExp(`${name}模板`)}).click();
  await page.getByLabel('xCm',{exact:true}).fill('100');
  await page.getByLabel('yCm',{exact:true}).fill('100');
  await expect(page.getByTestId('save-status')).toHaveText('已保存');
  await page.getByRole('button',{name:'设备控制',exact:true}).click();
  await expect(page.getByRole('button',{name:'设置目标湿度',exact:true})).toBeVisible();
  await page.getByLabel('目标湿度目标',{exact:true}).fill('55');await page.getByRole('button',{name:'设置目标湿度',exact:true}).click();
  await expect(page.getByTestId('command-feedback').first()).toContainText('执行成功');
  await page.reload();await expect(page.getByTestId('connection')).toHaveText('实时连接');
  await page.getByRole('button',{name:`选择${name}模板`,exact:true}).click();
  await expect(page.getByText('确认值：55%',{exact:true})).toBeVisible();
  const headers=await headersFor(page), current=await (await page.request.get('/api/floorplans/home')).json();
  const {id,version,updatedAt,...document}=current; void id;void updatedAt;
  document.objects=document.objects.filter(item=>item.name!==`${name}模板`);
  expect((await page.request.put('/api/floorplans/home',{headers,data:{expectedVersion:version,document}})).status()).toBe(200);
});

test('T07 每类本地示意图可访问', async ({page}) => {
  await login(page);
  const types=await (await page.request.get('/api/furniture-types?pageSize=100')).json();
  expect(types.items.length).toBeGreaterThanOrEqual(9);
  for(const type of types.items){const image=await page.request.get(type.imagePath);expect(image.status()).toBe(200);expect(image.headers()['content-type']).toContain('image/svg+xml');}
});
