const {chromium,expect}=require('@playwright/test');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'chrome'});
 try{
  const page=await browser.newPage({viewport:{width:1800,height:1050}}),errors=[],requests=[];
  page.on('pageerror',e=>errors.push(e.message));page.setDefaultTimeout(10000);
  const metrics=[['cost','总成本'],['acos','ACOS'],['clicks','点击量'],['impressions','曝光'],['sales','销售额']];
  const rows=Array.from({length:30},(_,i)=>({id:String(i+1),key:String(i+1),name:`测试项目${String(i+1).padStart(2,'0')}`,profile_id:'test',country:'UK',campaign_id:'c1',adgroup_id:'g1',state:'ENABLED',bid:.3,metrics:{cost:i+1,acos:i===29?null:100-i,clicks:(i*7)%31,impressions:(i*11)%31,sales:(i*13)%31}}));
  const sorted=(key,dir)=>[...rows].sort((a,b)=>{
   const av=a.metrics[key]??(key==='name'?a.name:null),bv=b.metrics[key]??(key==='name'?b.name:null);
   if(av==null||bv==null)return av==null?(bv==null?0:1):-1;
   return (typeof av==='string'?av.localeCompare(bv):av-bv)*(dir==='desc'?-1:1);
  });
  await page.route('**/api/**',async route=>{
   const req=route.request(),url=new URL(req.url()),p=url.pathname,b=req.postDataJSON();let d={};
   if(p.endsWith('/profiles'))d={profiles:[{id:'test',account:'Demo',country:'UK',currency:'GBP',timezone:'Europe/London'}]};
   else if(p.endsWith('/workspace')||p.endsWith('/workspace-overview')){
    const q=Object.fromEntries(url.searchParams);requests.push({...q,path:p});const start=(Number(q.page)-1)*Number(q.page_size);
    d={rows:sorted(q.sort,q.direction).slice(start,start+Number(q.page_size)).map(r=>({...r,kind:q.level==='target'?'keyword':q.level})),total:30,currency:'GBP',campaign_targeting:'MANUAL',metrics_ready:true};
   }else if(p.endsWith('/jobs'))d=[];
   else if(p.endsWith('/column-preferences'))d=Object.fromEntries(['campaign','adgroup','ad','target'].map(k=>[k,metrics.map(m=>m[0])]));
   else if(p.endsWith('/campaign-refresh'))d={status:'running'};
   else if(p.endsWith('/target-suggestions/ensure'))d={queued:0};
   else if(p.endsWith('/term-translations'))d={rows:(b.terms||[]).map(text=>({text,status:'ready',translation:''}))};
   await route.fulfill({json:d});
  });
  async function select(label,value){
   const control=page.getByRole('combobox',{name:label,exact:true});await page.locator('.el-select').filter({has:control}).click();
   await page.getByRole('option',{name:value,exact:true}).click();
  }
  async function check(level,key,dir,n=1){
   await expect.poll(()=>{const r=requests.at(-1);return r&&[r.level,r.sort,r.direction,r.page]}).toEqual([level,key,dir,String(n)]);
   const first=sorted(key,dir)[(n-1)*25];
   await expect(page.locator('.ads-table .el-table__row').first().getByRole('switch')).toHaveAttribute('aria-label','开启或暂停 '+first.name);
  }
  for(const root of [true,false]){
   await page.goto(`http://127.0.0.1:5174/tests/adsProductTarget.html${root?'?root=1':''}`);
   await check(root?'campaign':'ad','cost','desc');
   await expect(page.locator('.budget-status')).toHaveCount(0);
   await expect(page.getByText('活动/广告组状态及预算更新中（暂显示上次结果）',{exact:true})).toHaveCount(0);
   for(const [level,label] of [['campaign','广告活动'],['adgroup','广告组'],['ad','广告'],['target',root?'商品投放':'投放']]){
    await page.locator('.ads-sections label.el-radio-button').filter({hasText:new RegExp('^'+label+'$')}).click();
    await check(level,'cost','desc');console.log('Checking',root?'root':'scoped',level);
    for(const [key,name] of metrics){
     await select('排序指标',name);
     await select('排序方向','升序');await check(level,key,'asc');
     await expect(page.getByRole('button',{name:name+'排序',exact:true})).toContainText('↑');
     await select('排序方向','降序');await check(level,key,'desc');
    }
   }
   // Sorting from page 2 must query page 1 again, and refreshing must preserve it.
   await page.locator('.el-pager').getByText('2',{exact:true}).click();await check('target','sales','desc',2);
   await select('排序指标','ACOS');await check('target','acos','desc');
   await page.getByRole('button',{name:'刷新页面',exact:true}).click();await check('target','acos','desc');
   await page.getByRole('button',{name:'点击量排序',exact:true}).click();await check('target','clicks','asc');
   await expect(page.locator('.el-select').filter({has:page.getByRole('combobox',{name:'排序指标',exact:true})})).toContainText('点击量');
   await page.getByRole('button',{name:'点击量排序',exact:true}).click();await check('target','clicks','desc');
   await page.getByRole('button',{name:'点击量排序',exact:true}).click();await check('target','cost','desc');
   await page.getByRole('button',{name:'总成本排序',exact:true}).click();await check('target','cost','asc');
   await page.getByRole('button',{name:'总成本排序',exact:true}).click();await check('target','cost','desc');
   if(root){
    for(const label of ['自动投放','关键词']){
     await page.locator('.ads-sections label.el-radio-button').filter({hasText:new RegExp('^'+label+'$')}).click();await check('target','cost','desc');
     await select('排序方向','升序');await check('target','cost','asc');
    }
   }
  }
  await page.getByRole('combobox',{name:'排序指标',exact:true}).scrollIntoViewIfNeeded();
  expect(await page.locator('.ads-filters').evaluate(el=>el.getBoundingClientRect().height)).toBeLessThan(100);
  await page.screenshot({path:'docs/qa/ads-sort-controls.png',animations:'disabled'});
  expect(errors).toEqual([]);
  console.log('PASS: root and scoped campaign/adgroup/ad/target, all 5 metrics in both directions, auto/keyword views, page reset, refresh persistence, header synchronization, status text removed; mocked APIs only.');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
