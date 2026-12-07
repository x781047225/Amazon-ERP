// Run with Vite on 5174; all business APIs are mocked, including submission.
const {chromium,expect}=require('@playwright/test');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const page=await browser.newPage({viewport:{width:1500,height:1000}}),errors=[],writes=[];let confirmed=false;
 page.setDefaultTimeout(10000);page.on('pageerror',e=>errors.push(e.message));
 const terms=['b0demo9001','b0demo9002','ivory ribbon','unmatched term'];
 await page.route('**/api/**',async route=>{
  const req=route.request(),p=new URL(req.url()).pathname,b=req.postDataJSON();let d={};
  if(p.endsWith('/profiles'))d={profiles:[{id:'test',account:'Demo',country:'UK',currency:'GBP',timezone:'Europe/London'}]};
  else if(p.endsWith('/workspace'))d={rows:terms.map((name,i)=>({key:'term'+i,id:'term'+i,kind:'search',name,profile_id:'test',campaign_id:'c1',adgroup_id:'g1',store:'Demo',country:'UK',adgroup_name:'Demo group',currency:'GBP',negative_matches:i===1||(i===0&&confirmed)?['NEGATIVE_PRODUCT']:i===2?['NEGATIVE_EXACT','NEGATIVE_PHRASE']:[]})),total:4,currency:'GBP',metrics_ready:true};
  else if(p.endsWith('/jobs'))d=[];
  else if(p.endsWith('/campaign-refresh'))d={status:'succeeded'};
  else if(p.endsWith('/term-translations'))d={rows:b.terms.map(text=>({text,status:'ready',translation:'测试翻译'}))};
  else if(p.endsWith('/search-actions/submit')){writes.push(b);confirmed=true;d={id:b.request_id,status:'succeeded',items:b.items.map(i=>({...i,status:'succeeded'}))}}
  else if(req.method()!=='GET')throw Error('Unexpected mutation '+p);
  await route.fulfill({json:d});
 });
 await page.goto('http://127.0.0.1:5174/tests/translationRetry.html');await page.evaluate(()=>import('/src/style.css'));
 await page.locator('.ads-sections label.el-radio-button').filter({hasText:'用户搜索词'}).click();
 const rows=page.locator('.ads-table .el-table__row'),row=i=>rows.filter({hasText:terms[i]});
 await expect(row(0).getByRole('button',{name:'添加否定',exact:true})).toBeEnabled();
 await expect(row(1).getByText('已添加否定商品',{exact:true})).toBeVisible();
 await expect(row(1).getByRole('button',{name:'已添加否定',exact:true})).toBeDisabled();
 await expect(row(2).getByText('已否精准',{exact:true})).toBeVisible();await expect(row(2).getByText('已否词组',{exact:true})).toBeVisible();
 await row(1).locator('.el-checkbox').click();await expect(page.getByRole('button',{name:'批量否定',exact:true})).toBeDisabled();
 await row(0).locator('.el-checkbox').click();await page.getByRole('button',{name:'批量否定',exact:true}).click();
 const dialog=page.getByRole('dialog',{name:'批量添加否定'});
 await expect(dialog.locator('.el-table__row')).toHaveCount(1);await expect(dialog).toContainText(terms[0]);await expect(dialog).not.toContainText(terms[1]);
 await dialog.getByRole('button',{name:'关闭',exact:true}).click();
 await row(0).locator('.el-checkbox').click();await row(1).locator('.el-checkbox').click();
 await row(0).getByRole('button',{name:'添加否定',exact:true}).click();await dialog.getByRole('button',{name:'添加并提交',exact:true}).click();
 await expect(row(0).getByText('已添加否定商品',{exact:true})).toBeVisible();await expect(row(0).getByRole('button',{name:'已添加否定',exact:true})).toBeDisabled();
 expect(writes).toHaveLength(1);expect(writes[0].items).toEqual([{text:terms[0],match:'ASIN'}]);
 await page.reload();await page.evaluate(()=>import('/src/style.css'));await page.locator('.ads-sections label.el-radio-button').filter({hasText:'用户搜索词'}).click();
 await expect(row(0).getByText('已添加否定商品',{exact:true})).toBeVisible();await expect(row(3).getByRole('button',{name:'添加否定',exact:true})).toBeEnabled();
 await page.screenshot({path:'docs/qa/ads-negative-product-markers.png',fullPage:true,animations:'disabled'});expect(errors).toEqual([]);
 console.log('PASS: product/keyword markers, duplicate action disabled, mixed bulk skips existing, confirmed submission auto-refresh, reload retains markers; mock APIs only.');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
