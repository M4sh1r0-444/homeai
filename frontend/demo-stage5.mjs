// Explicit local synthetic demonstration, authorized by the stage5 task.
import {readFileSync,writeFileSync} from 'node:fs';
import {chromium,expect} from '@playwright/test';
const env=Object.fromEntries(readFileSync('../.env','utf8').split(/\r?\n/).filter(l=>l&&!l.startsWith('#')).map(l=>{const i=l.indexOf('=');return[l.slice(0,i),l.slice(i+1)];}));
if(env.DEMO_MODE!=='true'||env.APP_ENV==='production'||env.APP_ORIGIN!=='http://localhost:8080')throw new Error('Requires the explicit local synthetic demo target.');
const browser=await chromium.launch({channel:'chrome',headless:true});
const page=await browser.newPage({viewport:{width:1366,height:768}});
const evidence={kind:'local_application_synthetic_demo',origin:env.APP_ORIGIN,browserVersion:browser.version(),scenes:[]};
try{
  await page.goto(env.APP_ORIGIN+'/home');
  await page.getByLabel('账号',{exact:true}).fill(env.BOOTSTRAP_ADMIN_USERNAME);
  await page.getByLabel('密码',{exact:true}).fill(env.BOOTSTRAP_ADMIN_PASSWORD);
  await page.getByRole('button',{name:'登录',exact:true}).click();
  await expect(page.getByTestId('connection')).toHaveText('实时连接');
  const me=await(await page.request.get(env.APP_ORIGIN+'/api/auth/me')).json();
  const headers={Origin:env.APP_ORIGIN,'X-CSRF-Token':me.csrfToken};
  async function write(path,data,method='post'){const r=await page.request[method](env.APP_ORIGIN+'/api'+path,{headers,data});if(!r.ok())throw new Error('Demo request failed: '+path+' '+r.status());return r.json();}
  const all=await(await page.request.get(env.APP_ORIGIN+'/api/devices?pageSize=100&q='+encodeURIComponent('第五阶段演示'))).json();
  const light=all.items.find(d=>d.name.includes('吸顶灯')),curtain=all.items.find(d=>d.name.includes('窗帘'));
  for(const d of all.items)if(d.state.power!==undefined||d.state.position!==undefined)await write('/devices/'+d.id+'/resume-auto',{requestId:crypto.randomUUID()});
  let s=await(await page.request.get(env.APP_ORIGIN+'/api/simulator')).json();
  await write('/simulator',{expectedVersion:s.version,paused:true,speed:60,seed:s.seed},'put');
  s=await(await page.request.get(env.APP_ORIGIN+'/api/simulator')).json();
  await write('/simulator/profile',{expectedVersion:s.version,profile:'hot_humid',seed:42,simulationTime:'2026-07-01T06:00:00Z'});
  s=await(await page.request.get(env.APP_ORIGIN+'/api/simulator')).json();
  await write('/simulator',{expectedVersion:s.version,paused:false,speed:60,seed:s.seed},'put');
  await page.getByRole('link',{name:'环境与温控',exact:true}).click();
  await expect(page.getByTestId('env-temperature')).toContainText('有效');
  await page.screenshot({path:'../docs/test-reports/evidence/stage5-demo-environment.png'});
  await write('/simulator/rooms/'+light.roomId+'/reading',{metric:'presence',value:false,valid:true,durationSeconds:60});
  await page.getByRole('link',{name:'场景与执行',exact:true}).click();
  async function run(name){
    const old=await page.getByTestId('execution-id').count()?await page.getByTestId('execution-id').textContent():'';
    await page.getByRole('button',{name:'执行'+name,exact:true}).click();
    await expect(page.getByTestId('execution-id')).not.toHaveText(old);
    const id=await page.getByTestId('execution-id').textContent();
    await expect(page.getByTestId('execution-status')).toHaveText('成功',{timeout:15000});
    const detail=await(await page.request.get(env.APP_ORIGIN+'/api/scene-executions/'+id)).json();
    evidence.scenes.push({name,execution:detail});
    await page.getByRole('heading',{name:'执行记录与逐动作进度',exact:true}).scrollIntoViewIfNeeded();
    await page.screenshot({path:'../docs/test-reports/evidence/stage5-demo-'+(name==='回家'?'home':name==='离家'?'away':name==='睡眠'?'sleep':'movie')+'.png'});
  }
  for(const name of ['回家','睡眠','离家'])await run(name);
  const existing=await(await page.request.get(env.APP_ORIGIN+'/api/scenes?pageSize=100')).json();
  if(!existing.items.some(s=>s.name==='观影模式')){
    await page.getByRole('button',{name:'新增场景',exact:true}).click();
    await page.getByLabel('场景名称',{exact:true}).fill('观影模式');
    for(const [i,device,cap,value] of [[1,light,'brightness','20'],[2,light,'power','true'],[3,curtain,'position','0']]){
      await page.getByRole('button',{name:'添加动作',exact:true}).click();
      await page.getByLabel('动作设备'+i,{exact:true}).selectOption(device.id);
      await page.getByLabel('动作能力'+i,{exact:true}).selectOption(cap);
      if(cap==='power')await page.getByLabel('动作值'+i,{exact:true}).selectOption(value);else await page.getByLabel('动作值'+i,{exact:true}).fill(value);
    }
    await page.getByRole('button',{name:'保存场景',exact:true}).click();
  }
  await run('观影模式');
  evidence.finalDevices=[light,curtain].map(d=>d.id);
  evidence.confirmed=[];
  for(const d of evidence.finalDevices)evidence.confirmed.push(await(await page.request.get(env.APP_ORIGIN+'/api/devices/'+d)).json());
  expect(evidence.confirmed[0].state.brightness).toBe(20);
  expect(evidence.confirmed[0].state.power).toBe(true);
  expect(evidence.confirmed[1].state.position).toBe(0);
  s=await(await page.request.get(env.APP_ORIGIN+'/api/simulator')).json();
  await write('/simulator',{expectedVersion:s.version,paused:true,speed:s.speed,seed:s.seed},'put');
  evidence.simulatorPausedAtEnd=true;
  writeFileSync('../docs/test-reports/evidence/stage5-demo.json',JSON.stringify(evidence,null,2));
  process.stdout.write(JSON.stringify({scenes:evidence.scenes.map(s=>({name:s.name,status:s.execution.status,summary:s.execution.summary})),movieBrightness:evidence.confirmed[0].state.brightness,movieCurtainPosition:evidence.confirmed[1].state.position})+'\n');
}finally{await browser.close();}
