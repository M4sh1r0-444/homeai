import { test,expect } from '@playwright/test';
import { login,headersFor } from './helpers';

test('T09 JSON校验失败无写入、预览不提交、确认导入与导出',async({page})=>{
  await login(page);await expect(page.getByTestId('save-status')).toHaveText('已保存');
  const before=await(await page.request.get('/api/floorplans/home')).json(),headers=await headersFor(page);
  const payload=await(await page.request.get('/api/furniture/export')).json();
  payload.document.rooms=[];payload.document.walls=[];
  const obj={...payload.document.objects[0],id:crypto.randomUUID(),name:`导入页面${Date.now()}`,xCm:100,yCm:180};payload.document.objects=[obj];
  await page.getByRole('link',{name:'物品管理',exact:true}).click();
  await page.getByRole('button',{name:'导入 / 导出',exact:true}).click();
  const file=page.getByLabel('选择 JSON 文件',{exact:true});
  await file.setInputFiles({name:'invalid.json',mimeType:'application/json',buffer:Buffer.from('{bad json')});await page.getByRole('button',{name:'校验并预览',exact:true}).click();await expect(page.getByRole('alert')).toContainText('JSON无法解析');
  expect((await(await page.request.get('/api/floorplans/home')).json()).version).toBe(before.version);
  const invalid=structuredClone(payload);invalid.document.objects[0].xCm=0;
  await file.setInputFiles({name:'bounds.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(invalid))});await page.getByRole('button',{name:'校验并预览',exact:true}).click();await expect(page.getByTestId('import-preview')).toContainText('校验失败');
  await file.setInputFiles({name:'valid.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(payload))});await page.getByRole('button',{name:'校验并预览',exact:true}).click();await expect(page.getByTestId('import-preview')).toContainText('尚未写入空间');
  expect((await(await page.request.get('/api/floorplans/home')).json()).version).toBe(before.version);
  await page.getByRole('button',{name:'确认提交导入',exact:true}).click();await expect(page.getByRole('status')).toContainText('导入成功');await expect(page.getByRole('row').filter({hasText:obj.name})).toHaveCount(1);
  const download=page.waitForEvent('download');await page.getByRole('button',{name:'导出完整空间',exact:true}).click();expect((await download).suggestedFilename()).toBe('homeai-space.json');
  const current=await(await page.request.get('/api/floorplans/home')).json();const{id,version,updatedAt,...document}=current;void id;void updatedAt;
  document.objects=document.objects.filter(item=>item.id!==obj.id);
  expect((await page.request.put('/api/floorplans/home',{headers,data:{expectedVersion:version,document}})).status()).toBe(200);
});
