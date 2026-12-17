import { test, expect } from '@playwright/test';
import { login, headersFor } from './helpers';
async function at(page,x,y){await page.getByTestId('editor-canvas').scrollIntoViewIfNeeded();return page.getByTestId('editor-canvas').evaluate((svg,{x,y})=>{const p=new DOMPoint(x,y).matrixTransform(svg.getScreenCTM());return{x:p.x,y:p.y};},{x,y});}
async function draw(page,x1,y1,x2,y2){await page.getByRole('button',{name:'画墙',exact:true}).click();const a=await at(page,x1,y1),b=await at(page,x2,y2);await page.mouse.click(a.x,a.y);await page.mouse.click(b.x,b.y);}

test('T08 墙体端点、拖动防抖、旋转与已保存删除撤销新ID',async({page})=>{
  await login(page);await expect(page.getByTestId('save-status')).toHaveText('已保存');
  const before=await(await page.request.get('/api/floorplans/home')).json(),headers=await headersFor(page);
  await draw(page,80,80,240,80);await expect(page.getByTestId('save-status')).toHaveText('已保存');
  await draw(page,244,84,400,100);await expect(page.getByTestId('save-status')).toHaveText('已保存');
  let current=await(await page.request.get('/api/floorplans/home')).json();
  expect(current.walls.at(-1).start).toEqual(current.walls.at(-2).end);
  await page.getByTitle('拖放吸顶灯',{exact:true}).dragTo(page.getByTestId('editor-canvas'),{targetPosition:{x:100,y:120}});
  const name=`撤销灯${Date.now()}`;await page.getByLabel('物品名称',{exact:true}).fill(name);await page.getByLabel('xCm',{exact:true}).fill('165');await page.getByLabel('yCm',{exact:true}).fill('200');
  await expect(page.getByTestId('save-status')).toHaveText('已保存');
  let writes=0;page.on('request',r=>{if(r.method()==='PUT'&&r.url().endsWith('/api/floorplans/home'))writes++;});
  const a=await at(page,165,200),b=await at(page,220,240);
  await page.mouse.click(a.x,a.y);
  await expect(page.getByLabel('xCm',{exact:true})).toHaveValue('165');
  await expect(page.getByTestId('save-status')).toHaveText('已保存');
  await page.mouse.move(a.x,a.y);await page.mouse.down();await page.mouse.move(b.x,b.y,{steps:20});expect(writes).toBe(0);await page.mouse.up();
  await expect(page.getByTestId('save-status')).toHaveText('已保存');expect(writes).toBe(1);
  await page.getByRole('button',{name:'旋转90°',exact:true}).click();await expect(page.getByTestId('save-status')).toHaveText('已保存');
  current=await(await page.request.get('/api/floorplans/home')).json();const obj=current.objects.find(o=>o.name===name);expect(obj.rotationDeg).toBe(90);
  const old=await(await page.request.get(`/api/furniture/${obj.id}`)).json();
  let warning; page.once('dialog',d=>{warning=d.message();return d.accept();});await page.getByRole('button',{name:'删除选中',exact:true}).click();expect(warning).toContain('未发送的关联动作将取消');await expect(page.getByTestId('save-status')).toHaveText('已保存');
  expect((await(await page.request.get(`/api/devices/${old.deviceId}`)).json()).archived).toBe(true);
  await page.getByRole('button',{name:'撤销',exact:true}).click();await expect(page.getByText(/恢复为新实例、新设备/)).toBeVisible();await expect(page.getByTestId('save-status')).toHaveText('已保存');
  current=await(await page.request.get('/api/floorplans/home')).json();const restored=current.objects.find(o=>o.name===name);expect(restored.id).not.toBe(obj.id);
  const projection=await(await page.request.get(`/api/furniture/${restored.id}`)).json();expect(projection.deviceId).not.toBe(old.deviceId);
  await page.getByRole('button',{name:'重做',exact:true}).click();await expect(page.getByTestId('save-status')).toHaveText('已保存');
  const latest=await(await page.request.get('/api/floorplans/home')).json();const{id,version,updatedAt,...document}=latest;void id;void updatedAt;
  document.walls=document.walls.filter(w=>before.walls.some(old=>old.id===w.id));
  expect((await page.request.put('/api/floorplans/home',{headers,data:{expectedVersion:version,document}})).status()).toBe(200);
});

test('T08 搜索交集、列表与图双向定位、加载失败不写空文档',async({page})=>{
  await login(page);await expect(page.getByTestId('save-status')).toHaveText('已保存');
  await page.getByRole('link',{name:'物品管理',exact:true}).click();await page.getByLabel('搜索物品',{exact:true}).fill('客厅灯');
  await page.getByLabel('筛选类别',{exact:true}).selectOption('lighting');
  const row=page.getByRole('row').filter({hasText:'客厅灯'});await expect(row).toHaveCount(1);
  await row.getByRole('button',{name:'在图中定位'}).click();await expect(page.getByLabel('物品名称',{exact:true})).toHaveValue('客厅灯');
  await page.getByRole('button',{name:'选择客厅灯',exact:true}).click();await expect(page.locator('#items tr[data-selected=true]')).toContainText('客厅灯');
  let writes=0;await page.route('**/api/floorplans/home',route=>{if(route.request().method()==='GET')route.abort();else{writes++;route.continue();}});
  await page.reload();await expect(page.getByTestId('save-status')).toHaveText('读取失败');expect(writes).toBe(0);
});
