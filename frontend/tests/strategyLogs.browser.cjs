// Vite port 5174; all API calls mocked, no real strategy execution.
const {chromium,expect}=require('@playwright/test');
const assert=require('node:assert/strict');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
const page=await browser.newPage({viewport:{width:1550,height:1050},timezoneId:'Asia/Shanghai'});page.setDefaultTimeout(10000);
const errors=[],queries=[];let fail=false;
page.on('pageerror',e=>errors.push(e.message));
const rows=Array.from({length:21},(_,i)=>({id:String(i),created_at:'2026-11-30T12:00:00Z',updated_at:'2026-11-30T12:00:05Z',store:'Demo',country:'UK',timezone:'Europe/London',name:'广告活动 '+i,kind:'campaign',action:i===1?'rollback':'apply',status:i===0?'failed':i===2?'unknown':'succeeded',changes:{state:'PAUSED'},before:{state:'ENABLED'},error:i===0?'模拟接口拒绝':i===2?'连接中断，待核对':null}));
await page.route('**/api/**',async route=>{
 const req=route.request(),u=new URL(req.url()),p=u.pathname;assert.equal(req.method(),'GET');let d={};
 if(p.endsWith('/strategies'))d={templates:[{id:'t',name:'分时策略测试',kind:'state',country:'UK',enabled:true,created_at:'2026-11-30T08:00:00Z',owner:'test'}],bindings:[]};
 else if(p.endsWith('/strategies/t/logs')){
  queries.push(Object.fromEntries(u.searchParams));if(fail){fail=false;await route.fulfill({status:503,json:{detail:'模拟不可用'}});return}
  const filtered=u.searchParams.get('status')?rows.filter(r=>r.status===u.searchParams.get('status')):rows;
  const offset=(Number(u.searchParams.get('page'))-1)*20;d={rows:filtered.slice(offset,offset+20),total:filtered.length};
 }
 await route.fulfill({json:d});
});
await page.goto('http://127.0.0.1:5174/tests/strategyApply.html');
await page.getByRole('button',{name:'执行日志',exact:true}).click();
const dialog=page.getByRole('dialog',{name:'执行日志 · 分时策略测试'}),tableRows=dialog.locator('.el-table__body tr');
await expect(tableRows).toHaveCount(20);await expect(tableRows.first()).toContainText('12:00:00');await expect(tableRows.first()).toContainText('Europe/London');
await expect(tableRows.first()).toContainText('模拟接口拒绝');await expect(tableRows.nth(1)).toContainText('失效回调');await expect(tableRows.nth(2)).toContainText('结果待核对');
await expect(dialog.locator('.el-loading-mask')).toBeHidden();await page.screenshot({path:'docs/qa/strategy-execution-logs.png',fullPage:true,animations:'disabled'});
await dialog.locator('.btn-next').click();await expect(tableRows).toHaveCount(1);await expect(tableRows).toContainText('广告活动 20');
await dialog.locator('.el-select').click();await page.getByRole('option',{name:'失败',exact:true}).click();
await expect(tableRows).toHaveCount(1);await expect(tableRows).toContainText('模拟接口拒绝');assert.equal(queries.at(-1).page,'1');assert.equal(queries.at(-1).status,'failed');

fail=true;await dialog.getByRole('button',{name:'刷新',exact:true}).click();await expect(dialog.getByRole('alert')).toContainText('服务暂时繁忙');await expect(tableRows).toHaveCount(0);
await dialog.getByRole('button',{name:'刷新',exact:true}).click();await expect(tableRows).toHaveCount(1);await expect(dialog.getByRole('alert')).toHaveCount(0);
await dialog.getByRole('button',{name:'关闭',exact:true}).click();await expect(dialog).toBeHidden();
await page.getByRole('button',{name:'执行日志',exact:true}).click();await expect(tableRows).toHaveCount(20);assert.equal(queries.at(-1).page,'1');assert.equal(queries.at(-1).status,'');
assert.deepEqual(errors,[]);console.log('PASS strategy log entry, account timezone, persisted outcomes, paging, status filter resets page, refresh error and recovery, reopen resets filters; GET only');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
