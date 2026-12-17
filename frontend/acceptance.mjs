// Run on a dedicated, freshly prepared full demo. Only synthetic data.
import { chromium, expect } from '@playwright/test';
import { readFileSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import assert from 'node:assert/strict';

if(!process.argv[2] || process.argv[3]!=='--synthetic-only') throw Error('Explicit isolated full demo required. This changes devices and history.');
const env = Object.fromEntries(readFileSync('../'+(process.argv[2]||'.env.demo'),'utf8')
  .split(/\r?\n/).filter(x=>x && !x.startsWith('#')).map(x=>[x.slice(0,x.indexOf('=')),x.slice(x.indexOf('=')+1)]));
assert(env.APP_ENV==='development' && env.DEMO_MODE==='true' && env.MYSQL_DATABASE.endsWith('_demo')
  && env.COMPOSE_PROJECT_NAME.endsWith('-demo') && env.APP_ORIGIN==='http://localhost:'+env.HTTP_PORT);
const browser=await chromium.launch({channel:'chrome',executablePath:process.env.CHROME_FOR_TESTING});
const viewport={width:1366,height:768};
const results={viewport, os:os.version(), cpu:os.cpus()[0].model, threads:os.cpus().length,
  memoryGiB:os.totalmem()/2**30, chrome:browser.version(), start:new Date(), controls:[], cold:[], capabilities:[]};
const save=()=>writeFileSync('../docs/test-reports/evidence/s8-performance'+(process.env.CHROME_FOR_TESTING?'-stable':'')+'.json', JSON.stringify(results,null,2)+'\n');
try {
  const ctx=await browser.newContext({baseURL:env.APP_ORIGIN,viewport});
  const api=ctx.request;
  const session=await api.post('/api/auth/login',{headers:{Origin:env.APP_ORIGIN},data:{
    username:env.BOOTSTRAP_ADMIN_USERNAME,password:env.BOOTSTRAP_ADMIN_PASSWORD}});
  assert(session.ok());
  const headers={Origin:env.APP_ORIGIN,'X-CSRF-Token':(await session.json()).csrfToken};
  const get=async path=>{const r=await api.get('/api'+path);assert(r.ok(),path);return r.json()};
  const initial=await get('/floorplans/home'), {id,version,updatedAt,...doc}=initial;
  assert.equal(doc.objects.length,8);
  assert.deepEqual(doc.objects.map(o=>o.name),['客厅灯','客厅空调','窗帘','沙发','室温','湿度','光照','人体']);
  const devices=(await get('/devices')).items;
  const light=devices.find(d=>d.name==='客厅灯');
  const sofa=doc.objects.find(o=>o.name==='沙发');
  const added=Array.from({length:42},(_,i)=>({...sofa,id:crypto.randomUUID(),name:'座'+(i+1),
    widthCm:26,depthCm:22,xCm:50+(i%7)*115,yCm:35+Math.floor(i/7)*100}));
  const write=async (v,d)=>{
    const r=await api.put('/api/floorplans/home',{headers,data:{expectedVersion:v,document:d}});
    assert.equal(r.status(),200);
  };
  await write(version,{...doc,objects:[...doc.objects,...added]});
  const page=await ctx.newPage(),cdp=await ctx.newCDPSession(page);
  const byId=name=>page.getByTestId(name);
  const btn=name=>page.getByRole('button',{name,exact:true});
  const home='/home?device='+light.id;
  await page.addInitScript(()=>{
    const t=id=>document.querySelector('[data-testid="'+id+'"]')?.textContent;
    const ready=()=>{
      if(t('connection')==='实时连接' && t('save-status')==='已保存' && document.querySelectorAll('[data-object-id]').length===50
        && t('panel-confirmed')?.includes('亮度') && document.querySelector('#panel .capability button:enabled')
        && [...document.querySelectorAll('[data-testid$="-confirmed"]')].length>=3)
        requestAnimationFrame(()=>{window.homeMs=performance.now()});
      else requestAnimationFrame(ready);
    };
    requestAnimationFrame(ready);
  });
  for(let i=0;i<5;i++){
    await page.goto('about:blank');
    await cdp.send('Network.clearBrowserCache');
    await page.goto(home);
    await page.waitForFunction(()=>window.homeMs);
    results.cold.push(await page.evaluate(()=>window.homeMs));
    save();
  }
  for(let i=0;i<50;i++){
    const target=await byId('panel-power').innerText()==='开启'?'关闭':'开启';
    const click=btn('开关：'+target);
    await click.evaluate((b,value)=>{
      window.elapsed=null;
      b.addEventListener('click',()=>{
        const start=performance.now();
        const tick=()=>{
          if(['panel','floor','list'].every(k=>document.querySelector('[data-testid="'+k+'-power"]')?.textContent===value)
              && !document.querySelector('[data-testid="pending-power"]'))window.elapsed=performance.now()-start;
          else requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
      },{once:true,capture:true});
    },target);
    const accepted=page.waitForResponse(r=>r.url().endsWith('/commands')&&r.request().method()==='POST');
    await click.click();
    const response=await accepted;
    assert.equal(response.status(),202);
    await page.waitForFunction(()=>window.elapsed!==null);
    const elapsed=await page.evaluate(()=>window.elapsed);
    const cmd=await get('/commands/'+(await response.json()).requestId);
    results.controls.push({target,ms:elapsed,requestId:cmd.requestId,status:cmd.status,attempts:cmd.attempts});
    save();
    assert.equal(cmd.status,'success');
  }
  const canvas=byId('editor-canvas');
  await canvas.scrollIntoViewIfNeeded();
  const object=page.locator('[data-object-id="'+added[0].id+'"]');
  const {x,y}=await object.evaluate(el=>{const p=new DOMPoint().matrixTransform(el.getScreenCTM());return {x:p.x,y:p.y}});
  await page.mouse.move(x,y);await page.mouse.down();
  await object.evaluate(el=>{
    const frames=[],moves=[],changes=[];
    let start,last;
    window.stats={frames,moves,changes};
    document.addEventListener('pointermove',e=>{if(e.buttons===1&&start)moves.push(performance.now()-start)});
    const tick=now=>{
      start??=now;
      const ms=now-start;
      if(ms>=10000){window.stats.done=true;return}
      frames.push(ms);
      const pos=el.getAttribute('transform');
      if(pos!==last)changes.push(ms);
      last=pos;
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
  const begin=performance.now();
  while(performance.now()-begin<10300){
    const dt=(performance.now()-begin)/1000;
    await page.mouse.move(x+175+155*Math.sin(5*dt),y+110+98*Math.cos(6*dt));
  }
  await page.waitForFunction(()=>window.stats.done);
  await page.mouse.up();
  await expect(byId('save-status')).toHaveText('已保存');
  results.drag=await page.evaluate(()=>window.stats);
  for(const field of ['frames','moves','changes']){
    results[field+'PerSecond']=Array.from({length:10},(_,i)=>results.drag[field].filter(t=>Math.floor(t/1000)===i).length);
  }
  save();
  const after=await get('/floorplans/home');
  assert.equal(after.objects.length,50);
  assert.equal(after.version,version+2);
  const moved=after.objects.find(o=>o.id===added[0].id);
  assert(moved.xCm!==added[0].xCm || moved.yCm!==added[0].yCm);
  await write(after.version,doc);
  console.log(results.cold,Math.max(...results.controls.map(c=>c.ms)),results.framesPerSecond,results.changesPerSecond);
  for(const [name,entries] of Object.entries({'客厅灯':{power:true,brightness:53,color_temp:3700},
    '客厅空调':{power:true,mode:'heat',target_temp:23,fan_speed:'high'},'窗帘':{position:47}})){
    const device=devices.find(d=>d.name===name);
    await page.goto('/home?device='+device.id);
    await expect(byId('connection')).toHaveText('实时连接');
    const type=(await get('/device-types?pageSize=100')).items.find(t=>t.id===device.deviceTypeId);
    for(const [key,input] of Object.entries(entries)){
      const cap=type.capabilities.find(c=>c.key===key);
      const before=(await get('/devices/'+device.id)).state[key];
      const value=key==='power'?!before:input;
      const label=cap.label;
      if(key!=='power'){
        const field=page.getByLabel(label+'目标',{exact:true});
        if(cap.options)await field.selectOption(value);
        else await field.fill(String(value));
      }
      const accepted=page.waitForResponse(r=>r.url().endsWith('/commands')&&r.request().method()==='POST');
      await btn(key==='power'?'开关：'+(value?'开启':'关闭'):'设置'+label).click();
      const cmd=await (await accepted).json();
      await expect.poll(async()=>(await get('/commands/'+cmd.requestId)).status).toBe('success');
      const shown=label+'：'+(key==='power'?(value?'开启':'关闭'):value)+(cap.unit||'');
      for(const area of ['floor','list','panel'])await expect(byId(area+'-confirmed').locator('[data-capability="'+key+'"]')).toHaveText(shown);
      results.capabilities.push({name,key,before,value,shown,requestId:cmd.requestId});save();
    }
  }
  results.finished=new Date();
  save();
  assert(Math.max(...results.cold)<=3000 && results.controls.every(c=>c.ms<=1000) && Math.min(...results.framesPerSecond)>=30);
} finally {await browser.close()}
