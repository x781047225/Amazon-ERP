import {createRequire} from 'node:module';
const require=createRequire(new URL('../package.json',import.meta.url)),{chromium,expect}=require('@playwright/test');
const browser=await chromium.launch({headless:true,executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'});
const page=await browser.newPage({viewport:{width:1700,height:900}}),errors=[],reads=[],writes=[],prefs={};page.on('pageerror',e=>errors.push(e.message));
page.setDefaultTimeout(10000);
const profiles=[{id:'fr',account:'DemoOther',country:'FR',currency:'EUR',timezone:'Europe/Paris'},{id:'uk',account:'Demo',country:'UK',currency:'GBP',timezone:'Europe/London'},{id:'de',account:'Demo',country:'DE',currency:'EUR',timezone:'Europe/Berlin'}];
const metric={impressions:100,clicks:10,cost:5,purchases:2,sales:20,acos:25,cpc:.5,ctr:10,roas:4};
const entity=(kind,pid='uk')=>({id:kind==='campaign'?'1':kind==='adgroup'?'3':'4',key:pid+':'+kind,kind,name:kind==='campaign'?(pid==='de'?'德国活动':'英国活动'):kind==='adgroup'?'测试广告组':'测试广告',campaign_id:'1',campaign_name:pid==='de'?'德国活动':'英国活动',adgroup_id:kind==='campaign'?'':'3',adgroup_name:'测试广告组',state:'ENABLED',profile_id:pid,country:pid==='de'?'DE':'UK',store:'Demo',currency:pid==='de'?'EUR':'GBP',budget:10,default_bid:.2,targeting_type:'MANUAL',bid:.3,metrics:metric,raw_fields:{'dynamicBidding.placementBidding':[{placement:'PLACEMENT_TOP',percentage:30}]},bidding_strategy:'MANUAL'});
let rowCount=8;
let adminUser=true;
const warehouses=[{id:1,name:'深圳仓',manager:'负责人',address:'深圳',store:'Demo'}];
const longTitle='MORAINJAY Christmas Tableware Set for 16 Guests, Red Green Paper Dinnerware with Plates Cups Napkins Tablecloth Christmas Table Decorations and Party Supplies — 完整标题结尾';
const listing={local_inventory:{available:15,reason:null,warehouses:[{id:1,name:'深圳仓',available:12},{id:2,name:'东莞仓',available:3}]},id:1,public_url:'https://www.amazon.co.uk/dp/B0DEMO9000',sku:'YS-Xmas-TablewareSet-RedGreen-Long-SKU',asin:'B0DEMO9000',brand:'MORAINJAY',title:longTitle,fnsku:'X001TEST',store:'Demo',marketplace:'UK',statuses:['BUYABLE'],buyable:true,issue_count:2,local_product:{id:1,code:'LOCAL-001',name:'圣诞节纸质餐具套装'},pricing:{price:'12.99',sale_price:null,sale_status:'none',currency:'GBP',editable:true},inventory:{available:12,receiving:2,transfer:3,processing:1,shipped:6,synced_at:'2026-12-03T10:00:00Z',stale:true},sales:{timezone:'Europe/London',as_of:'2026-12-03T10:00:00Z',values:Object.fromEntries(['today','yesterday','7','14','30'].map(k=>[k,{units:12,complete:true}]))},arrivals:{status:'succeeded',values:{15:10,30:20,60:30},unknown:0,unverified:0,overdue:0,later:0,synced_at:'2026-12-03T10:00:00Z'},fees:{referral:{amount:'1.95',currency:'GBP',price:'12.99',at:'2026-12-03T10:00:00Z',source:'亚马逊费用估算'},fba:[{currency:'GBP',min:'3.22',max:'3.22',basis:'本地配送预估',measurements:[{'longest-side':'30.3','median-side':'22.6','shortest-side':'7.5','unit-of-dimension':'centimeters','item-package-weight':'419.98','unit-of-weight':'grams'}]}],sources:{fees:{at:'2026-12-03T10:00:00Z',stale:true}},storage_estimate:{amounts:[],complete:false,note:'同步每日库存及体积费率后计算'},aged_estimate:{amounts:[{currency:'GBP',amount:'0.00'}],complete:true,snapshot_date:'2026-12-03'},advertising:{currency:'GBP',values:Object.fromEntries(['yesterday','7','14','30'].map(k=>[k,{amount:'10.64',complete:true}])),note:'截至昨天的完整自然日，按广告账户时区。'}}};
await page.route('**/api/**',async route=>{
 const req=route.request(),url=new URL(req.url()),path=url.pathname,p=url.searchParams;let data={};reads.push({path,params:Object.fromEntries(p)});
 if(req.method()!=='GET'){
  const body=req.postDataJSON();writes.push({path,body});
  if(path==='/api/settings/warehouses/1'){Object.assign(warehouses[0],body);data={ok:true}}else if(path==='/api/warehouse/warehouses'){warehouses.push({id:2,...body});data={id:2}}else if(path==='/api/listings/ratings/read'){data={rows:[]}}else if(path==='/api/advertising/term-translations'){data={rows:body.terms.map(text=>({text,translation:'桌布',status:'ready'}))}}else if(path==='/api/advertising/column-preferences'){prefs[body.level]=body.columns;data={saved:true}}
  else if(path==='/api/advertising/edit/preview')data={id:'preview',changes:body.changes,before:{dailyBudget:10}};
  else if(path==='/api/advertising/target-suggestions/ensure')data={queued:0};else if(path==='/api/advertising/campaign-refresh')data={status:'succeeded',includes_adgroups:true};else throw Error('Unexpected mutation '+path);
 }else if(path==='/api/auth/me')data={id:1,username:'ads-test',is_admin:adminUser,permissions:['listing.view'],stores:['DemoOther','Demo'],default_store:'Demo',current_store:'DemoOther'};
 else if(path==='/api/products/options')data={suppliers:[]};
 else if(path==='/api/products/1')data={id:1,code:'LOCAL-001',name:'圣诞节纸质餐具套装',revision:1,suppliers:[],source:{},history:[],declaration:{},clearance:{}};
 else if(path==='/api/warehouse/options')data={warehouses};
 else if(path==='/api/settings/sync-data')data={rows:[{kind:'listing',label:'Listing',days:30,interval_minutes:60,enabled:true,ready:true,revision:1,listing_stats:{total:23927,store_total:p.get('store')==='DemoOther'?1798:42}}]};
 else if(path==='/api/settings/sync-data/runs')data={rows:[],total:0};
 else if(path==='/api/listings/summary')data={scope:'filtered',total:105,sales:Object.fromEntries(['today','yesterday','7','14','30'].map(k=>[k,{value:1260,missing:0}])),inventory:Object.fromEntries(['available','receiving','transfer','processing','shipped','local'].map(k=>[k,{value:k==='local'?15:1260,missing:k==='available'?2:0}])),inventory_stale:2,advertising:[{currency:'GBP',values:Object.fromEntries(['yesterday','7','14','30'].map(k=>[k,{value:'1234.56',missing:0}]))},{currency:'EUR',values:Object.fromEntries(['yesterday','7','14','30'].map(k=>[k,{value:'321.00',missing:0}]))}],advertising_unavailable:0};
 else if(path==='/api/listings')data={listings:[listing,{...listing,id:2,sku:'SECOND-SKU',fees:{}}],total:105,sample_count:105,stores:['Demo'],markets:['UK','DE','FR'],product_types:[]};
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
 if(p.get('q')==='SUMMARY-EMPTY'){
  if(path==='/api/listings'){data.listings=[];data.total=0}
  if(path==='/api/listings/summary'){data.total=0;data.advertising=[];for(const group of [data.sales,data.inventory])for(const key of Object.keys(group))group[key]={value:0,missing:0}}
 }
 if(path==='/api/listings/summary'&&p.get('q')==='SUMMARY-FAIL'){await route.fulfill({status:503,json:{detail:'汇总暂时不可用'}});return}
 await route.fulfill({json:data});
});
try{
 await page.context().route('https://www.amazon.co.uk/dp/**',route=>route.fulfill({body:'<html>Amazon product fixture</html>',contentType:'text/html'}));
 await page.addInitScript(()=>{if(!sessionStorage.getItem('erp:workspace-tabs:ads-test'))sessionStorage.setItem('erp:workspace-tabs:ads-test',JSON.stringify({tabs:[{key:'listing'}],active:'listing'}))});
 await page.goto('http://127.0.0.1:5174');
 const table=page.locator('.listing-table:visible');await expect(table.locator('.el-table__row')).toHaveCount(2);
 await expect(page.locator('.listing-stats')).toHaveCount(0);
 const footer=table.locator('.el-table__footer-wrapper'),pager=page.locator('.listing-pagination:visible');
 await expect(footer).toContainText('1,260');await expect(footer).toContainText('GBP 1234.56');await expect(footer).toContainText('EUR 321.00');await expect(footer).toContainText('1,260*');
 const verifyDock=async()=>{const p=await pager.boundingBox(),f=await footer.boundingBox(),t=await table.boundingBox();expect(Math.abs(p.y+p.height-900)).toBeLessThan(2);expect(Math.abs(f.y+f.height-p.y)).toBeLessThan(2);expect(Math.abs(f.x-t.x)).toBeLessThan(2);expect(Math.abs(f.width-t.width)).toBeLessThan(2)};
 await verifyDock();await page.locator('.shell>.main').evaluate(el=>el.scrollTop=500);await page.waitForTimeout(150);await verifyDock();
 await page.locator('.sidebar-collapse-toggle').click();await page.waitForTimeout(400);await verifyDock();await page.locator('.sidebar-collapse-toggle').click();await page.waitForTimeout(400);await verifyDock();
 const summaryBefore=await footer.innerText();await pager.locator('.btn-next').click();await expect.poll(()=>reads.filter(r=>r.path==='/api/listings').at(-1)?.params.page).toBe('2');await expect(footer).toContainText('筛选合计');expect(await footer.innerText()).toBe(summaryBefore);
 expect(reads.filter(r=>r.path==='/api/listings/summary').every(r=>!('page' in r.params)&&!('page_size' in r.params))).toBe(true);
 await pager.locator('.btn-prev').click();await page.locator('.shell>.main').evaluate(el=>el.scrollTop=0);
 const fonts=await page.locator('.listing-filters :is(.el-input__inner,.el-select__placeholder,.el-checkbox__label,.el-button)').evaluateAll(els=>els.map(el=>getComputedStyle(el).fontSize));expect(new Set(fonts)).toEqual(new Set(['12px']));
 await table.locator('.el-scrollbar__wrap').first().evaluate(el=>el.scrollLeft=2300);await page.waitForTimeout(150);
 const head=await table.locator('.el-table__header th').evaluateAll(els=>els.map(e=>({x:e.getBoundingClientRect().x,w:e.getBoundingClientRect().width}))),foot=await footer.locator('td').evaluateAll(els=>els.map(e=>({x:e.getBoundingClientRect().x,w:e.getBoundingClientRect().width})));
 expect(foot.length).toBe(head.length);foot.forEach((r,i)=>{expect(Math.abs(r.x-head[i].x)).toBeLessThan(2);expect(Math.abs(r.w-head[i].w)).toBeLessThan(2)});
 await page.screenshot({path:'docs/qa/listing-filtered-summary.png'});
 await footer.evaluate(el=>el.scrollLeft=500);await page.waitForTimeout(150);expect(await table.locator('.el-scrollbar__wrap').first().evaluate(el=>el.scrollLeft)).toBe(500);
 await table.locator('.el-scrollbar__wrap').first().evaluate(el=>el.scrollLeft=0);

 const fbaHeader=table.getByRole('columnheader',{name:'FBA可售｜接收中｜待调仓'}),flowHeader=table.getByRole('columnheader',{name:'入库中｜在途｜本地'});
 await expect(fbaHeader).toHaveCount(1);await expect(flowHeader).toHaveCount(1);
 const fbaIndex=await fbaHeader.evaluate(el=>el.cellIndex),flowIndex=await flowHeader.evaluate(el=>el.cellIndex);
 await expect(table.locator('.el-table__row').first().locator('td').nth(fbaIndex)).toContainText('12 ｜ 2 ｜ 3');
 await expect(table.locator('.el-table__row').first().locator('td').nth(flowIndex)).toContainText('1 ｜ 6 ｜ 15');
 await table.locator('.el-scrollbar__wrap').first().evaluate(el=>el.scrollLeft=1700);await page.waitForTimeout(150);await page.screenshot({path:'docs/qa/listing-inventory-split.png'});
 await table.locator('.el-scrollbar__wrap').first().evaluate(el=>el.scrollLeft=0);

 await expect(table.getByRole('columnheader',{name:'FNSKU',exact:true})).toHaveCount(1);
 await expect(table.getByRole('button',{name:'复制 FNSKU',exact:true})).toHaveCount(2);
 expect(await table.locator('th .cell').evaluateAll(els=>els.every(el=>getComputedStyle(el).textAlign==='center'))).toBe(true);
 const selection=table.locator('th.listing-selection-cell');expect((await selection.boundingBox()).width).toBeLessThanOrEqual(36);
 expect(await selection.locator('.cell').evaluate(el=>getComputedStyle(el).borderRightWidth)).toBe('0px');
 await page.context().grantPermissions(['clipboard-read','clipboard-write']);await table.getByRole('button',{name:'复制 FNSKU',exact:true}).first().click();expect(await page.evaluate(()=>navigator.clipboard.readText())).toBe('X001TEST');

 await expect(table.locator('.listing-product a')).toHaveCount(0);
 await page.getByRole('button',{name:'自定义列',exact:true}).click();
 const dialog=page.getByRole('dialog',{name:'自定义列'});
 await expect(dialog.locator('[data-column="actions"] .column-drag-handle')).toHaveAttribute('draggable','false');
 await expect(dialog).toBeVisible();await page.waitForTimeout(300);await page.screenshot({path:'docs/qa/listing-column-drag.png'});
 await dialog.locator('[data-column="fnsku"] .column-drag-handle').dragTo(dialog.locator('[data-column="product"]'),{targetPosition:{x:50,y:2}});
 expect(await dialog.locator('.listing-column-option').first().getAttribute('data-column')).toBe('fnsku');
 await dialog.getByRole('button',{name:'保存',exact:true}).click();
 await expect(table.locator('th').nth(1)).toContainText('FNSKU');
 await page.reload();await expect(table.locator('th').nth(1)).toContainText('FNSKU');
 const link=table.getByRole('link',{name:'B0DEMO9000',exact:true}).first();await expect(link).toHaveAttribute('href','https://www.amazon.co.uk/dp/B0DEMO9000');await expect(link).toHaveAttribute('rel',/noopener/);
 const popupPromise=page.waitForEvent('popup');await link.click();const popup=await popupPromise;await popup.waitForLoadState();expect(popup.url()).toBe('https://www.amazon.co.uk/dp/B0DEMO9000');await popup.close();
 const action=table.locator('tbody tr').first().locator('td.el-table-fixed-column--right');await expect(action).toHaveCount(1);
 const before=await action.boundingBox();await table.locator('.el-scrollbar__wrap').first().evaluate(el=>el.scrollLeft=850);await page.waitForTimeout(100);const after=await action.boundingBox();expect(Math.abs(before.x-after.x)).toBeLessThan(2);
 const product=table.getByRole('button',{name:'LOCAL-001',exact:true}).first();await product.click();await expect(page.locator('.product-editor:visible')).toBeVisible();await expect(page.locator('.product-editor:visible input').first()).toHaveValue('LOCAL-001');
 await expect(page.locator('.work-tabs')).toContainText('产品详情');expect(reads.filter(r=>r.path==='/api/listings/1')).toHaveLength(0);
 await page.locator('.nav-item').filter({hasText:'Listing'}).click();await product.click();await expect(page.locator('.work-tabs > div').filter({hasText:'产品详情'})).toHaveCount(1);
 await page.locator('.nav-item').filter({hasText:'设置'}).click();await page.locator('.el-radio-button').filter({hasText:'同步数据'}).click();
 await expect(page.locator('.sync-listing-stats')).toContainText('23,927');await expect(page.locator('.sync-listing-stats')).toContainText('1,798');
 const store=page.getByRole('combobox',{name:'同步店铺'});await store.locator('xpath=ancestor::div[contains(@class,"el-select__wrapper")]').click();await page.locator('#'+await store.getAttribute('aria-controls')).getByRole('option',{name:'Demo',exact:true}).click();await expect(page.locator('.sync-listing-stats')).toContainText('当前店铺 42 个');
 await page.screenshot({path:'docs/qa/sync-listing-counts.png'});
 await page.locator('.el-radio-button').filter({hasText:'仓库管理'}).click();
 const settings=page.locator('.settings:visible');await expect(settings.getByRole('columnheader',{name:'店铺',exact:true})).toBeVisible();
 await expect(settings.locator('.el-table__row').first()).toContainText('Demo');
 await settings.getByRole('button',{name:'编辑',exact:true}).first().click();
 let warehouseDialog=page.getByRole('dialog',{name:'编辑',exact:true});
 const binding=warehouseDialog.getByRole('combobox',{name:'仓库绑定店铺'});
 await binding.locator('xpath=ancestor::div[contains(@class,"el-select__wrapper")]').click();
 await page.locator('#'+await binding.getAttribute('aria-controls')).getByRole('option',{name:'DemoOther',exact:true}).click();
 await warehouseDialog.getByRole('button',{name:'保存',exact:true}).click();await expect(settings.locator('.el-table__row').first()).toContainText('DemoOther');
 expect(writes.findLast(r=>r.path==='/api/settings/warehouses/1').body.store).toBe('DemoOther');
 await settings.getByRole('button',{name:'新增仓库',exact:true}).click();
 warehouseDialog=page.getByRole('dialog',{name:'新增',exact:true});
 await warehouseDialog.locator('.el-form-item').filter({hasText:'仓库名称'}).getByRole('textbox').fill('未绑定仓库');
 await warehouseDialog.locator('.el-form-item').filter({hasText:'负责人'}).getByRole('textbox').fill('测试');
 await warehouseDialog.getByRole('button',{name:'保存',exact:true}).click();await expect(settings.locator('.el-table__row')).toHaveCount(2);
 expect(writes.findLast(r=>r.path==='/api/warehouse/warehouses').body.store).toBe('');
 await expect(warehouseDialog).not.toBeVisible();await page.screenshot({path:'docs/qa/warehouse-store-column.png'});

 await page.locator('.nav-item').filter({hasText:'Listing'}).click();await table.locator('.el-scrollbar__wrap').first().evaluate(el=>el.scrollLeft=0);await page.screenshot({path:'docs/qa/listing-navigation-fixed.png'});
 await product.click();adminUser=false;await page.reload();await expect(page.locator('.product-editor:visible')).toBeVisible();await expect(page.locator('.product-editor:visible').getByRole('button',{name:'保存产品'})).toHaveCount(0);await expect(page.locator('.product-editor:visible input').first()).toBeDisabled();
 await page.locator('.nav-item').filter({hasText:'Listing'}).click();
 await page.evaluate(()=>{const key='erp:listing-columns:v1:ads-test',saved=JSON.parse(localStorage.getItem(key));saved.order=saved.order.filter(k=>k!=='inventoryFlow');saved.visible=saved.visible.filter(k=>k!=='inventoryFlow');localStorage.setItem(key,JSON.stringify(saved))});
 await page.reload();await expect(table.getByRole('columnheader',{name:'入库中｜在途｜本地'})).toHaveCount(1);
 const migratedHeaders=await table.locator('th').allTextContents();expect(migratedHeaders.findIndex(t=>t.includes('入库中｜在途｜本地'))).toBe(migratedHeaders.findIndex(t=>t.includes('FBA可售｜接收中｜待调仓'))+1);
 await page.locator('.listing-filters .keyword input').fill('SUMMARY-EMPTY');await page.locator('.listing-filters').getByRole('button',{name:'查询',exact:true}).click();await expect(table.locator('.el-table__row')).toHaveCount(0);await expect(footer).toContainText('0.00 ｜ 0.00 ｜ 0.00 ｜ 0.00');await verifyDock();
 await page.locator('.listing-filters .keyword input').fill('SUMMARY-FAIL');await page.locator('.listing-filters').getByRole('button',{name:'查询',exact:true}).click();await expect(footer).toContainText('汇总失败');await expect(footer).not.toContainText('1,260');await expect(footer).not.toContainText('1234.56');
 if(errors.length)throw Error(errors.join('\n'));
 console.log('PASS: filtered cross-page totals, fixed pagination/footer, horizontal alignment, sidebar resize, distinct currencies, missing markers, empty/error summary and 12px search controls; inventory split and local warehouse stock, optional warehouse store binding edit/save; FNSKU independent column and clipboard, centered headers, 36px selection without duplicate divider, drag reorder saved across reload; ASIN opens correct product URL, SKU arrow removed, linked product detail opens/reuses tab with read-only permissions, action column stays right while scrolling, statistics moved to sync settings and update with store; APIs mocked.');
}catch(e){console.log('ERRORS',errors);console.log('READS',reads.slice(-10));await page.screenshot({path:'docs/qa/listing-navigation-failure.png'});throw e}finally{await browser.close()}
