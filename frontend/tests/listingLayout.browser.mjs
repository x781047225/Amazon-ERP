import {createRequire} from 'node:module';
const require=createRequire(new URL('../package.json',import.meta.url)),{chromium,expect}=require('@playwright/test');
const browser=await chromium.launch({headless:true,executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'});
const page=await browser.newPage({viewport:{width:1700,height:900}}),errors=[],reads=[],writes=[],prefs={};page.on('pageerror',e=>errors.push(e.message));
page.setDefaultTimeout(10000);
const profiles=[{id:'fr',account:'DemoOther',country:'FR',currency:'EUR',timezone:'Europe/Paris'},{id:'uk',account:'Demo',country:'UK',currency:'GBP',timezone:'Europe/London'},{id:'de',account:'Demo',country:'DE',currency:'EUR',timezone:'Europe/Berlin'}];
const metric={impressions:100,clicks:10,cost:5,purchases:2,sales:20,acos:25,cpc:.5,ctr:10,roas:4};
const entity=(kind,pid='uk')=>({id:kind==='campaign'?'1':kind==='adgroup'?'3':'4',key:pid+':'+kind,kind,name:kind==='campaign'?(pid==='de'?'德国活动':'英国活动'):kind==='adgroup'?'测试广告组':'测试广告',campaign_id:'1',campaign_name:pid==='de'?'德国活动':'英国活动',adgroup_id:kind==='campaign'?'':'3',adgroup_name:'测试广告组',state:'ENABLED',profile_id:pid,country:pid==='de'?'DE':'UK',store:'Demo',currency:pid==='de'?'EUR':'GBP',budget:10,default_bid:.2,targeting_type:'MANUAL',bid:.3,metrics:metric,raw_fields:{'dynamicBidding.placementBidding':[{placement:'PLACEMENT_TOP',percentage:30}]},bidding_strategy:'MANUAL'});
let rowCount=8;
const longTitle='MORAINJAY Christmas Tableware Set for 16 Guests, Red Green Paper Dinnerware with Plates Cups Napkins Tablecloth Christmas Table Decorations and Party Supplies — 完整标题结尾';
const listing={id:1,sku:'YS-Xmas-TablewareSet-RedGreen-Long-SKU',asin:'B0DEMO9000',brand:'MORAINJAY',title:longTitle,fnsku:'X001TEST',store:'Demo',marketplace:'UK',statuses:['BUYABLE'],buyable:true,issue_count:2,local_product:{id:1,code:'LOCAL-001',name:'圣诞节纸质餐具套装'},pricing:{price:'12.99',sale_price:null,sale_status:'none',currency:'GBP',editable:true},inventory:{available:12,receiving:2,transfer:3,processing:1,shipped:6,synced_at:'2026-12-03T10:00:00Z',stale:true},sales:{timezone:'Europe/London',as_of:'2026-12-03T10:00:00Z',values:Object.fromEntries(['today','yesterday','7','14','30'].map(k=>[k,{units:12,complete:true}]))},arrivals:{status:'succeeded',values:{15:10,30:20,60:30},unknown:0,unverified:0,overdue:0,later:0,synced_at:'2026-12-03T10:00:00Z'},fees:{referral:{amount:'1.95',currency:'GBP',price:'12.99',at:'2026-12-03T10:00:00Z',source:'亚马逊费用估算'},fba:[{currency:'GBP',min:'3.22',max:'3.22',basis:'本地配送预估',measurements:[{'longest-side':'30.3','median-side':'22.6','shortest-side':'7.5','unit-of-dimension':'centimeters','item-package-weight':'419.98','unit-of-weight':'grams'}]}],sources:{fees:{at:'2026-12-03T10:00:00Z',stale:true}},storage_estimate:{amounts:[],complete:false,note:'同步每日库存及体积费率后计算'},aged_estimate:{amounts:[{currency:'GBP',amount:'0.00'}],complete:true,snapshot_date:'2026-12-03'},advertising:{currency:'GBP',values:Object.fromEntries(['yesterday','7','14','30'].map(k=>[k,{amount:'10.64',complete:true}])),note:'截至昨天的完整自然日，按广告账户时区。'}}};
await page.route('**/api/**',async route=>{
 const req=route.request(),url=new URL(req.url()),path=url.pathname,p=url.searchParams;let data={};reads.push({path,params:Object.fromEntries(p)});
 if(req.method()!=='GET'){
  const body=req.postDataJSON();writes.push({path,body});
  if(path==='/api/listings/ratings/read'){data={rows:[]}}else if(path==='/api/advertising/term-translations'){data={rows:body.terms.map(text=>({text,translation:'桌布',status:'ready'}))}}else if(path==='/api/advertising/column-preferences'){prefs[body.level]=body.columns;data={saved:true}}
  else if(path==='/api/advertising/edit/preview')data={id:'preview',changes:body.changes,before:{dailyBudget:10}};
  else if(path==='/api/advertising/target-suggestions/ensure')data={queued:0};else if(path==='/api/advertising/campaign-refresh')data={status:'succeeded',includes_adgroups:true};else throw Error('Unexpected mutation '+path);
 }else if(path==='/api/auth/me')data={id:1,username:'ads-test',is_admin:true,stores:['DemoOther','Demo'],default_store:'Demo',current_store:'DemoOther'};
 else if(path==='/api/listings/summary')data={scope:'filtered',total:105,sales:Object.fromEntries(['today','yesterday','7','14','30'].map(k=>[k,{value:1260,missing:0}])),inventory:Object.fromEntries(['available','receiving','transfer','processing','shipped','local'].map(k=>[k,{value:k==='local'?15:1260,missing:k==='available'?2:0}])),inventory_stale:2,advertising:[{currency:'GBP',values:Object.fromEntries(['yesterday','7','14','30'].map(k=>[k,{value:'1234.56',missing:0}]))},{currency:'EUR',values:Object.fromEntries(['yesterday','7','14','30'].map(k=>[k,{value:'321.00',missing:0}]))}],advertising_unavailable:0};
 else if(path==='/api/listings')data={listings:[listing,{...listing,id:2,sku:'SECOND-SKU',fees:{}}],total:2,sample_count:2,stores:['Demo'],markets:['UK','DE','FR'],product_types:[]};
 else if(/^\/api\/listings\/\d+\/logs$/.test(path))data={rows:[],total:0};
 else if(path==='/api/orders')data={orders:[],total:0,summary:{units:0,amounts:{},statuses:{}},sync_progress:null};
 else if(path==='/api/order-overview')data={amount:0,units:0,orders:0,currency:'EUR',fx:{}};
 else if(path==='/api/procurement/options')data={stores:['Demo'],countries:{UK:'英国',DE:'德国'},channels:{air:'空派'},warehouses:[],states:{},buyers:[]};
 else if(path.startsWith('/api/procurement/'))data={rows:[],total:0};
 else if(path==='/api/todos/summary')data={pending:0,review:0,unread:0,overdue:0};
 else if(path==='/api/options')data={stores:['DemoOther','Demo'],markets:['UK','DE'],statuses:[]};
 else if((path==='/api/fba/jobs'||path==='/api/sync/jobs'))data=[];
 else if(path==='/api/logistics/status')data={documents:[],settlements:[]};
 else if(path==='/api/fba/shipments')data={shipments:[],total:0,summary:{shipped:0,received:0,remaining:0,over_received:0,difference:0,unknown:0}};
 else if(path==='/api/shipping/options')data={stores:['Demo'],countries:{UK:'英国',DE:'德国'},channels:{sea:'海运'},warehouses:[],states:{}};
 else if(path==='/api/shipping')data={rows:[],total:0,counts:{}};
 else if(path==='/api/advertising/profiles')data={profiles};
 else if(path==='/api/advertising/column-preferences')data=prefs;
 else if(path==='/api/advertising/jobs')data=[];
 else if(path.startsWith('/api/advertising/workspace')){
  const level=p.get('level'),pid=p.get('profile_id')||(p.get('country')==='DE'?'de':'uk'),all=path.endsWith('overview')&&!p.get('country');
  const rows=all?[entity(level),entity(level,'de')]:[entity(level,pid)];
  if(!all){rows.splice(0,rows.length,...Array.from({length:rowCount},(_,i)=>({...entity(level,pid),id:String(i+1),key:pid+':'+i,name:level==='target'||level==='search'||level==='negative'?'table cover '+(i+1):'测试活动 '+(i+1),kind:level==='target'?'keyword':level==='negative'?'negative_keyword':level,asin:'B0TEST0003',sku:'YS-Tablecloth',product_name:'防水桌布',match_type:'EXACT',image:'data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 width=%2248%22 height=%2248%22%3E%3Crect x=%225%22 y=%225%22 width=%2238%22 height=%2238%22 fill=%22%23227766%22/%3E%3C/svg%3E'})))}
  const trend=[{date:'2026-11-18',...metric},{date:'2026-11-19',...metric,clicks:15}];
  data={rows,total:rows.length,summary:metric,trend,currency:pid==='de'?'EUR':'GBP',timezone:'Europe/London',coverage:{days:2,expected:2,complete:true,start:'2026-11-18',end:'2026-11-19'},metrics_ready:true,product_mapping_available:true,report_at:'2026-11-19T12:00:00Z',raw_columns:[],report_columns:[]};
  if(path.endsWith('overview'))Object.assign(data,{summary:null,trend:[],currencies:all?['EUR','GBP']:[data.currency],summaries:{[data.currency]:metric,...all?{EUR:metric}:{}},trends:{[data.currency]:trend,...all?{EUR:trend}:{}}});
 }
 await route.fulfill({json:data});
});
try{
 await page.addInitScript(()=>sessionStorage.setItem('erp:workspace-tabs:ads-test',JSON.stringify({tabs:[{key:'listing'}],active:'listing'})));
 await page.goto('http://127.0.0.1:5174');
 const table=page.locator('.listing-table:visible');await expect(table.locator('.el-table__row')).toHaveCount(2);
 const headers=()=>table.locator('.el-table__header th').allTextContents();
 const actions=table.locator('.listing-row-actions').first();
 await expect(actions.getByRole('button')).toHaveText(['计算','广告','操作']);
 await actions.getByRole('button',{name:'操作',exact:true}).click();
 const menu=page.getByRole('menu').filter({has:page.getByRole('menuitem',{name:'编辑',exact:true})});
 await expect(menu.getByRole('menuitem')).toHaveText(['编辑','关联','日志']);
 await page.screenshot({path:'docs/qa/listing-actions-dropdown.png'});
 await menu.getByRole('menuitem',{name:'日志',exact:true}).click();
 const logs=page.getByRole('dialog',{name:'Listing 日志 · '+listing.sku,exact:true});
 await expect(logs).toBeVisible();await expect(logs).toContainText('暂无操作日志');
 await logs.locator('.el-dialog__headerbtn').click();await expect(logs).toBeHidden();

 for(const text of ['ASIN','品牌','标题','销售佣金'])expect((await headers()).includes(text)).toBeTruthy();
 const titleCell=table.locator('.el-table__row').first().locator('.listing-compact-cell').filter({hasText:longTitle});
 expect(await titleCell.evaluate(el=>getComputedStyle(el).webkitLineClamp)).toBe('2');
 expect((await table.locator('.el-table__row').first().boundingBox()).height).toBeLessThanOrEqual(52);
 await titleCell.hover();await expect(page.locator('.listing-full-cell-tooltip:visible')).toContainText('完整标题结尾');
 await page.getByRole('button',{name:'自定义列',exact:true}).click();
 let dialog=page.getByRole('dialog',{name:'自定义列'});
 await dialog.locator('[data-column="brand"] .el-checkbox').click();
 await dialog.getByRole('button',{name:'上移标题',exact:true}).click();
 await dialog.getByRole('button',{name:'上移标题',exact:true}).click();
 await dialog.getByRole('button',{name:'上移标题',exact:true}).click();
 await dialog.getByRole('button',{name:'保存',exact:true}).click();
 expect((await headers()).includes('品牌')).toBeFalsy();expect((await headers()).indexOf('标题')).toBeLessThan((await headers()).indexOf('ASIN'));
 await page.reload();await expect(table.locator('.el-table__row')).toHaveCount(2);expect((await headers()).includes('品牌')).toBeFalsy();
 await page.getByRole('button',{name:'自定义列',exact:true}).click();dialog=page.getByRole('dialog',{name:'自定义列'});
 await dialog.getByRole('button',{name:'恢复默认',exact:true}).click();await dialog.getByRole('button',{name:'取消',exact:true}).click();expect((await headers()).includes('品牌')).toBeFalsy();
 await page.getByRole('button',{name:'自定义列',exact:true}).click();dialog=page.getByRole('dialog',{name:'自定义列'});
 for(const key of ['product','asin','brand','title','localName','status','store','pricing','salesToday','salesPeriods','inventory','arrivals','referralFee','fbaFees','storageFees','adsCost','actions']){
  const option=dialog.locator(`[data-column="${key}"]`),box=option.locator('input');const wanted=['product','arrivals','referralFee','fbaFees','storageFees','adsCost'].includes(key);if(await box.isChecked()!==wanted)await option.locator('.el-checkbox').click();
 }
 await dialog.getByRole('button',{name:'保存',exact:true}).click();
 const arrival=table.locator('.arrival-link').first();expect(await arrival.evaluate(e=>getComputedStyle(e).textAlign)).toBe('center');
 const fba=table.locator('.el-table__row').first().locator('.listing-compact-cell').filter({hasText:'本地配送预估'});
 expect(await fba.innerText()).not.toContain('本地配送预估');await fba.hover();await expect(page.locator('.listing-full-cell-tooltip:visible')).toContainText('本地配送预估');
 await page.mouse.move(1000,400);await expect(page.locator('.listing-full-cell-tooltip:visible')).toHaveCount(0);await page.screenshot({path:'docs/qa/listing-compact-fees.png'});

 // Long measurements and multiple fee-report records must not be clipped vertically.
 listing.fees.fba[0].measurements.push(...['1499.98','790.02','1.15',0].map(weight=>({'longest-side':'41.29','median-side':'23.7','shortest-side':'16','unit-of-dimension':'centimeters','item-volume':'0.7345','volume-units':'cubic_feet','item-package-weight':weight,'unit-of-weight':'grams'})));
 await page.reload();await expect(table.locator('.el-table__row')).toHaveCount(2);
 const fullFees=table.locator('.el-table__row').first().locator('.listing-compact-cell-expanded');
 for(const weight of ['420.0 g','1500.0 g','790.0 g','1.2 g','0.0 g'])await expect(fullFees).toContainText(weight);
 const checkMeasurements=async()=>{
  const bounds=await fullFees.locator("xpath=ancestor::td").boundingBox();
  for(const measurement of await fullFees.locator('.listing-fba-measurement').all()){
   const box=await measurement.boundingBox();expect(box.y).toBeGreaterThanOrEqual(bounds.y);expect(box.y+box.height).toBeLessThanOrEqual(bounds.y+bounds.height+1);
  }
  expect(await fullFees.evaluate(el=>el.scrollHeight<=el.clientHeight+1)).toBeTruthy();
 };
 await checkMeasurements();await page.setViewportSize({width:1100,height:850});await checkMeasurements();
 await fullFees.scrollIntoViewIfNeeded();await page.screenshot({path:'docs/qa/listing-fba-measurements.png'});
 await fullFees.hover();await expect(page.locator('.listing-full-cell-tooltip:visible')).toContainText('1500.0 g');
 await page.setViewportSize({width:1700,height:900});
 // Each page sends a country union to its API, then clears it back to all.
 const check=async(nav,label,path,key,option1,option2,auto=false)=>{
  await page.locator('.nav-item').filter({hasText:nav}).click();
  const select=page.getByRole('combobox',{name:label,exact:true}).last();await expect(select).toBeVisible();
  const searchFonts=await page.locator(':is(.filters,.ads-filters,.purchase-filters,.shipping-filters,.todo-filters) :is(.el-input__inner,.el-select__placeholder,.el-checkbox__label,.el-button):visible').evaluateAll(els=>els.map(el=>getComputedStyle(el).fontSize));expect(new Set(searchFonts)).toEqual(new Set(['12px']));
  await select.locator('xpath=ancestor::div[contains(@class,"el-select__wrapper")]').click();
  const options=page.locator('#'+await select.getAttribute('aria-controls'));
  for(const name of [option1,option2]){const option=options.getByRole('option',{name,exact:true});if(!(await option.getAttribute('class')).includes('is-selected'))await option.click();}
  await page.keyboard.press('Escape');
  if(!auto)await select.locator('xpath=ancestor::form').getByRole('button',{name:'查询',exact:true}).click();
  await expect.poll(()=>reads.filter(r=>r.path===path).at(-1)?.params[key]).toBe('UK,DE');
  const control=select.locator("xpath=ancestor::div[contains(concat(' ', normalize-space(@class), ' '), ' el-select ')][1]");await control.hover();await control.locator('.el-select__clear').click();
  if(!auto)await select.locator('xpath=ancestor::form').getByRole('button',{name:'查询',exact:true}).click();
  await expect.poll(()=>reads.filter(r=>r.path===path).at(-1)?.params[key]||'').toBe('');
 };
 await check('Listing','站点筛选','/api/listings','marketplace','英国 · UK','德国 · DE',true);
 await check('订单中心','国家筛选','/api/orders','marketplace','英国 · UK','德国 · DE');
 await check('FBA货件','货件站点','/api/fba/shipments','marketplace','UK','DE');
 await check('发货计划','国家筛选','/api/shipping','country','英国','德国');
 await check('采购管理','采购国家筛选','/api/procurement/plans','country','英国','德国',true);
 await check('广告活动','国家','/api/advertising/workspace-overview','country','英国 · UK','德国 · DE',true);
 if(errors.length)throw Error(errors.join('\n'));
 console.log('PASS: Listing independent columns, two-line rows, full hover details, column persistence/cancel/order, centered arrivals, six country multi-select filters and clear; APIs mocked.');
} catch(e){console.log('ERRORS',errors);console.log('READS',reads.slice(-12));await page.screenshot({path:'docs/qa/listing-layout-failure.png'});throw e}finally{await browser.close()}
