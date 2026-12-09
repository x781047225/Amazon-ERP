const {chromium,expect}=require('@playwright/test');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const page=await browser.newPage({viewport:{width:1600,height:1100}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.clock.install({time:new Date('2026-12-03T01:30:00+08:00')});
 let clock=new Date('2026-12-02T17:30:00Z'),requests=[];
 await page.route('**/api/**',async route=>{
  const u=new URL(route.request().url());if(!u.pathname.endsWith('/dashboard/financials'))throw Error('Unexpected endpoint');
  const period=u.searchParams.get('period'),today=period==='today',yesterday=period==='yesterday',market=u.searchParams.get('marketplace');
  const zones={UK:'Europe/London',DE:'Europe/Berlin',AE:'Asia/Dubai'};
  const windows=Object.entries(zones).filter(([m])=>!market||m===market).map(([marketplace,timezone])=>({marketplace,timezone,date:new Intl.DateTimeFormat('en-CA',{timeZone:timezone}).format(clock)}));
  const next=windows.every(w=>w.date==='2026-12-03');
  if(yesterday)for(const w of windows){const d=new Date(w.date+'T00:00:00Z');d.setUTCDate(d.getUTCDate()-1);w.date=d.toISOString().slice(0,10)}
  const dates=windows.map(w=>w.date).sort();
  if(today||yesterday)requests.push({market,dates,period});
  await route.fulfill({json:{start:today||yesterday?dates[0]:'2026-12-02',end:today||yesterday?dates.at(-1):'2026-12-02',period:today?'today':yesterday?'yesterday':'range',date_timezone:'market_local',date_windows:today||yesterday?windows:[],summary:{orders:302,units:yesterday?(next?430:250):market?(next?7:430):1155,sales:market?'3197.75':'8541.43',estimated_profit:'20.00',estimated_margin:'20.00',settlement_profit:'10.00',settlement_margin:'10.00',gross_profit:'8.00',gross_margin:'8.00',unknown_estimates:0,unknown_sales:0,unknown_refunds:0,estimated_costs:0,estimated_sales:4},composition:{income:{total:'0',rows:[]},expense:{total:'0',rows:[]}},composition_unknown:0,excluded_transfers:0}});
 });
 await page.goto('http://127.0.0.1:5174/tests/dashboardToday.html');
 const card=page.locator('.financial-card').first(),history=page.locator('.financial-card').nth(1);
 await expect(history.locator('.primary-metrics strong').first()).toHaveText('250件');
 await expect(history.locator('.range-caption')).toContainText('当地昨天 · 全部站点 · 2026-12-01');
 await expect(card.locator('.primary-metrics strong').first()).toHaveText('1,155件');
 await expect(card.locator('.range-caption')).toContainText('各站点当地今日 · 全部站点');
 await card.locator('.range-caption').hover();await expect(page.getByRole('tooltip').filter({hasText:'UK：2026-12-02'})).toBeVisible();
 await page.screenshot({path:'docs/qa/dashboard-today-market-all.png',fullPage:true,animations:'disabled'});
 await page.getByLabel('测试站点').selectOption('UK');
 await expect(card.locator('.primary-metrics strong').first()).toHaveText('430件');
 await expect(card.locator('.range-caption')).toContainText('2026-12-02 · UK 当地时间');
 await expect(history.locator('.range-caption')).toContainText('2026-12-01 · UK 当地时间');
 clock=new Date('2026-12-02T23:59:50Z');await page.clock.setSystemTime(clock);
 clock=new Date('2026-12-03T00:00:35Z');await page.clock.fastForward(45000);
 await expect(card.locator('.range-caption')).toContainText('2026-12-03 · UK 当地时间');
 await expect(card.locator('.primary-metrics strong').first()).toHaveText('7件');
 await expect(history.locator('.primary-metrics strong').first()).toHaveText('430件');
 await expect(history.locator('.range-caption')).toContainText('2026-12-02 · UK 当地时间');
 if(!requests.some(r=>r.market==='UK'&&r.period==='yesterday'&&r.dates[0]==='2026-12-02'))throw Error('Yesterday did not refresh after UK midnight');
 if(!requests.some(r=>r.market==='UK'&&r.dates[0]==='2026-12-03'))throw Error('Did not refresh after UK midnight');
 if(errors.length)throw Error(errors.join('\n'));
 console.log('PASS: today and yesterday show distinct marketplace dates and totals; both cards automatically refresh at UK midnight with separate caches; all-market and single-market captions verified. Mock APIs only.');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
