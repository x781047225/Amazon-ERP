// Run from repository root with Vite on port 5174; all API calls are mocked.
const {chromium,expect}=require('@playwright/test');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'chrome'});
 try {
 const page=await browser.newPage({viewport:{width:1600,height:1000}});
 page.setDefaultTimeout(10000);
 const templates=[],applications=[],errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/api/**',async route=>{
  const req=route.request(),u=new URL(req.url()),p=u.pathname,b=req.postDataJSON();let d;
  if(p.endsWith('/strategies')&&req.method()==='GET')d={templates,bindings:[]};
  else if(p.endsWith('/strategies')&&req.method()==='POST'){assert.equal(b.enabled,true);d={...b,id:String(templates.length+1),created_at:'2026-11-28T12:00:00Z',owner:'test'};templates.push(d)}
  else if(p.endsWith('/create/options'))d={campaigns:[{id:'c1',name:'测试广告活动'}],groups:[]};
  else if(p.endsWith('/strategy-options')){
   const t=templates.find(t=>t.id===u.searchParams.get('template_id'));
   const kind={state:'campaign',budget:'campaign',bid:'keyword',inventory:'ad'}[t.kind];
   d={rows:[{kind,id:'entity-'+t.kind,name:'测试对象',campaign_name:'测试广告活动'}]};
  }
  else if(p.endsWith('/apply')){applications.push({p,b});d={applied:1}}
  else throw new Error('Unexpected API: '+req.method()+' '+p);
  await route.fulfill({json:d});
 });
 await page.goto('http://127.0.0.1:5174/tests/strategyApply.html');
 for(const [kind,name] of Object.entries({state:'分时状态',budget:'分时预算',bid:'分时调价',inventory:'库存规则'})){
  await page.getByRole('button',{name:'添加策略'}).click();
  await page.getByRole('menuitem',{name,exact:true}).click();
  const form=page.getByRole('dialog',{name:'新增'+name+'模板'});
  await form.locator('input[maxlength="120"]').fill('测试-'+name);
  await form.locator('.el-select').first().click();
  await page.getByRole('option',{name:'UK',exact:true}).click();
  await form.getByRole('button',{name:'保存',exact:true}).click();
  await expect(form).toBeHidden();
  const row=page.locator('.el-table__body tr').filter({hasText:'测试-'+name});
  await expect(row.getByRole('button',{name:'应用',exact:true})).toBeEnabled();
  assert.equal(applications.length,Object.keys({state:0,budget:1,bid:2,inventory:3}).indexOf(kind));
  await row.getByRole('button',{name:'应用',exact:true}).click();
  const apply=page.getByRole('dialog',{name:'应用策略',exact:true});
  await expect(apply.getByText('测试对象',{exact:true})).toBeVisible();
  await expect(apply.getByRole('button',{name:'确认应用',exact:true})).toBeDisabled();
  await apply.locator('.el-table__body label.el-checkbox').first().click();
  await apply.getByRole('button',{name:'确认应用',exact:true}).click();
  await expect(apply).toBeHidden();
  assert.deepEqual(applications.at(-1).b,{profile_id:'test',entities:[{kind:{state:'campaign',budget:'campaign',bid:'keyword',inventory:'ad'}[kind],id:'entity-'+kind}]});
  console.log('PASS '+name+': create enabled, apply selectable, explicit selection submitted');
 }
 await expect(page.getByText('策略后台尚未启用',{exact:false})).toHaveCount(0);
 assert.equal(applications.length,4);assert.deepEqual(errors,[]);
 await page.screenshot({path:'docs/qa/strategy-default-apply.png',fullPage:true});
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
