const {chromium,expect}=require('@playwright/test');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const page=await browser.newPage({viewport:{width:1800,height:1000},timezoneId:'Asia/Shanghai'}),errors=[],requests=[];
 await page.clock.setFixedTime(new Date('2026-12-04T17:00:00Z'));
 page.setDefaultTimeout(10000);page.on('pageerror',e=>errors.push(e.message));let missing=false,estimated=false;
 await page.route('**/api/**',async route=>{
  const u=new URL(route.request().url()),p=u.pathname;let d={};
  if(p.endsWith('/profiles'))d={profiles:[{id:'test',account:'Demo',country:'UK',currency:'GBP',timezone:'Europe/London',account_type:'seller'}]};
  else if(p.endsWith('/workspace')||p.endsWith('/workspace-overview')){
   requests.push(u);d={rows:[],total:0,currency:'GBP',currencies:['GBP'],metrics_ready:true,coverage:{complete:true},summary:{cost:2582.57,acos:22.25,sales:11606.54,purchases:1531,impressions:1024934,clicks:8999},tacos:{GBP:{estimated,asin:u.searchParams.get('tacos_asin'),value:missing?null:12.91,scope:(u.searchParams.get('adgroup_id')?'当前广告组':u.searchParams.get('campaign_id')?'当前广告活动':'店铺整体')+(u.searchParams.has('tacos_asin')?' · ASIN B0TEST0003':''),cost:2582.57,total_sales:20000,complete:!missing,reason:missing?'订单历史尚未覆盖所选日期':''}},trend:[]};
  }else if(p.endsWith('/jobs'))d=[];
  else if(p.endsWith('/campaign-refresh'))d={status:'succeeded'};
  await route.fulfill({json:d});
 });
 const url='http://127.0.0.1:5174/tests/adsTacos.html';
 await page.goto(url);const card=page.getByTestId('tacos-kpi');await expect(card).toContainText('12.91%');
 expect(requests.at(-1).searchParams.get('start')).toBe('2026-11-27');expect(requests.at(-1).searchParams.get('end')).toBe('2026-12-03');
 await expect(page.locator('.kpis>div')).toHaveCount(7);await expect(page.locator('.kpis>div').nth(2)).toContainText('TACOS');
 await card.hover();await expect(page.getByRole('tooltip').filter({hasText:'TACOS ='})).toContainText('包含自然订单');
 await page.mouse.move(0,0);await expect(page.getByRole('tooltip').filter({hasText:'TACOS ='})).toBeHidden();await page.screenshot({path:'docs/qa/ads-tacos-desktop.png',fullPage:true,animations:'disabled'});
 const bounds=await page.locator('.kpis>div').evaluateAll(nodes=>nodes.map(n=>{const b=n.getBoundingClientRect();return {x:b.x,y:b.y,right:b.right}}));
 if(new Set(bounds.map(b=>b.y)).size!==1)throw Error('desktop cards should be on one line');
 await page.setViewportSize({width:1000,height:1000});await expect(card).toBeVisible();
 const grid=page.locator('.kpis');if(await grid.evaluate(n=>n.scrollWidth>n.clientWidth))throw Error('KPI overflow');
 await page.screenshot({path:'docs/qa/ads-tacos-narrow.png',fullPage:true,animations:'disabled'});
 await page.goto(url+'?focused');await expect(card).toHaveAttribute('aria-label',/ASIN B0TEST0003/);
 if(requests.at(-1).searchParams.get('tacos_asin')!=='B0TEST0003')throw Error('ASIN scope not requested');
 estimated=true;await page.reload();await expect(card.locator('b')).toHaveText('12.91% 估算');await expect(card).toHaveAttribute('aria-label',/按当前商品售价估算/);
 missing=true;await page.reload();await expect(card.locator('b')).toHaveText('—');await expect(card).toHaveAttribute('aria-label',/订单历史尚未覆盖/);
 missing=false;estimated=false;
 for(const child of ['context','context&group','context&focused','context&group&focused']){
  await page.goto(url+'?'+child);await expect(page.locator('.kpis>div')).toHaveCount(7);
  await expect(card).toContainText('12.91%');
  for(const section of ['投放','广告组','广告']){
   console.log('Checking child section',child,section);
   await Promise.all([page.waitForResponse(r=>r.url().includes('/workspace?'),{timeout:5000}),page.locator('.ads-sections .el-radio-button').filter({hasText:new RegExp('^'+section+'$')}).click()]).catch(async e=>{console.log('Page errors',errors,'Requests',requests.map(u=>u.href),'Selected',await page.locator('.ads-sections').innerText());await page.screenshot({path:'docs/qa/ads-tacos-child-debug.png',fullPage:true});throw e});
   await expect(card).toContainText('12.91%');
   const request=requests.at(-1);
   if(request.searchParams.get('include_tacos')!=='true')throw Error('child TACOS not requested');
   if(child.includes('focused')){
    if(request.searchParams.get('tacos_asin')!=='B0TEST0003')throw Error('child ASIN scope lost');
    await expect(card).toContainText('ASIN B0TEST0003');
   }
   expect(request.searchParams.get('campaign_id')).toBe('c1');
   expect(request.searchParams.get('adgroup_id')||'').toBe(child.includes('group')?'g1':'');
   await expect(card).toContainText(child.includes('group')?'当前广告组':'当前广告活动');
  }
  await expect(card).toHaveAttribute('aria-label',/花费限定当前活动\/广告组/);
  await page.locator('.breadcrumb-campaign').click();
  const opened=await page.evaluate(()=>window.__openedAdsContext);
  if(opened.asin!==(child.includes('focused')?'B0TEST0003':''))throw Error('drill navigation lost ASIN');
 }
 await page.screenshot({path:'docs/qa/ads-tacos-child.png',fullPage:true,animations:'disabled'});
 missing=true;await page.reload();await expect(card.locator('b')).toHaveText('—');
 await expect(card).toHaveAttribute('aria-label',/订单历史尚未覆盖/);

 await page.getByPlaceholder('开始日期',{exact:true}).fill('2026-10-01');await page.getByPlaceholder('结束日期',{exact:true}).fill('2026-10-07');await page.getByPlaceholder('结束日期',{exact:true}).press('Enter');
 await expect.poll(()=>requests.at(-1).searchParams.get('start')).toBe('2026-10-01');await expect.poll(()=>requests.at(-1).searchParams.get('end')).toBe('2026-10-07');
 await page.clock.setFixedTime(new Date('2026-12-06T17:00:00Z'));await page.getByRole('button',{name:'查询',exact:true}).click();await expect(card).toBeVisible();
 expect(requests.at(-1).searchParams.get('start')).toBe('2026-10-01');expect(requests.at(-1).searchParams.get('end')).toBe('2026-10-07');
 if(errors.length)throw Error(errors.join('\n'));
 console.log('PASS: account-local default dates despite Beijing browser, custom dates preserved across day change; seven cards, tooltip, desktop/narrow layouts, ASIN scope, missing data, campaign/adgroup/ad/target child cards, preserved ASIN navigation and missing state');
 }finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
