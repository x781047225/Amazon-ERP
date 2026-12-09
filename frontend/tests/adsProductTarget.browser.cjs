const {chromium,expect}=require('@playwright/test');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const context=await browser.newContext({viewport:{width:1450,height:900}}),page=await context.newPage(),errors=[],images=[],writes=[];let country='UK',columns=['bid','cost'];
 page.on('pageerror',e=>errors.push(e.message));page.setDefaultTimeout(10000);
 const image='data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80"><rect x="5" y="5" width="70" height="70" rx="5" fill="#227660"/></svg>');
 await context.route('https://www.amazon.*/dp/*',r=>r.fulfill({contentType:'text/html',body:'<p>Mock product page</p>'}));
 await page.route('**/api/**',async route=>{
  const req=route.request(),url=new URL(req.url()),p=url.pathname,b=req.postDataJSON();let d={};if(req.method()!=='GET')writes.push(p);
  if(p.endsWith('/profiles'))d={profiles:[{id:'test',account:'Demo',country,currency:country==='UK'?'GBP':'EUR',timezone:'Europe/London'}]};
  else if(p.endsWith('/workspace')||p.endsWith('/workspace-overview'))d={rows:[{id:'a',name:'B0DEMO9001',asin:'B0DEMO9001'},{id:'category',name:'3229445031'},{id:'missing',name:'B0DEMO9002',asin:'B0DEMO9002'}].map(r=>({...r,key:r.id,kind:'target',profile_id:'test',country,campaign_id:'c1',adgroup_id:'g1',state:'ENABLED',match_type:'MANUAL',bid:.3})),total:3,currency:'GBP',campaign_targeting:'MANUAL',metrics_ready:true};
  else if(p.endsWith('/column-preferences')){if(req.method()==='POST')columns=b.columns;d={target:columns}}
  else if(p.endsWith('/jobs'))d=[];
  else if(p.endsWith('/campaign-refresh'))d={status:'succeeded'};
  else if(p.endsWith('/target-suggestions/ensure'))d={queued:0};
  else if(p.endsWith('/term-translations')||p.endsWith('/column-preferences'))d={rows:(b.terms||[]).map(text=>({text,status:'ready',translation:''}))};
  else if(p.endsWith('/product-image')){images.push(Object.fromEntries(url.searchParams));d={image:url.searchParams.get('asin')==='B0DEMO9001'?image:null}};
  await route.fulfill({json:d});
 });
 for(const [market,domain,root] of [['UK','co.uk',false],['DE','de',false],['UK','co.uk',true]]){
  country=market;columns=['bid','cost'];
  await page.goto(`http://127.0.0.1:5174/tests/adsProductTarget.html?country=${market}${root?'&root=1':''}`);
  await page.locator('.ads-sections label.el-radio-button').filter({hasText:root?'商品投放':'投放',hasNotText:'否定'}).filter({hasText:root?/^商品投放$/:/^投放$/}).click();
  const table=page.locator('.ads-table'),row=table.locator('.el-table__row').filter({hasText:'B0DEMO9001'}),link=row.getByRole('link',{name:'B0DEMO9001',exact:true});
  await expect(table.locator('th').filter({hasText:'商品图片'})).toHaveCount(0);
  await page.getByRole('button',{name:'自定义列',exact:true}).click();
  const picker=page.getByRole('dialog',{name:'投放 · 自定义列'});
  await picker.getByPlaceholder('搜索列名称').fill('商品图片');
  await picker.locator('label.el-checkbox').filter({hasText:'商品图片'}).click();
  await picker.getByRole('button',{name:'上移 image',exact:true}).click();
  await picker.getByRole('button',{name:'上移 image',exact:true}).click();
  await picker.getByRole('button',{name:'保存列设置',exact:true}).click();
  expect(columns).toEqual(['image','bid','cost']);
  await expect(table.locator('th').filter({hasText:'商品图片'})).toHaveCount(1);
  await page.reload();
  await page.locator('.ads-sections label.el-radio-button').filter({hasText:root?/^商品投放$/:/^投放$/}).click();
  await expect(table.locator('th').filter({hasText:'商品图片'})).toHaveCount(1);
  await expect(row.locator('img[alt="B0DEMO9001"]')).toBeVisible();await expect(link).toHaveAttribute('href',`https://www.amazon.${domain}/dp/B0DEMO9001`);await expect(link).toHaveAttribute('target','_blank');
  const popupPromise=page.waitForEvent('popup');await link.click();const popup=await popupPromise;await popup.waitForLoadState();expect(popup.url()).toBe(`https://www.amazon.${domain}/dp/B0DEMO9001`);await popup.close();
  const category=table.locator('.el-table__row').filter({hasText:'3229445031'});await expect(category.locator('a')).toHaveCount(0);await expect(category.locator('img')).toHaveCount(0);
  await expect(table.locator('.el-table__row').filter({hasText:'B0DEMO9002'}).getByText('暂无图片',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'自定义列',exact:true}).click();
  await picker.locator('label.el-checkbox').filter({hasText:'商品图片'}).click();
  await picker.getByRole('button',{name:'保存列设置',exact:true}).click();
  await expect(table.locator('th').filter({hasText:'商品图片'})).toHaveCount(0);
  await page.getByRole('button',{name:'自定义列',exact:true}).click();
  await picker.getByRole('button',{name:'恢复默认列',exact:true}).click();
  await expect(picker.getByRole('checkbox',{name:'商品图片',exact:true})).toBeChecked();
  await picker.getByRole('button',{name:'保存列设置',exact:true}).click();
  await expect(table.locator('th').filter({hasText:'商品图片'})).toHaveCount(1);
  if(!root&&market==='UK')await page.screenshot({path:'docs/qa/ads-product-target-images.png',animations:'disabled'});
 }
 expect(images.every(r=>r.profile_id==='test'&&['B0DEMO9001','B0DEMO9002'].includes(r.asin))).toBe(true);
 expect(writes.every(p=>p.endsWith('/campaign-refresh')||p.endsWith('/target-suggestions/ensure')||p.endsWith('/term-translations')||p.endsWith('/column-preferences'))).toBe(true);
 expect(errors).toEqual([]);console.log('PASS product image column selection, ordering, persistence, hiding and restore defaults, nested/root product views, UK/DE links open new tab, category IDs stay text, missing-image placeholder; mocked APIs only.');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
