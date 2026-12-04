const {chromium,expect}=require('@playwright/test');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const page=await browser.newPage({viewport:{width:1800,height:1000}}),errors=[],requests=[];
 page.on('pageerror',e=>errors.push(e.message));let missing=false,estimated=false;
 await page.route('**/api/**',async route=>{
  const u=new URL(route.request().url()),p=u.pathname;let d={};
  if(p.endsWith('/profiles'))d={profiles:[{id:'test',account:'Demo',country:'UK',currency:'GBP',timezone:'Europe/London',account_type:'seller'}]};
  else if(p.endsWith('/workspace')||p.endsWith('/workspace-overview')){
   requests.push(u);d={rows:[],total:0,currency:'GBP',currencies:['GBP'],metrics_ready:true,coverage:{complete:true},summary:{cost:2582.57,acos:22.25,sales:11606.54,purchases:1531,impressions:1024934,clicks:8999},tacos:{GBP:{estimated,value:missing?null:12.91,scope:u.searchParams.has('tacos_asin')?'ASIN B0TEST0003':'店铺整体',cost:2582.57,total_sales:20000,complete:!missing,reason:missing?'订单历史尚未覆盖所选日期':''}},trend:[]};
  }else if(p.endsWith('/jobs'))d=[];
  else if(p.endsWith('/campaign-refresh'))d={status:'succeeded'};
  await route.fulfill({json:d});
 });
 const url='http://127.0.0.1:5174/tests/adsTacos.html';
 await page.goto(url);const card=page.getByTestId('tacos-kpi');await expect(card).toContainText('12.91%');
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
 await page.goto(url+'?context');await expect(page.locator('.kpis>div')).toHaveCount(6);await expect(card).toHaveCount(0);
 if(errors.length)throw Error(errors.join('\n'));
 console.log('PASS: seven cards, tooltip, desktop/narrow layouts, ASIN scope, missing data, child page unchanged');
 }finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
