import { test, expect } from '@playwright/test';
import { login, headersFor } from './helpers';

test('T06 仅离开编辑页时确认新草稿，保留后跨页不重复提醒', async ({page}) => {
  await login(page);
  await page.getByRole('button', {name: '空间属性', exact: true}).click();
  const go = name => page.getByRole('link', {name, exact: true}).click();
  const name = page.getByLabel('物品名称', {exact: true});
  const original = await name.inputValue();
  await page.route('**/api/floorplans/home', route => route.request().method() === 'PUT' ? route.abort() : route.continue());
  await name.fill(original + '草稿');
  await expect(page.getByTestId('save-status')).toContainText('保存失败');
  const prompts = [];
  let accept = false;
  page.on('dialog', async dialog => {
    prompts.push(dialog.message());
    if (accept) await dialog.accept();
    else await dialog.dismiss();
  });
  await go('空间与控制');
  expect(prompts).toHaveLength(0);
  await go('环境与温控');
  expect(prompts).toHaveLength(1);
  await expect(name).toHaveValue(original + '草稿');
  accept = true;
  await go('环境与温控');
  await expect(page.getByRole('heading', {name:'环境与动态温控'})).toBeVisible();
  await go('设备与历史');
  await go('场景与执行');
  await go('物品管理');
  await expect(name).toHaveValue(original + '草稿');
  await go('空间与控制');
  await go('策略与绑定');
  expect(prompts).toHaveLength(2);
  await go('物品管理');
  await name.fill(original + '再次修改');
  await go('家庭助手');
  expect(prompts).toHaveLength(3);
  await go('空间与控制');
  await expect(name).toHaveValue(original + '再次修改');
  await expect(page.getByTestId('save-status')).toContainText('保存失败');
});

test('T06 布放、保存、移动刷新和服务器冲突保留草稿', async ({page}) => {
  await login(page);
  await expect(page.getByTestId('save-status')).toHaveText('已保存');
  const before = await (await page.request.get('/api/floorplans/home')).json();
  const headers = await headersFor(page);
  await page.getByRole('button', {name: /布放/}).click();
  await page.getByTitle('拖放吸顶灯', {exact: true}).click();
  const name = `浏览器灯${Date.now()}`;
  await page.getByLabel('物品名称', {exact: true}).fill(name);
  await expect(page.getByTestId('save-status')).toHaveText('已保存');
  await page.reload();
  await expect(page.getByRole('button', {name: `选择${name}`, exact: true})).toBeVisible();
  await page.getByRole('button', {name: `选择${name}`, exact: true}).click();
  await page.getByRole('button', {name: '空间属性', exact: true}).click();
  await page.getByLabel('xCm', {exact: true}).fill('180');
  await expect(page.getByTestId('save-status')).toHaveText('已保存');
  const current = await (await page.request.get('/api/floorplans/home')).json();
  const {id, version, updatedAt, ...document} = current;
  void id; void updatedAt;
  expect(document.objects.find(item => item.name === name).xCm).toBe(180);
  await page.getByLabel('物品名称', {exact: true}).fill(`${name}本地草稿`);
  const external = await page.request.put('/api/floorplans/home', {headers, data: {expectedVersion: version, document}});
  expect(external.status()).toBe(200);
  await expect(page.getByTestId('save-status')).toContainText('版本冲突');
  await expect(page.getByLabel('物品名称', {exact: true})).toHaveValue(`${name}本地草稿`);
  const download = page.waitForEvent('download'); await page.getByRole('button', {name: '导出本地草稿'}).click(); await download;
  // Remove only this case's added object, preserving pre-existing user/test geometry.
  const latest = await (await page.request.get('/api/floorplans/home')).json();
  const clean = {...document, objects: document.objects.filter(item => before.objects.some(old => old.id === item.id))};
  expect((await page.request.put('/api/floorplans/home', {headers, data: {expectedVersion: latest.version, document: clean}})).status()).toBe(200);
});

test('T06 保存网络失败保留草稿，可重试', async ({page}) => {
  await login(page);
  await expect(page.getByTestId('save-status')).toHaveText('已保存');
  await page.getByRole('button', {name: '选择客厅灯', exact: true}).click();
  await page.getByRole('button', {name: '空间属性', exact: true}).click();
  const name = await page.getByLabel('物品名称', {exact: true}).inputValue();
  await page.route('**/api/floorplans/home', route => route.request().method() === 'PUT' ? route.abort() : route.continue());
  await page.getByLabel('物品名称', {exact: true}).fill(`${name}草稿`);
  await expect(page.getByTestId('save-status')).toContainText('保存失败');
  await expect(page.getByLabel('物品名称', {exact: true})).toHaveValue(`${name}草稿`);
  await page.unroute('**/api/floorplans/home');
  await page.getByRole('button', {name: '重试', exact: true}).click();
  await expect(page.getByTestId('save-status')).toHaveText('已保存');
  await page.getByLabel('物品名称', {exact: true}).fill(name);
  await expect(page.getByTestId('save-status')).toHaveText('已保存');
});

test('T06 两个真实标签页：旧版本409且本地草稿保留',async({page,context})=>{
  await login(page);await expect(page.getByTestId('save-status')).toHaveText('已保存');
  await page.getByRole('button',{name:'空间属性',exact:true}).click();
  const original=await page.getByLabel('物品名称',{exact:true}).inputValue();
  const other=await context.newPage();await other.goto('/home');await expect(other.getByTestId('connection')).toHaveText('实时连接');
  await other.getByRole('row').filter({has:other.getByRole('cell',{name:'客厅灯',exact:true})}).getByRole('button',{name:'选择设备',exact:true}).click();
  await other.getByRole('button',{name:'空间属性',exact:true}).click();
  let release,mark;const gate=new Promise(resolve=>{release=resolve;}),captured=new Promise(resolve=>{mark=resolve;});
  await page.route('**/api/floorplans/home',async route=>{if(route.request().method()!=='PUT')return route.continue();mark();await gate;await route.continue();});
  await page.getByLabel('物品名称',{exact:true}).fill(`${original} A草稿`);await captured;
  await other.getByLabel('物品名称',{exact:true}).fill(`${original} B已保存`);await expect(other.getByTestId('save-status')).toHaveText('已保存');release();
  await expect(page.getByTestId('save-status')).toContainText('版本冲突');await expect(page.getByLabel('物品名称',{exact:true})).toHaveValue(`${original} A草稿`);
  const current=await(await other.request.get('/api/floorplans/home')).json(),headers=await headersFor(other);
  const{id,version,updatedAt,...document}=current;void id;void updatedAt;
  document.objects=document.objects.map(item=>item.name===`${original} B已保存`?{...item,name:original}:item);
  expect((await other.request.put('/api/floorplans/home',{headers,data:{expectedVersion:version,document}})).status()).toBe(200);await other.close();
});
