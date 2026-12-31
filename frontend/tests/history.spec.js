import { test,expect } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import { login,headersFor,injectFault } from './helpers';

async function add(page,code,name){
  const headers=await headersFor(page),before=await(await page.request.get('/api/floorplans/home')).json();
  const templates=await(await page.request.get('/api/furniture-types?pageSize=100')).json(),template=templates.items.find(t=>t.code===code);
  const object={id:randomUUID(),typeId:template.id,name,xCm:100,yCm:180,widthCm:30,depthCm:30,heightCm:30,rotationDeg:0,attributes:{}};
  const response=await page.request.post('/api/furniture',{headers,data:{floorplanVersion:before.version,object}});expect(response.status()).toBe(201);
  return (await response.json()).item;
}
async function remove(page,item){const headers=await headersFor(page),current=await(await page.request.get('/api/floorplans/home')).json();expect((await page.request.delete(`/api/furniture/${item.id}?floorplanVersion=${current.version}`,{headers})).status()).toBe(200);}

test('T10 真数值历史、布尔事件、三处一致及归档后历史',async({page,browser},info)=>{
  await login(page);const item=await add(page,'ceiling_light',`历史灯${Date.now()}`);
  await page.goto(`/devices?device=${item.deviceId}`);
  await page.getByRole('button',{name:'展开状态历史',exact:true}).click();
  await expect(page.getByTestId('history-empty')).toBeVisible();
  for(const value of ['35','45']){await page.getByLabel('亮度目标',{exact:true}).fill(value);await page.getByRole('button',{name:'设置亮度',exact:true}).click();await expect(page.getByTestId('command-feedback').first()).toContainText('执行成功');}
  await expect(page.getByTestId('history-chart').locator('circle')).toHaveCount(2);
  const logs=await(await page.request.get(`/api/devices/${item.deviceId}/state-logs?capability=brightness`)).json();expect(logs.items.map(row=>row.value)).toEqual([35,45]);
  expect(await page.getByTestId('history-chart').locator('circle').evaluateAll(nodes=>nodes.map(n=>n.dataset.logId))).toEqual(logs.items.map(row=>row.id));
  await page.getByRole('link',{name:'空间与控制',exact:true}).click();
  for(const id of ['floor-confirmed','list-confirmed','panel-confirmed'])await expect(page.getByTestId(id).locator('[data-capability=brightness]')).toHaveText('亮度：45%');
  await page.getByRole('button',{name:'查看历史',exact:true}).click();
  await page.getByRole('button',{name:'展开状态历史',exact:true}).click();
  await page.getByLabel('历史能力',{exact:true}).selectOption('power');
  for(const label of ['开关：开启','开关：关闭']){await page.getByRole('button',{name:label,exact:true}).click();await expect(page.getByTestId('command-feedback').first()).toContainText('执行成功');}
  await expect(page.getByTestId('history-events').locator('tbody tr')).toHaveCount(2);await expect(page.getByTestId('history-chart')).toHaveCount(0);
  const boolean=await(await page.request.get(`/api/devices/${item.deviceId}/state-logs?capability=power`)).json();expect(boolean.items.map(row=>row.value)).toEqual([true,false]);
  await remove(page,item);await page.getByLabel('包含归档设备',{exact:true}).check();
  await page.getByRole('row').filter({hasText:item.name}).getByRole('button',{name:'选择设备',exact:true}).click();
  await expect(page.locator('#panel')).toContainText('已归档');
  if(await page.getByRole('button',{name:'展开状态历史',exact:true}).count())await page.getByRole('button',{name:'展开状态历史',exact:true}).click();
  await page.getByLabel('历史能力',{exact:true}).selectOption('brightness');
  await expect(page.getByTestId('history-chart').locator('circle')).toHaveCount(2);await expect(page.getByRole('button',{name:/^开关：/})).toHaveCount(0);
  expect((await(await page.request.get(`/api/devices/${item.deviceId}/state-logs?capability=brightness`)).json()).items).toEqual(logs.items);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.screenshot({path:`../docs/test-reports/evidence/${process.env.E2E_EVIDENCE_PREFIX||'t10'}-history-${info.project.name}.png`,fullPage:true});test.info().annotations.push({type:'browserVersion',description:browser.version()});
});

test('T10 枚举事件、加载/错误重试/空历史与离线控件',async({page})=>{
  await login(page);const item=await add(page,'wall_ac',`历史空调${Date.now()}`);
  let release;const gate=new Promise(resolve=>{release=resolve;});
  await page.route('**/api/devices/*/state-logs?**',async route=>{await gate;await route.continue();});
  await page.goto(`/devices?device=${item.deviceId}`);
  await page.getByRole('button',{name:'展开状态历史',exact:true}).click();
  await expect(page.getByTestId('history-loading')).toBeVisible();release();await expect(page.getByTestId('history-empty')).toBeVisible();await page.unroute('**/api/devices/*/state-logs?**');
  await page.getByLabel('模式目标',{exact:true}).selectOption('heat');await page.getByRole('button',{name:'设置模式',exact:true}).click();await expect(page.getByTestId('command-feedback').first()).toContainText('执行成功');
  await page.route('**/api/devices/*/state-logs?**',route=>route.abort());await page.getByLabel('历史能力',{exact:true}).selectOption('mode');await expect(page.getByRole('button',{name:'重试历史',exact:true})).toBeVisible();await page.unroute('**/api/devices/*/state-logs?**');await page.getByRole('button',{name:'重试历史',exact:true}).click();
  await expect(page.getByTestId('history-events')).toContainText('heat');await expect(page.getByTestId('history-chart')).toHaveCount(0);
  await page.getByLabel('历史开始时间',{exact:true}).fill('2099-01-01T00:00');await page.getByRole('button',{name:'查询历史',exact:true}).click();await expect(page.getByTestId('history-empty')).toBeVisible();await page.getByRole('button',{name:'全部时间',exact:true}).click();await expect(page.getByTestId('history-events')).toContainText('heat');
  await injectFault(page,'模拟离线');await expect(page.getByRole('button',{name:'设置模式',exact:true})).toBeDisabled();await expect(page.locator('#panel')).toContainText('最后确认值');await injectFault(page,'清除模拟故障');await expect(page.getByRole('button',{name:'设置模式',exact:true})).toBeEnabled();
  await remove(page,item);
});
