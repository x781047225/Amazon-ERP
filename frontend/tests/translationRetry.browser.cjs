// Run with Vite on port 5174; every business and translation request is mocked.
const {chromium,expect}=require('@playwright/test');
const assert=require('node:assert/strict');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const page=await browser.newPage({viewport:{width:1500,height:1000}}),calls=[],errors=[];
 page.setDefaultTimeout(10000);page.on('pageerror',e=>errors.push(e.message));
 const terms=['weihnachtsfolie tisch abwaschbar','einmaltischdecken weihnachten','papier tischdecke weihnachten','B0ABCDEFGH'];let attempts=0;
 await page.route('**/api/**',async route=>{
  const req=route.request(),url=new URL(req.url()),p=url.pathname,b=req.postDataJSON();let d={};
  if(p.endsWith('/profiles'))d={profiles:[{id:'test',account:'Demo',country:'UK',currency:'GBP'}]};
  else if(p.endsWith('/workspace'))d={rows:terms.map((name,i)=>({key:'term'+i,id:'term'+i,kind:'search',name,profile_id:'test',campaign_id:'c1',currency:'GBP'})),total:4,currency:'GBP',metrics_ready:true};
  else if(p.endsWith('/jobs'))d=[];
  else if(p.endsWith('/campaign-refresh'))d={status:'succeeded',updated_at:'2026-11-30T01:00:00'};
  else if(p.endsWith('/term-translations')){
   calls.push(b);const manual=!!b.retry;if(manual)attempts++;
   await new Promise(resolve=>setTimeout(resolve,200));
   if(manual&&attempts===1){await route.fulfill({status:502,json:{detail:'Mock unavailable'}});return}
   d={rows:b.terms.map(text=>({text,status:manual||text===terms[2]?'ready':'unavailable',translation:manual?'重试成功':text===terms[2]?'纸桌布圣诞节':null}))};
  }
  await route.fulfill({json:d});
 });
 await page.goto('http://127.0.0.1:5174/tests/translationRetry.html');
 await page.locator('.ads-sections label.el-radio-button').filter({hasText:'用户搜索词'}).click();
 const button=page.getByRole('button',{name:'刷新翻译',exact:true});
 await expect(button).toBeVisible();assert.equal(await button.textContent(),'');assert.equal(await button.locator('svg').count(),1);
 assert.equal(await button.locator('xpath=ancestor::th').count(),1);
 await expect(page.locator('.ads-term-translation button')).toHaveCount(0);
 await expect(page.getByText('翻译暂不可用',{exact:true})).toHaveCount(2);
 await button.hover();await expect(page.getByRole('tooltip',{name:'刷新翻译'})).toBeVisible();
 await page.screenshot({path:'docs/qa/translation-header-retry.png',fullPage:true,animations:'disabled'});
 await button.click();await expect(button).toBeDisabled();await expect(page.getByText('翻译中…',{exact:true})).toHaveCount(2);
 await expect(button).toBeEnabled();await expect(page.getByText('翻译暂不可用',{exact:true})).toHaveCount(2);
 await button.click();await expect(page.getByText('重试成功',{exact:true})).toHaveCount(2);await expect(button).toHaveCount(0);
 await expect(page.getByText('纸桌布圣诞节',{exact:true})).toBeVisible();
 assert.equal(calls.length,3);assert.deepEqual(calls[0].terms,terms.slice(0,3));
 for(const c of calls.slice(1)){assert.equal(c.retry,true);assert.deepEqual(c.terms,terms.slice(0,2))}
 assert.deepEqual(errors,[]);console.log('PASS header icon only, hover label, failed-only batch retry, loading lock, failed retry remains available, success replaces text; cached translation and ASIN untouched');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
