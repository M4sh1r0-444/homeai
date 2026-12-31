import { test,expect } from '@playwright/test';
import { login } from './helpers';

test('侧栏仅保留页面导航，两个设备页面仍提供列表和控制面板',async({page})=>{
  await login(page);
  const sidebar=page.locator('aside');
  for(const name of ['空间与控制','设备与历史']){
    await sidebar.getByRole('link',{name,exact:true}).click();
    await expect(sidebar.locator('[aria-current=page]')).toHaveText(name);
    for(const title of ['设备列表','控制面板']){
      await expect(sidebar.getByRole('link',{name:title,exact:true})).toHaveCount(0);
      await expect(page.getByRole('heading',{name:title,exact:true})).toBeVisible();
    }
    await expect(page.locator('#devices').getByRole('button',{name:'选择设备'}).first()).toBeVisible();
    await expect(page.locator('#panel').getByTestId('panel-power')).toBeVisible();
  }
});
async function clearTarget(locator){await locator.scrollIntoViewIfNeeded();expect(await locator.evaluate(el=>{const r=el.getBoundingClientRect(),top=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return r.width>0&&r.height>0&&r.x>=0&&r.right<=innerWidth&&r.y>=0&&r.bottom<=innerHeight&&(el===top||el.contains(top));})).toBe(true);}

test('T10 桌面主要入口、关键控件无遮挡与历史三点击路径',async({page,browser},info)=>{
  await login(page);await expect(page.getByTestId('save-status')).toHaveText('已保存');
  for(const name of ['画墙','保存空间','撤销','放大','查看历史'])await clearTarget(page.getByRole('button',{name,exact:true}));
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  await page.getByRole('button',{name:'查看历史',exact:true}).click();await expect(page.getByRole('heading',{name:'状态历史',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'展开状态历史',exact:true}).click();
  await clearTarget(page.getByLabel('历史能力',{exact:true}));await clearTarget(page.getByRole('button',{name:'查询历史',exact:true}));
  await expect(page.getByRole('link',{name:'空间与控制',exact:true})).toBeInViewport();
  await page.screenshot({path:`../docs/test-reports/evidence/${process.env.E2E_EVIDENCE_PREFIX||'stage4'}-devices-viewport-${info.project.name}.png`});
  await page.getByRole('link',{name:'物品管理',exact:true}).click();await clearTarget(page.getByLabel('添加物品',{exact:true}));await page.getByRole('button',{name:'导入 / 导出',exact:true}).click();await clearTarget(page.getByRole('button',{name:'校验并预览',exact:true}));
  await page.getByRole('link',{name:'类型管理',exact:true}).click();await clearTarget(page.getByLabel('类型编码',{exact:true}));await clearTarget(page.getByRole('button',{name:'保存类型',exact:true}));
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  test.info().annotations.push({type:'browserVersion',description:browser.version()},{type:'clickPath',description:'已登录首页→查看历史=1次；→物品管理=1次；→类型管理=1次；类型库布放=1次（不含文字输入、风险确认）'});
});
