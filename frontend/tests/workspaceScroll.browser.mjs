import {createRequire} from 'node:module';
const require=createRequire(new URL('../package.json',import.meta.url)),{chromium,expect}=require('@playwright/test');
const browser=await chromium.launch({headless:true,executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'});
const page=await browser.newPage({viewport:{width:1700,height:900}}),errors=[],reads=[],writes=[],prefs={};page.on('pageerror',e=>errors.push(e.message));
page.setDefaultTimeout(10000);
const profiles=[{id:'fr',account:'DemoOther',country:'FR',currency:'EUR',timezone:'Europe/Paris'},{id:'uk',account:'Demo',country:'UK',currency:'GBP',timezone:'Europe/London'},{id:'de',account:'Demo',country:'DE',currency:'EUR',timezone:'Europe/Berlin'}];
const metric={impressions:100,clicks:10,cost:5,purchases:2,sales:20,acos:25,cpc:.5,ctr:10,roas:4};
const entity=(kind,pid='uk')=>({id:kind==='campaign'?'1':kind==='adgroup'?'3':'4',key:pid+':'+kind,kind,name:kind==='campaign'?(pid==='de'?'德国活动':'英国活动'):kind==='adgroup'?'测试广告组':'测试广告',campaign_id:'1',campaign_name:pid==='de'?'德国活动':'英国活动',adgroup_id:kind==='campaign'?'':'3',adgroup_name:'测试广告组',state:'ENABLED',profile_id:pid,country:pid==='de'?'DE':'UK',store:'Demo',currency:pid==='de'?'EUR':'GBP',budget:10,default_bid:.2,targeting_type:'MANUAL',bid:.3,metrics:metric,raw_fields:{'dynamicBidding.placementBidding':[{placement:'PLACEMENT_TOP',percentage:30}]},bidding_strategy:'MANUAL'});
let rowCount=2;
await page.route('**/api/**',async route=>{
 const req=route.request(),url=new URL(req.url()),path=url.pathname,p=url.searchParams;let data={};reads.push({path,params:Object.fromEntries(p)});
 if(req.method()!=='GET'){
  const body=req.postDataJSON();writes.push({path,body});
  if(path==='/api/advertising/column-preferences'){prefs[body.level]=body.columns;data={saved:true}}
  else if(path==='/api/advertising/edit/preview')data={id:'preview',changes:body.changes,before:{dailyBudget:10}};
  else if(path==='/api/advertising/campaign-refresh')data={status:'succeeded',includes_adgroups:true};else throw Error('Unexpected mutation '+path);
 }else if(path==='/api/auth/me')data={id:1,username:'ads-test',is_admin:true,stores:['DemoOther','Demo'],default_store:'Demo',current_store:'DemoOther'};
 else if(path==='/api/todos/summary')data={pending:0,review:0,unread:0,overdue:0};
 else if(path==='/api/options')data={stores:['DemoOther','Demo'],markets:['UK','DE'],statuses:[]};
 else if((path==='/api/fba/jobs'||path==='/api/sync/jobs'))data=[];
 else if(path==='/api/logistics/status')data={documents:[],settlements:[]};
 else if(path==='/api/fba/shipments')data={shipments:[],total:0,summary:{shipped:0,received:0,remaining:0,over_received:0,difference:0,unknown:0}};
 else if(path==='/api/shipping/options')data={stores:['Demo'],countries:{UK:'英国'},channels:{sea:'海运'},warehouses:[],states:{}};
 else if(path==='/api/shipping')data={rows:[],total:0,counts:{}};
 else if(path==='/api/advertising/profiles')data={profiles};
 else if(path==='/api/advertising/column-preferences')data=prefs;
 else if(path==='/api/advertising/jobs')data=[];
 else if(path.startsWith('/api/advertising/workspace')){
  const level=p.get('level'),pid=p.get('profile_id')||(p.get('country')==='DE'?'de':'uk'),all=path.endsWith('overview')&&!p.get('country');
  const rows=['logs','search','target','negative'].includes(level)?[]:all?[entity(level),entity(level,'de')]:[entity(level,pid)];
  if(level==='campaign'&&!all){rows.splice(0,rows.length,...Array.from({length:rowCount},(_,i)=>({...entity(level,pid),id:String(i+1),key:pid+':'+i,name:'测试活动 '+(i+1)})))}
  const trend=[{date:'2026-11-18',...metric},{date:'2026-11-19',...metric,clicks:15}];
  data={rows,total:rows.length,summary:metric,trend,currency:pid==='de'?'EUR':'GBP',timezone:'Europe/London',coverage:{days:2,expected:2,complete:true,start:'2026-11-18',end:'2026-11-19'},metrics_ready:true,product_mapping_available:true,report_at:'2026-11-19T12:00:00Z',raw_columns:[],report_columns:[]};
  if(path.endsWith('overview'))Object.assign(data,{summary:null,trend:[],currencies:all?['EUR','GBP']:[data.currency],summaries:{[data.currency]:metric,...all?{EUR:metric}:{}},trends:{[data.currency]:trend,...all?{EUR:trend}:{}}});
 }
 await route.fulfill({json:data});
});
try{
 const origin=process.env.ERP_TEST_ORIGIN||'http://127.0.0.1:5174';
 await page.addInitScript(()=>sessionStorage.setItem('erp:workspace-tabs:ads-test',JSON.stringify({tabs:[{key:'advertising'}],active:'advertising'})));
 await page.goto(origin);await page.locator('.nav-item').filter({hasText:'广告活动'}).click();
 const main=page.locator('main.main'),panel=page.locator('.advertising-panel:visible');
 await expect(panel.getByRole('button',{name:'测试活动 1',exact:true})).toBeVisible();
 const check=async(count)=>{
  rowCount=count;await panel.getByRole('button',{name:'刷新页面',exact:true}).click();
  if(count)await expect(panel.getByRole('button',{name:'测试活动 '+count,exact:true})).toBeVisible();
  else await expect(panel.locator('.el-table__empty-block')).toBeVisible();
  await main.evaluate(e=>e.scrollTo(0,e.scrollHeight));
  await expect.poll(()=>main.evaluate(e=>Math.round(e.scrollHeight-e.clientHeight-e.scrollTop))).toBe(0);
  const footer=await panel.locator('.ads-results-footer').boundingBox();
  const dimensions=await page.evaluate(()=>({h:innerHeight,document:document.documentElement.scrollHeight,y:scrollY}));
  expect(dimensions.document).toBe(dimensions.h);expect(dimensions.y).toBe(0);
  expect(footer.y+footer.height).toBeLessThanOrEqual(dimensions.h+1);
  if(count>=12)expect(Math.abs(footer.y+footer.height-dimensions.h)).toBeLessThanOrEqual(2);
  const before=await main.evaluate(e=>e.scrollTop);
  await page.mouse.move(1200<page.viewportSize().width?1200:500,500);await page.mouse.wheel(0,3000);await page.waitForTimeout(250);
  await expect.poll(()=>main.evaluate(e=>e.scrollTop)).toBe(before);
  expect(await page.evaluate(()=>scrollY)).toBe(0);expect(await page.locator('.shell').evaluate(e=>e.scrollTop)).toBe(0);
 };
 await check(25);
 const saved=await main.evaluate(e=>e.scrollTop);
 await page.locator('.nav-item').filter({hasText:'发货计划'}).click();
 await expect(page.locator('.shipping-plan-table')).toBeVisible();
 await expect.poll(()=>main.evaluate(e=>e.scrollTop)).toBe(0);
 expect(await main.evaluate(e=>e.scrollHeight<=e.clientHeight)).toBe(true);
 await page.locator('.nav-item').filter({hasText:'广告活动'}).click();
 await expect.poll(()=>main.evaluate(e=>e.scrollTop)).toBe(saved);
 await check(12);await check(2);await check(0);
 await page.setViewportSize({width:760,height:700});await check(25);
 await page.getByRole('button',{name:'展开导航菜单'}).click();
 await expect(page.locator('.sidebar')).toBeVisible();
 await page.getByRole('button',{name:'收起导航菜单'}).click();
 await page.setViewportSize({width:1700,height:900});await check(12);
 await page.screenshot({path:'../docs/qa/workspace-scroll-bottom.png'});
 if(errors.length)throw Error(errors.join('\n'));
 console.log('PASS: long/short/empty/narrow lists stop at pagination; no document overflow; tab scroll restored; sidebar independent. All APIs mocked.');
}catch(e){console.log('ERRORS',errors);console.log('TABS',await page.locator('.work-tabs').innerText());console.log('READS',reads.slice(-12));throw e}finally{await browser.close()}
