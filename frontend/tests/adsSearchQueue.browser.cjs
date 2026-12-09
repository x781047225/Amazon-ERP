const {chromium,expect}=require('@playwright/test');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const page=await browser.newPage({viewport:{width:1200,height:900}}),errors=[],jobs=new Map();let finished=false,gets=0;
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/api/**',async route=>{
  const req=route.request();let data;
  if(new URL(req.url()).pathname==='/api/finance/summary/jobs'){await route.fulfill({json:[]});return}
  if(req.method()==='POST'){
   const body=req.postDataJSON();data={id:body.request_id,created_at:new Date().toISOString(),status:'queued',items:body.items.map(i=>({...i,status:'ready'}))};jobs.set(data.id,data);
  }else{
   gets++;const id=new URL(req.url()).pathname.split('/').pop();data=jobs.get(id);if(!data)throw Error('Unexpected job');
   if(finished)data={...data,status:'succeeded',items:data.items.map(i=>({...i,status:'succeeded'}))};
  }
  await route.fulfill({json:data});
 });
 await page.goto('http://127.0.0.1:5174/tests/adsTaskHistory.html');
 await page.evaluate(()=>{const {taskJobs}=window.__adsTaskFixture;for(const text of ['B0DEMO9001','B0DEMO9002'])taskJobs.submitSearchKeywords({profile_id:'test',adgroup_id:'same-group',mode:'negative',items:[{text,match:'ASIN'}]},text)});
 await expect.poll(()=>page.evaluate(()=>window.__adsTaskFixture.taskJobs.searchJobs.value.filter(j=>j.status==='queued').length)).toBe(2);
 const toggle=page.getByRole('button',{name:'查看后台任务'});await toggle.click();
 await expect(toggle).toContainText('2');await expect(page.locator('.keyword-tasks:visible .el-tag').filter({hasText:'排队中'})).toHaveCount(2);
 await expect(page.getByText('否定投放添加未全部完成',{exact:true})).toHaveCount(0);
 await expect(page.getByRole('button',{name:'一键清空',exact:true})).toBeDisabled();
 await expect(page.getByRole('button',{name:'移除此提示',exact:true})).toHaveCount(0);
 await page.evaluate(()=>{const j=window.__adsTaskFixture.taskJobs;j.dismissSearchJob(j.searchJobs.value[0].id);j.clearSearchJobHistory()});
 await expect.poll(()=>page.evaluate(()=>window.__adsTaskFixture.taskJobs.searchJobs.value.length)).toBe(2);
 if(!await page.locator('.keyword-tasks:visible').count())await toggle.click();
 await expect(page.locator('.keyword-tasks:visible article')).toHaveCount(2);
 await page.locator('.el-popover:visible').screenshot({path:'docs/qa/ads-search-queue.png',animations:'disabled'});
 await page.reload();await toggle.click();await expect(toggle).toContainText('2');
 finished=true;await page.getByRole('button',{name:'刷新结果',exact:true}).click();
 await expect(page.locator('.keyword-tasks:visible .el-tag').filter({hasText:'已完成'})).toHaveCount(2);
 await expect(page.getByText('否定投放添加未全部完成',{exact:true})).toHaveCount(0);
 await expect(page.getByRole('button',{name:'一键清空',exact:true})).toBeEnabled();
 await page.getByRole('button',{name:'一键清空',exact:true}).click();await expect(page.getByText('暂无任务',{exact:true})).toBeVisible();
 expect(jobs.size).toBe(2);expect(gets).toBeGreaterThanOrEqual(4);expect(errors).toEqual([]);
 console.log('PASS queued acceptance, pending count, no failure notification, clear/dismiss protection, reload/poll recovery, completion and clearing; mock APIs only.');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
