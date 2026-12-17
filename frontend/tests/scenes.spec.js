import {test,expect} from '@playwright/test';
import {login,headersFor} from './helpers';

async function setup(page){
  await login(page);
  const headers=await headersFor(page),devices=await(await page.request.get('/api/devices?pageSize=100&q='+encodeURIComponent('第五阶段演示'))).json();
  const light=devices.items.find(d=>d.name.includes('吸顶灯')),curtain=devices.items.find(d=>d.name.includes('窗帘'));
  for(const d of devices.items)if(d.state.power!==undefined||d.state.position!==undefined)expect((await page.request.post('/api/devices/'+d.id+'/resume-auto',{headers,data:{requestId:crypto.randomUUID()}})).status()).toBe(200);
  let sim=await(await page.request.get('/api/simulator')).json();
  await page.request.put('/api/simulator',{headers,data:{expectedVersion:sim.version,paused:true,speed:60,seed:sim.seed}});
  sim=await(await page.request.get('/api/simulator')).json();
  expect((await page.request.post('/api/simulator/profile',{headers,data:{expectedVersion:sim.version,profile:'hot_humid',seed:42,simulationTime:'2026-07-01T06:00:00Z'}})).status()).toBe(200);
  sim=await(await page.request.get('/api/simulator')).json();
  await page.request.put('/api/simulator',{headers,data:{expectedVersion:sim.version,paused:false,speed:60,seed:sim.seed}});
  await page.getByRole('link',{name:'场景与执行',exact:true}).click();
  await expect(page.getByRole('heading',{name:'配置化场景',exact:true})).toBeVisible();
  return {headers,light,curtain,roomId:light.roomId};
}

test('三个场景、离家阻止、界面新增观影模式、离页恢复与取消',async({page,browser},info)=>{
  info.annotations.push({type:'browserVersion',description:browser.version()});
  const {headers,light,roomId}=await setup(page);
  async function run(name){const previous=await page.getByTestId('execution-id').count()?await page.getByTestId('execution-id').textContent():'';await page.getByRole('button',{name:'执行'+name,exact:true}).click();await expect(page.getByTestId('execution-id')).not.toHaveText(previous);return page.getByTestId('execution-id').textContent();}
  const inject=async(value,valid=true)=>expect((await page.request.post(`/api/simulator/rooms/${roomId}/reading`,{headers,data:{metric:'presence',value,valid,durationSeconds:60}})).status()).toBe(200);
  await inject(true);
  await page.getByRole('button',{name:'执行离家',exact:true}).click();
  await expect(page.getByRole('alert')).toContainText('away_someone_home');
  await inject(false,false);
  await page.getByRole('button',{name:'执行离家',exact:true}).click();
  await expect(page.getByRole('alert')).toContainText('away_presence_unknown');
  await inject(false);
  for(const name of ['回家','睡眠','离家']){
    await run(name);
    await expect(page.getByTestId('execution-status')).toHaveText('成功',{timeout:10000});
  }
  await page.getByRole('button',{name:'新增场景',exact:true}).click();
  const name='观影模式·'+info.project.name+'·'+Date.now();
  await page.getByLabel('场景名称',{exact:true}).fill(name);
  await page.getByRole('button',{name:'添加动作',exact:true}).click();
  await page.getByLabel('动作设备1',{exact:true}).selectOption(light.id);
  await page.getByLabel('动作能力1',{exact:true}).selectOption('brightness');
  await page.getByLabel('动作值1',{exact:true}).fill('20');
  await page.getByLabel('延时真实秒1',{exact:true}).fill('3');
  await page.getByRole('button',{name:'保存场景',exact:true}).click();
  await expect(page.getByRole('button',{name:'执行'+name,exact:true})).toBeVisible();
  const execution=await run(name);
  await page.getByRole('link',{name:'环境与温控',exact:true}).click();
  await expect.poll(async()=>{const e=await(await page.request.get('/api/scene-executions/'+execution)).json();return e.status;},{intervals:[200],timeout:5000}).toBe('success');
  expect((await(await page.request.get('/api/devices/'+light.id)).json()).state.brightness).toBe(20);
  await page.getByRole('link',{name:'场景与执行',exact:true}).click();
  await page.getByLabel('执行记录',{exact:true}).selectOption(execution);
  await expect(page.getByTestId('execution-status')).toHaveText('成功');
  await page.getByRole('heading',{name:'执行记录与逐动作进度',exact:true}).scrollIntoViewIfNeeded();
  await page.screenshot({path:`../docs/test-reports/evidence/${process.env.E2E_EVIDENCE_PREFIX||''}t12-${info.project.name}.png`});
  await page.getByRole('button',{name:'编辑'+name,exact:true}).click();
  await page.getByLabel('延时真实秒1',{exact:true}).fill('30');
  await page.getByRole('button',{name:'保存场景',exact:true}).click();
  await run(name);
  await page.getByRole('button',{name:'取消未发送动作',exact:true}).click();
  await expect(page.getByTestId('execution-status')).toHaveText('已取消');
  await page.getByRole('button',{name:'删除'+name,exact:true}).click();
  const s=await(await page.request.get('/api/simulator')).json();
  await page.request.put('/api/simulator',{headers,data:{expectedVersion:s.version,paused:true,speed:s.speed,seed:s.seed}});
});
