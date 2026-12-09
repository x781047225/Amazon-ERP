const {chromium,expect}=require('@playwright/test');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const page=await browser.newPage({viewport:{width:1200,height:1000},timezoneId:'Asia/Shanghai'}),errors=[],requests=[];
 if(process.env.ERP_DISABLE_RANDOM_UUID)await page.addInitScript(()=>Object.defineProperty(Crypto.prototype,'randomUUID',{value:undefined,configurable:true}));
 page.setDefaultTimeout(10000);page.on('pageerror',e=>errors.push(e.message));
 const job=(id,status,created_at)=>({id,label:id,profile_id:'test',status,created_at,notified:true,items:[{text:'test',status,match:'ASIN'}]});
 const history=Array.from({length:11},(_,i)=>job('history-'+(i+1),i%2?'failed':'succeeded',`2026-12-06T${String(i).padStart(2,'0')}:00:00Z`));
 const pending=job('pending-new','sending','2026-12-07T12:00:00Z'),unknown=job('unknown-old','unknown','2026-12-01T12:00:00Z'),legacy=job('legacy','succeeded');
 const seeded=[pending,...history.reverse(),unknown,legacy];
 await page.addInitScript(jobs=>{if(!localStorage.getItem('seeded')){localStorage.setItem('seeded','yes');localStorage.setItem('erp-keyword-jobs:999',JSON.stringify(jobs))}},seeded);
 await page.route('**/api/**',async route=>{
  const req=route.request(),p=new URL(req.url()).pathname;requests.push({p,method:req.method()});let d;
  if(p==='/api/finance/summary/jobs'){await route.fulfill({json:[]});return}
  if(req.method()==='POST'){
   const body=req.postDataJSON();expect(body.request_id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);d={id:body.request_id,status:'succeeded',items:(body.items||body.products||[]).map(i=>({...i,status:'succeeded'}))};
  }else if(p.endsWith('/legacy'))d={...legacy,created_at:'2026-12-07T11:00:00Z'};
  else if(p.endsWith('/pending-new'))d=pending;
  else throw Error('Unexpected request '+p);
  await route.fulfill({json:d});
 });
 await page.goto('http://127.0.0.1:5174/tests/adsTaskHistory.html');
 const toggle=page.getByRole('button',{name:'查看后台任务'}),articles=page.locator('.keyword-tasks:visible article');
 await toggle.click();await expect(articles).toHaveCount(10);
 await expect(articles.nth(0).locator('strong')).toHaveText('pending-new');await expect(articles.nth(1).locator('strong')).toHaveText('legacy');
 await expect(articles.nth(1).locator('.keyword-task-time')).toContainText('2026/12/7 19:00:00');
 await expect(articles.nth(2).locator('strong')).toHaveText('history-11');
 await page.getByRole('button',{name:'查看全部（14）',exact:true}).click();await expect(articles).toHaveCount(14);
 await expect(articles.last().locator('strong')).toHaveText('unknown-old');
 await page.getByRole('button',{name:'刷新结果',exact:true}).click();await expect(articles.first().locator('strong')).toHaveText('pending-new');
 await page.getByRole('button',{name:'收起，仅显示最近 10 条',exact:true}).click();await expect(articles).toHaveCount(10);
 await page.screenshot({path:'docs/qa/ads-task-history.png',animations:'disabled'});
 await page.getByRole('button',{name:'一键清空',exact:true}).click();await expect(articles).toHaveCount(2);
 await expect(page.getByRole('button',{name:'一键清空',exact:true})).toBeDisabled();
 expect(await page.evaluate(()=>JSON.parse(localStorage.getItem('erp-keyword-jobs:999')).map(j=>j.id))).toEqual(['pending-new','unknown-old']);
 await page.reload();await toggle.click();await expect(articles).toHaveCount(2);
 // New account remains isolated; all three submission paths record operation time.
 await page.evaluate(async()=>{const {session}=window.__adsTaskFixture;session.value={...session.value,id:1000};});
 await expect(page.getByText('暂无任务',{exact:true})).toBeVisible();
 await page.evaluate(async()=>{const jobs=window.__adsTaskFixture.taskJobs;jobs.submitSearchKeywords({profile_id:'test',adgroup_id:'g',mode:'negative',items:[{text:'B0DEMO9001',match:'ASIN'}]},'new-negative');jobs.submitBulkEdits([{profile_id:'test',id:'campaign',name:'demo',before:1,after:2}], 'new-bulk',false);jobs.submitAdProducts({profile_id:'test',adgroup_id:'g',products:[{sku:'DEMO-SKU'}]},'new-products');});
 await expect.poll(()=>page.evaluate(()=>JSON.parse(localStorage.getItem('erp-keyword-jobs:1000')||'[]').filter(j=>j.status==='succeeded').length)).toBe(3);
 expect(await page.evaluate(()=>JSON.parse(localStorage.getItem('erp-keyword-jobs:1000')).every(j=>Number.isFinite(Date.parse(j.created_at))))).toBe(true);
 await page.mouse.move(20,900);await expect(page.locator('.el-notification')).toHaveCount(0,{timeout:10000});
 await page.getByRole('button',{name:'一键清空',exact:true}).click();await expect(page.getByText('暂无任务',{exact:true})).toBeVisible();
 expect(await page.evaluate(()=>JSON.parse(localStorage.getItem('erp-keyword-jobs:999')).length)).toBe(2);
 expect(requests.filter(r=>r.method==='POST')).toHaveLength(3);expect(errors).toEqual([]);
 console.log('PASS time ordering, latest 10, legacy time lookup, expand/collapse, refresh stability, clear/reload, unresolved protection, account isolation and all submission timestamps; mocked APIs only.');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
