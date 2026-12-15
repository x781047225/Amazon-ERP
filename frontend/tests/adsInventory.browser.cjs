const {chromium,expect}=require('@playwright/test');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const bindings=[],writes=[];let job;
 const page=await browser.newPage({viewport:{width:1800,height:1000}}),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/api/**',async route=>{
  const url=new URL(route.request().url()),p=url.pathname;let d={};
  if(p.endsWith('/profiles'))d={profiles:[{id:'test',account:'Demo',country:'UK',currency:'GBP',account_type:'seller'}]};
  else if(p.endsWith('/workspace'))d={rows:[{id:'a1',key:'a1',kind:'ad',name:'Demo SKU',sku:'Demo SKU',asin:'B0TEST0003',profile_id:'test',campaign_id:'c1',currency:'GBP',stock_total:52,available:39,receiving:11,processing:2,inbound:2,shipped:289,inventory_synced_at:'2026-12-02T16:03:15Z'}],total:1,currency:'GBP',metrics_ready:true};
  else if(p.endsWith('/jobs'))d=[];
  else if(p.endsWith('/campaign-refresh'))d={status:'succeeded'};
  else if(p.endsWith('/strategies'))d={templates:[{id:'t1',name:'测试策略',country:'UK',kind:'state',enabled:true,config:{},created_at:'2026-12-01T00:00:00Z'}],bindings};
  else if(p.endsWith('/create/options'))d={campaigns:[],groups:[]};
  else if(p.endsWith('/strategy-options'))d={rows:[{kind:'campaign',id:'same-id',name:'活动-'+url.searchParams.get('profile_id')}]};
  else if(p.endsWith('/strategy-apply-jobs'))d={rows:job?[job]:[]};
  else if(p.endsWith('/apply-job')){
    const body=route.request().postDataJSON(),changes=body.profiles||[body];writes.push(changes);
    for(const c of changes){
      for(const id of c.remove_binding_ids)bindings.find(b=>b.id===id).active=false;
      for(const e of c.entities)bindings.push({id:'binding-'+bindings.length,template_id:'t1',profile_id:c.profile_id,entity_id:e.id,kind:e.kind,name:'活动-'+c.profile_id,active:true,runtime:{}});
    }
    job=d={id:'job'+writes.length,template_id:'t1',name:'测试策略',total:3,checked:0,status:'queued'};
  }
  await route.fulfill({json:d});
 });
 await page.goto('http://127.0.0.1:5174/tests/translationRetry.html');
 await page.locator('.ads-sections label.el-radio-button').filter({hasText:/^广告$/}).click();
 const stock=page.locator('.el-table__body').getByText('52',{exact:true});await expect(stock).toBeVisible();await stock.hover();
 await expect(page.getByRole('tooltip').filter({hasText:'FBA可售 39 + 接收中 11 + 入库中 2；不含在途、待调仓'})).toBeVisible();
 await page.screenshot({path:'docs/qa/ads-stock-corrected.png',fullPage:true,animations:'disabled'});
 await page.goto('http://127.0.0.1:5174/tests/adsInventory.html');
 await page.getByRole('button',{name:'应用',exact:true}).click();
 const dialog=page.getByRole('dialog',{name:'应用策略',exact:true}),left=dialog.locator('.available-pane'),right=dialog.locator('.applied-pane');
 const leftRows=left.locator('.el-table__body tr'),rightRows=right.locator('.el-table__body tr');
 const store=dialog.locator('.apply-filters .el-select').first(),confirm=dialog.getByRole('button',{name:'确认应用',exact:true});
 await expect(dialog.locator('.apply-filters .el-select')).toHaveCount(3);
 await expect(dialog.getByPlaceholder('筛选结果：名称 / ASIN / SKU')).toHaveCount(0);
 await expect(leftRows).toHaveCount(2);
 await left.locator('.el-table__header label.el-checkbox').click();await left.getByRole('button',{name:'添加到右侧 →',exact:true}).click();
 await expect(rightRows).toHaveCount(2);await expect(leftRows).toHaveCount(0);
 await store.click();await page.getByRole('option',{name:'Other',exact:true}).click();
 await expect(leftRows).toHaveCount(1);await expect(rightRows).toHaveCount(2);
 await leftRows.first().locator('label.el-checkbox').click();await left.getByRole('button',{name:'添加到右侧 →',exact:true}).click();
 await expect(rightRows).toHaveCount(3);if(writes.length)throw Error('saved before final confirmation');
 await confirm.click();await expect(dialog).toBeHidden();
 if(writes.length!==1||writes[0].length!==3)throw Error('not one atomic cross-account request');
 await page.getByRole('button',{name:'查看后台任务'}).click()
 await expect(page.getByText('排队中',{exact:true})).toBeVisible()
 job.status='running';job.checked=2
 await page.getByText('刷新结果',{exact:true}).click()
 await expect(page.getByText(/已核对 2 \/ 3/)).toBeVisible()
 job.status='succeeded';job.checked=3
 await page.reload();await page.getByRole('button',{name:'应用',exact:true}).click();
 await expect(rightRows).toHaveCount(3);await expect(leftRows).toHaveCount(0);
 await expect(rightRows.filter({hasText:'活动-111'})).toContainText('已应用');
 await expect(dialog.getByRole('button',{name:'取消',exact:true})).toBeEnabled();
 await page.screenshot({path:'docs/qa/strategy-cross-account-reopened.png',fullPage:true,animations:'disabled'});
 // Query and remove across shops, without changing server state until confirmation.
 await right.getByRole('textbox',{name:'右侧对象关键词',exact:true}).fill('活动-222');
 await right.getByRole('button',{name:'查询',exact:true}).click();await expect(rightRows).toHaveCount(1);
 await rightRows.first().getByRole('button',{name:'移除',exact:true}).click();await expect(leftRows).toHaveCount(1);
 await right.getByRole('textbox',{name:'右侧对象关键词',exact:true}).fill('');await right.getByRole('button',{name:'查询',exact:true}).click();
 await right.locator('.el-table__header label.el-checkbox').click();await right.getByRole('button',{name:'批量移除',exact:true}).click();
 await expect(rightRows).toHaveCount(0);if(writes.length!==1)throw Error('removal saved prematurely');
 await confirm.click();await expect(dialog).toBeHidden();
 job.status='succeeded';job.checked=3;await page.reload();await page.getByRole('button',{name:'应用',exact:true}).click();
 await expect(rightRows).toHaveCount(0);await expect(leftRows).toHaveCount(2);
 if(errors.length)throw Error(errors.join('\n'));
 console.log('PASS: inventory 52 and tooltip processing 2 exclude shipped 289; cross-profile/store additions saved atomically, reload restores saved list, left excludes bindings, cross-store removal persisted. All APIs mocked.');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
