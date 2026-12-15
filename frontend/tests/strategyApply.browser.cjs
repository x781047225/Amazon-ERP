// Run from repository root with Vite on port 5174; all API calls are mocked.
const {chromium,expect}=require('@playwright/test');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'chrome'});
 try {
 const page=await browser.newPage({viewport:{width:1600,height:1000}});
 page.setDefaultTimeout(10000);
 const templates=[],applications=[],bindings=[],errors=[];
 const campaigns=[{id:'c1',name:'圣诞-塑料饼干袋（手动）'},{id:'c2',name:'圣诞-塑料饼干袋（自动）'},{id:'c3',name:'Red Ribbon - Manual'}];
 const entityKind={state:'campaign',state_budget:'campaign',budget:'campaign',bid:'keyword',inventory:'ad'};
 const candidates=t=>campaigns.map(c=>({kind:entityKind[t.kind],id:c.id+'-'+t.kind,name:['state','state_budget','budget'].includes(t.kind)?c.name:'投放对象-'+c.id,campaign_id:c.id,campaign_name:c.name,current_bid:0.72,daily_budget:c.id==="c1"?3.5:c.id==="c2"?10:null}));
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/api/**',async route=>{
  const req=route.request(),u=new URL(req.url()),p=u.pathname,body=req.postDataJSON();let d;const b=body?.profiles?.[0]||body;
  if(p.endsWith('/strategies')&&req.method()==='GET')d={templates,bindings};
  else if(p.endsWith('/strategies')&&req.method()==='POST'){assert.equal(b.enabled,true);d={...b,id:String(templates.length+1),created_at:'2026-11-28T12:00:00Z',owner:'test'};templates.push(d)}
  else if(p.endsWith('/create/options'))d={campaigns,groups:[]};
  else if(p.endsWith('/strategy-options')){
   const t=templates.find(t=>t.id===u.searchParams.get('template_id'));
   // Deliberately include bound rows: the UI must also defend against stale candidates.
   d={rows:candidates(t)};
  }
  else if(p.endsWith('/apply-job')){
   const tid=p.split('/').at(-2),t=templates.find(t=>t.id===tid);
   for(const id of b.remove_binding_ids||[]){const row=bindings.find(v=>v.id===id&&v.template_id===tid&&v.profile_id===b.profile_id);assert(row);row.active=false}
   for(const e of b.entities){
    assert(!bindings.some(v=>v.active&&v.template_id===tid&&v.kind===e.kind&&v.entity_id===e.id));
    const row=candidates(t).find(r=>r.kind===e.kind&&r.id===e.id);assert(row);
    bindings.push({...row,id:'b'+bindings.length,entity_id:e.id,profile_id:b.profile_id,template_id:tid,active:true,runtime:{status:'waiting'}});
   }
   applications.push({p,b});d={id:'j'+applications.length,template_id:tid,status:'succeeded',total:b.entities.length};
  }
  else throw new Error('Unexpected API: '+req.method()+' '+p);
  await route.fulfill({json:d});
 });
 await page.goto('http://127.0.0.1:5174/tests/strategyApply.html');
 for(const [kind,name] of Object.entries({state:'分时状态',state_budget:'分时状态-预算',budget:'分时预算',bid:'分时竞价',inventory:'库存规则'})){
  await page.getByRole('button',{name:'添加策略'}).click();
  await page.getByRole('menuitem',{name,exact:true}).click();
  const form=page.getByRole('dialog',{name:'新增'+name+'模板'});
  await form.locator('input[maxlength="120"]').fill('测试-'+name);
  await form.locator('.el-select').first().click();
  await page.getByRole('option',{name:'UK',exact:true}).click();
  await page.getByRole('option',{name:'DE',exact:true}).click();
  await form.getByText('模板名称',{exact:true}).click();
  if(kind!=='inventory')await expect(form.locator('.beijing-preview')).toHaveCount(2);
  if(kind==='state_budget'){
   const before=templates.length;
   await form.getByRole('button',{name:'保存',exact:true}).click();await expect(form).toBeVisible();assert.equal(templates.length,before);
   await form.getByRole('spinbutton',{name:'预算条件金额',exact:true}).fill('5');
   await form.locator('.window .el-select').last().click();
   await expect(page.getByRole('option',{name:'小于等于 ≤',exact:true})).toBeVisible();
   await page.getByRole('option',{name:'大于等于 ≥',exact:true}).click();
   await expect(form).toContainText('条件不满足或时段外均保持现状');
   await page.screenshot({path:'docs/qa/strategy-state-budget-template.png',fullPage:true,animations:'disabled'});
  }
  await form.getByRole('button',{name:'保存',exact:true}).click();
  await expect(form).toBeHidden();
  if(kind==='state_budget'){
   assert.equal(templates.at(-1).config.windows[0].budget_amount,5);assert.equal(templates.at(-1).config.windows[0].budget_operator,'ge');
   const templateRow=page.locator('.strategy-panel>.el-table .el-table__body tr').filter({hasText:'测试-'+name});
   await templateRow.getByRole('button',{name:'修改',exact:true}).click();
   const editor=page.getByRole('dialog',{name:'编辑'+name+'模板'});
   await expect(editor.getByRole('spinbutton',{name:'预算条件金额',exact:true})).toHaveValue('5.00');
   await expect(editor.locator('.window .el-select').last()).toContainText('大于等于 ≥');
   await editor.getByRole('button',{name:'关闭',exact:true}).click();
  }
  const row=page.locator('.strategy-panel>.el-table .el-table__body tr').filter({hasText:'测试-'+name});
  await row.getByRole('button',{name:'应用',exact:true}).click();
  const dialog=page.getByRole('dialog',{name:'应用策略',exact:true}),left=dialog.locator('.available-pane'),right=dialog.locator('.applied-pane');
  const leftRows=left.locator('.el-table__body tr'),rightRows=right.locator('.el-table__body tr');
  const search=dialog.getByRole('textbox',{name:'广告活动关键词',exact:true}),query=left.getByRole('button',{name:'查询',exact:true}),submit=dialog.getByRole('button',{name:'确认应用',exact:true});
  await expect(leftRows).toHaveCount(6);await expect(rightRows).toHaveCount(0);
  const country=dialog.getByLabel('搜索应用国家'),amount=dialog.getByRole('spinbutton',{name:'筛选预算金额'});
  const chooseCountry=async text=>{
   await dialog.locator('.apply-filters .el-select').nth(1).click();await country.fill(text);
   await page.getByRole('option',{name:text==='德国'?'DE · 德国':'UK · 英国',exact:true}).click();await country.press('Escape');
  };
  const coords=await left.locator('.apply-search').evaluate(el=>Array.from(el.children,c=>c.getBoundingClientRect().top));
  assert.equal(new Set(coords).size,1);
  if(kind==='bid'){
   await expect(dialog.getByText('每日预算',{exact:true})).toHaveCount(0);
   await expect(dialog.getByText('当前竞价',{exact:true})).toHaveCount(2);
  }
  await chooseCountry('德国');await expect(leftRows).toHaveCount(3);
  await expect(leftRows.first()).toContainText(kind==='bid'?'0.72 EUR':'3.50 EUR');
  await chooseCountry('UK');await expect(leftRows).toHaveCount(6);
  await chooseCountry('德国');await expect(leftRows).toHaveCount(3);
  await expect(leftRows.first()).toContainText(kind==='bid'?'0.72 GBP':'3.50 GBP');
  await chooseCountry('英国');await expect(leftRows).toHaveCount(6);
  await chooseCountry('gb');await expect(leftRows).toHaveCount(3);
  await amount.fill('3.50');await amount.press('Enter');await expect(leftRows).toHaveCount(2);
  for(const [op,n] of [['>',1],['=',1],['<',0],['≤',1],['≥',2]]){
   await dialog.locator('.budget-filter .el-select').click();
   await page.getByRole('option',{name:op,exact:true}).click();
   await expect(leftRows).toHaveCount(n);
  }
  await dialog.getByText('清空筛选').click();await expect(leftRows).toHaveCount(6);await chooseCountry('UK');
  await search.fill('饼干');await expect(leftRows).toHaveCount(3);
  await query.click();await expect(leftRows).toHaveCount(2);
  await left.locator('.el-table__body label.el-checkbox').first().click();
  await expect(submit).toBeDisabled();
  await search.fill('does-not-exist');await query.click();
  await expect(leftRows).toHaveCount(0);await expect(submit).toBeDisabled();
  await search.fill('  手动   圣诞  ');await query.click();await expect(leftRows).toHaveCount(1);
  await search.fill('ＲＥＤ ribbon');await search.press('Enter');await expect(leftRows).toHaveCount(1);await expect(leftRows).toContainText('Red Ribbon');
  await search.fill('');await query.click();await expect(leftRows).toHaveCount(3);
  await search.fill('饼干');await query.click();await expect(leftRows).toHaveCount(2);
  const before=applications.length,add=left.getByRole('button',{name:'添加到右侧 →',exact:true});
  await left.locator('.el-table__header label.el-checkbox').click();
  await expect(submit).toBeDisabled();await add.click();
  await expect(rightRows).toHaveCount(2);await expect(leftRows).toHaveCount(0);await expect(submit).toBeEnabled();
  assert.equal(applications.length,before);await expect(rightRows.first()).toContainText('待添加');
  // Single removal of a pending addition is local and makes it selectable again.
  await rightRows.first().getByRole('button',{name:'移除',exact:true}).click();
  await expect(rightRows).toHaveCount(1);await expect(leftRows).toHaveCount(1);assert.equal(applications.length,before);
  await leftRows.first().locator('label.el-checkbox').click();await add.click();await submit.click();
  const reopen=async()=>{
   await expect(dialog).toBeHidden();
   await row.getByRole('button',{name:'应用',exact:true}).click();
   await chooseCountry('UK');
  }
  await reopen();
  await expect(rightRows).toHaveCount(2);await expect(submit).toBeDisabled();assert.equal(applications.length,before+1);
  assert.deepEqual(new Set(applications.at(-1).b.entities.map(e=>e.id)),new Set(['c1','c2'].map(c=>c+'-'+kind)));
  assert.deepEqual(applications.at(-1).b.remove_binding_ids,[]);
  // Query and bulk remove existing bindings, then cancel: no server writes.
  const rightSearch=right.getByRole('textbox',{name:'右侧对象关键词',exact:true});
  const rightQuery=right.getByRole('button',{name:'查询',exact:true});
  await rightSearch.fill('手动');await expect(rightRows).toHaveCount(2);await rightQuery.click();await expect(rightRows).toHaveCount(1);
  await right.locator('.el-table__header label.el-checkbox').click();
  await right.getByRole('button',{name:'批量移除',exact:true}).click();await expect(rightRows).toHaveCount(0);
  assert.equal(applications.length,before+1);await expect(submit).toBeEnabled();
  await dialog.getByRole('button',{name:'取消',exact:true}).click();await expect(dialog).toBeHidden();
  await row.getByRole('button',{name:'应用',exact:true}).click();await chooseCountry('UK');await expect(rightRows).toHaveCount(2);await expect(leftRows).toHaveCount(1);await expect(submit).toBeDisabled();
  if(kind==='bid')await expect(rightRows.first()).toContainText('0.72 GBP');
  else await expect(rightRows.filter({hasText:'3.50 GBP'})).toHaveCount(1);
  await amount.fill('9');await amount.press('Enter');await expect(rightRows).toHaveCount(1);
  await dialog.getByText('清空筛选').click();await expect(rightRows).toHaveCount(2);await expect(submit).toBeDisabled();
  await chooseCountry('UK');
  // Persist one removal and one addition together, only on final confirmation.
  await rightRows.first().getByRole('button',{name:'移除',exact:true}).click();
  await search.fill('Red');await query.click();await expect(leftRows).toHaveCount(1);
  await leftRows.first().locator('label.el-checkbox').click();await add.click();
  if(kind==='state'){await expect(rightRows.filter({hasText:'Red Ribbon'})).toContainText('待添加');await submit.hover();await page.screenshot({path:'docs/qa/strategy-staged-preview.png',fullPage:true,animations:'disabled'});}
  assert.equal(applications.length,before+1);await submit.click();await reopen();await expect(submit).toBeDisabled();
  assert.equal(applications.length,before+2);assert.equal(applications.at(-1).b.remove_binding_ids.length,1);
  assert.deepEqual(applications.at(-1).b.entities,[{kind:entityKind[kind],id:'c3-'+kind}]);
  await expect(rightRows).toHaveCount(2);
  await right.locator('.el-table__header label.el-checkbox').click();await right.getByRole('button',{name:'批量移除',exact:true}).click();
  await submit.click();await reopen();await expect(rightRows).toHaveCount(0);await expect(submit).toBeDisabled();
  assert.equal(applications.at(-1).b.entities.length,0);assert.equal(applications.at(-1).b.remove_binding_ids.length,2);
  await dialog.getByRole('button',{name:'取消',exact:true}).click();await expect(dialog).toBeHidden();
  console.log('PASS '+name+': staged addition, single/bulk removal, right search, cancel, atomic confirm, no duplicates');
 }
 assert.equal(applications.length,15);assert.deepEqual(errors,[]);
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
