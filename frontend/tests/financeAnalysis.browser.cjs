const {chromium,expect}=require('@playwright/test');
const columns=require('../../backend/app/profit_columns.json');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const page=await browser.newPage({viewport:{width:1600,height:1100}}),errors=[],calls=[];let tasks=[],complete=false,failAnalysis=false;
 page.setDefaultTimeout(10000);page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/api/**',async route=>{
  const req=route.request(),u=new URL(req.url()),p=u.pathname;calls.push({path:p,query:Object.fromEntries(u.searchParams),method:req.method(),body:req.postDataJSON()});let json;
  if(p==='/api/options')json={stores:['DemoStoreA','DemoStoreB'],order_markets:['UK','DE']};
  else if(p==='/api/finance/analysis'){
   if(failAnalysis){await route.fulfill({status:500,json:{detail:'test error'}});return}
   const values={c6:'65.00',c13:'90.00',c14:'140',c18:'2',c15:'45',c171:'9',c21:'4',c234:'3',c397:'8',c476:'1',c177:'14'};
   json={source_status:'unreconciled',columns,currency:u.searchParams.get('currency'),start:u.searchParams.get('start'),end:u.searchParams.get('end'),fx_date:'2026-12-09',basis:'已释放流水，账户费用单列',notes:['缺失成本显示 —'],summary:values,rows:[{id:'UK|A',sku:'SKU-A',name:'示例商品 A',asin:'ASIN-A',marketplace:'UK',notes:[],values:{...values,c6:'77',c397:null,c234:null,c476:null}},{id:'UK|',sku:'',name:'账户费用 / 未分配到 SKU',marketplace:'UK',notes:[],values:{c6:'-12',c397:'8',c234:'3'}}],points:[{date:'2026-12-01',values:{c6:'20',c13:'40'}},{date:'2026-12-02',values:{c6:'45',c13:'50'}}]};
  }else if(p==='/api/finance/transactions')json={rows:[],total:0,transaction_types:[],display_summary:[],fx:{date:'2026-12-09'}};
  else if(p==='/api/finance/summary/jobs'&&req.method()==='POST'){const body=req.postDataJSON();tasks=[{id:'test-report',store:body.store,marketplace:body.marketplace,currency:body.currency,start_date:body.start,end_date:body.end,status:'queued',created_at:new Date().toISOString()}];json=tasks[0]}
  else if(p==='/api/finance/summary/jobs'){if(complete)tasks=tasks.map(j=>({...j,status:'succeeded'}));json=tasks}
  else if(p==='/api/finance/summary/jobs/test-report/clear'){tasks=[];json={ok:true}}
  else if(p==='/api/finance/summary/jobs/test-report/download'){await route.fulfill({body:'test file',headers:{'content-type':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet','content-disposition':'attachment; filename="finance.xlsx"'}});return}
  else throw Error('Unexpected API '+p);
  await route.fulfill({json});
 });
 await page.goto('http://127.0.0.1:5174/tests/financeAnalysis.html');
 await expect(page.getByText('SKU-A',{exact:true})).toBeVisible();
 const profitTable=page.locator('[data-width-key="ProfitAnalysisPanel/sku"]');
 const profitHeaders=profitTable.locator('.el-table__header th'),profitFooter=profitTable.locator('.el-table__footer td');
 const profitNames=await profitHeaders.allTextContents();
 for(const [key,value]of [['c6','65.00'],['c13','90.00']]){const c=columns.find(c=>c.key===key);const i=profitNames.findIndex(t=>t.includes(c.group+' · '+c.label));expect(i).toBeGreaterThan(-1);await expect(profitFooter.nth(i)).toContainText(value);const a=await profitHeaders.nth(i).boundingBox(),b=await profitFooter.nth(i).boundingBox();expect(Math.abs(a.x-b.x)).toBeLessThan(2);expect(Math.abs(a.width-b.width)).toBeLessThan(2);}
 await expect(page.getByText('当前为结算流水测算，尚未与亚马逊利润分析核对一致',{exact:true})).toBeVisible();
 failAnalysis=true;await page.getByRole('button',{name:'查询',exact:true}).click();
 await expect(page.getByText('服务器暂时无法完成请求。',{exact:true})).toBeVisible();
 await expect(page.locator('.profit-analysis .el-loading-mask')).toBeHidden();
 failAnalysis=false;await page.getByRole('button',{name:'查询',exact:true}).click();await expect(page.getByText('SKU-A',{exact:true})).toBeVisible();
 await expect(page.getByText('财务汇总',{exact:true})).toHaveCount(0);
 await expect(page.getByRole('button',{name:'查看后台任务',exact:true})).toBeVisible();
 await page.locator('.profit-filters > .el-select').nth(1).click();await page.getByRole('option',{name:'英国 · UK',exact:true}).click();
 await page.locator('.profit-filters > .el-select').nth(2).click();await page.getByRole('option',{name:'GBP',exact:true}).click();
 await page.locator('.profit-filters > .el-select').nth(3).click();await page.getByRole('option',{name:'自定义时间',exact:true}).click();
 await page.getByPlaceholder('开始日期',{exact:true}).fill('2026-12-01');await page.getByPlaceholder('结束日期',{exact:true}).fill('2026-12-07');await page.getByPlaceholder('结束日期',{exact:true}).press('Tab');
 await page.getByRole('button',{name:'查询',exact:true}).click();
 await expect.poll(()=>calls.filter(c=>c.path==='/api/finance/analysis').at(-1).query).toMatchObject({marketplace:'UK',currency:'GBP',start:'2026-12-01',end:'2026-12-07'});
 await expect(page.locator('.profit-cards')).toContainText('£65.00');
 await page.getByRole('button',{name:'自定义列',exact:true}).click();const dialog=page.getByRole('dialog');
 await dialog.getByPlaceholder('搜索指标或费用名称').fill('销售佣金');
 await dialog.locator('section').filter({has:page.getByRole('heading',{name:'销售佣金',exact:true})}).getByText('总计',{exact:true}).click();
 await dialog.getByRole('button',{name:'保存',exact:true}).click();await expect(dialog).toBeHidden();
 await expect(page.locator('.el-table__header th').filter({hasText:'销售佣金 · 总计'})).toHaveCount(1);
 await page.screenshot({path:'../docs/finance-analysis.png',fullPage:true,animations:'disabled'});
 await page.reload();await expect(page.locator('.el-table__header th').filter({hasText:'销售佣金 · 总计'})).toHaveCount(1);
 await page.getByText('结算明细',{exact:true}).click();await expect(page.locator('.finance-totals')).toHaveCount(0);await expect(page.locator('.finance-records > .metrics-note')).toHaveCount(0);
 await page.getByRole('button',{name:'下载财务报表',exact:true}).click();
 await expect.poll(()=>tasks.length).toBe(1);await page.getByRole('button',{name:'查看后台任务',exact:true}).click();
 await expect(page.locator('.finance-task')).toContainText('排队中');
 complete=true;await page.getByRole('button',{name:'刷新结果',exact:true}).click();
 await expect(page.getByText('财务报表已生成，可以下载',{exact:true})).toBeVisible();
 await expect(page.locator('.finance-task')).toContainText('可下载');
 const downloading=page.waitForEvent('download');await page.getByRole('link',{name:'下载财务报表',exact:true}).click();const download=await downloading;expect(download.suggestedFilename()).toBe('finance.xlsx');
 await page.screenshot({path:'../docs/finance-tasks.png',fullPage:true,animations:'disabled'});
 await page.getByRole('button',{name:'清空任务',exact:true}).click();await expect(page.locator('.finance-task')).toHaveCount(0);
 expect(calls.some(c=>c.path.endsWith('/clear')&&c.method==='POST')).toBeTruthy();expect(errors).toEqual([]);
 console.log('PASS filters, SKU metrics, custom columns persisted, settlement simplification, unified task completion/download/clear; mocked data only.');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
