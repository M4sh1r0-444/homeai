import { test, expect } from '@playwright/test';
import { login, headersFor } from './helpers';

test('A28 光照不变，界面调整阈值触发真实自动开灯，恢复原设置', async ({page}) => {
  await login(page);
  const headers=await headersFor(page);
  const read=async path=>(await page.request.get('/api'+path)).json();
  async function write(path,data,method='post') {
    const response=await page.request[method]('/api'+path,{headers,data});
    expect(response.ok()).toBeTruthy();
    return response.json();
  }
  const original=await read('/settings/strategy');
  const room=(await read('/automation-bindings')).rooms.find(r=>r.lights.length&&r.sensors.illuminance);
  const id=room.lights[0].deviceId, key=room.lights[0].powerKey;
  const power=async()=>(await read('/devices/'+id)).state[key];
  const initial=await read('/simulator');
  const path='/simulator/rooms/'+room.roomId+'/reading';
  const inject=(metric,value,durationSeconds=60)=>write(path,{metric,value,valid:true,durationSeconds});
  const change=async paused=>{const s=await read('/simulator');return write('/simulator',
    {expectedVersion:s.version,speed:initial.speed,seed:s.seed,paused},'put')};
  try {
    await change(true);
    await write('/simulator/profile',{expectedVersion:(await read('/simulator')).version,profile:'sleep_conflict',
      seed:initial.seed,simulationTime:'2026-07-01T15:30:00Z'});
    await inject('presence',true);
    await inject('illuminance',300);
    await write('/devices/'+id+'/resume-auto',{requestId:crypto.randomUUID()});
    await change(false);
    await expect.poll(power).toBe(false);
    await inject('illuminance',175);
    await page.getByRole('link',{name:'策略与绑定'}).click();
    await page.getByRole('tab',{name:'接管与光照优先级',exact:true}).click();
    const input=page.getByLabel('自动开灯阈值 lx',{exact:true});
    await expect(input).toHaveValue('150');
    await page.waitForTimeout(1500);
    expect(await power()).toBe(false);
    await input.fill('200');
    await page.getByRole('button',{name:'保存策略设置'}).click();
    await expect(page.getByRole('status')).toContainText('策略设置已保存');
    await expect.poll(power,{timeout:8000}).toBe(true);
    await page.getByRole('link',{name:'空间与控制'}).click();
    await page.goto('/home?device='+id);
    await expect(page.getByTestId('panel-power')).toHaveText('开启');
    test.info().annotations.push({type:'A28',description:'presence=true, 175 lx, 150→200 lx, power=false→true'});
  } finally {
    await change(true);
    await write('/settings/strategy',{expectedVersion:(await read('/settings/strategy')).version,values:original.values},'put');
    await inject('presence',true,0);
    await inject('illuminance',175,0);
    await change(initial.paused);
  }
});
