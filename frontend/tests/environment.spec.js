import {test,expect} from '@playwright/test';
import {login,headersFor} from './helpers';
import {formatValue} from '../src/formatValue';

test('读数最多两位小数，整数、空值、枚举与接近零的负数显示正确',()=>{
  expect([23.45678,65.125,1000,0,-0.002,null,'auto'].map(formatValue))
    .toEqual(['23.46','65.13','1000','0','0','—','auto']);
});

test('环境仿真、暂停、倍速、无效读数与恢复',async({page,browser},info)=>{
  info.annotations.push({type:'browserVersion',description:browser.version()});
  await login(page);
  await page.getByRole('link',{name:'环境与温控',exact:true}).click();
  await expect(page.getByRole('heading',{name:'环境与动态温控',exact:true})).toBeVisible();
  const headers=await headersFor(page),s=await(await page.request.get('/api/simulator')).json();
  expect((await page.request.put('/api/simulator',{headers,data:{expectedVersion:s.version,paused:true,speed:60,seed:s.seed}})).status()).toBe(200);
  await page.getByRole('button',{name:/仿真与读数注入/}).click();
  await expect(page.getByRole('button',{name:'高温高湿配置',exact:true})).toBeEnabled();
  await page.getByRole('button',{name:'高温高湿配置',exact:true}).click();
  await page.getByRole('button',{name:'继续仿真',exact:true}).click();
  await expect(page.getByTestId('env-temperature')).toContainText('有效');
  await page.getByLabel('仿真倍速',{exact:true}).selectOption('60');
  await page.getByLabel('注入指标',{exact:true}).selectOption('presence');
  await page.getByLabel('注入值',{exact:true}).selectOption('false');
  await page.getByLabel('有效读数',{exact:true}).uncheck();
  await page.getByRole('button',{name:'应用模拟读数',exact:true}).click();
  await expect(page.getByTestId('env-presence')).toContainText('无效');
  await page.getByRole('button',{name:'恢复该指标',exact:true}).click();
  await expect(page.getByTestId('env-presence')).toContainText('有效');
  await page.getByLabel('趋势指标',{exact:true}).selectOption('temperature');
  await expect(page.getByRole('img',{name:'环境真实历史曲线'})).toBeVisible({timeout:12000});
  const longDecimal=/\d+\.\d{3,}/;
  await expect(page.getByTestId('env-temperature').locator('strong')).toHaveText(/^-?\d+(\.\d{1,2})?\s*℃$/);
  await expect(page.getByTestId('env-humidity').locator('strong')).toHaveText(/^\d+(\.\d{1,2})?\s*%$/);
  const readings=page.locator('.automation-page details table tbody');
  await expect(readings).toContainText('℃');
  await expect(readings).not.toContainText(longDecimal);
  await expect(page.getByTestId('decision-explanation').locator('p').filter({hasText:longDecimal})).toHaveCount(0);
  await page.screenshot({path:`../docs/test-reports/evidence/${process.env.E2E_EVIDENCE_PREFIX||''}t11-${info.project.name}.png`,fullPage:true});
  await page.getByRole('button',{name:'暂停仿真',exact:true}).click();
  await expect(page.getByRole('button',{name:'继续仿真',exact:true})).toBeVisible();
  const stamp=await page.getByTestId('simulation-time').textContent();
  await page.waitForTimeout(1800);
  expect(await page.getByTestId('simulation-time').textContent()).toBe(stamp);
});
