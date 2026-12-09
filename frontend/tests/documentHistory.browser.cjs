const {chromium,expect}=require('@playwright/test');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const page=await browser.newPage({viewport:{width:1700,height:1100}}),errors=[],writes=[];
 page.on('pageerror',e=>errors.push(e.message));
 const old='2023-11-01T01:30:00Z',recorded='2026-12-09T01:00:00Z';let historical=true,failLabels=false;let editedTimes=null;
 const times={created_at:old,arrived_at:'2023-11-15T07:00:00Z'},shipTimes={created_at:old,planned_ship_date:'2023-11-10',shipped_at:'2023-11-12T02:00:00Z',fba_shipment_id:'FBA-HISTORY-001'};
 const planLine={id:1,product_id:1,store:'Demo',country:'UK',channel:'sea',warehouse_id:1,warehouse_name:'测试仓',quantity:10,revision:1,code:'GM-HISTORY',name:'历史测试商品',created_at:old,created_by:'operator',buyer:'operator',note:'',status:'pending',shipping_quantity:0};
 const order={...planLine,id:2,historical:true,arrived_at:'2023-11-05T02:00:00Z',number:'PO-HISTORY',status:'arrived',received:10,unit_cost:2,extra_cost:0,goods_value:20,received_value:20,planned_quantity:0,expected_date:'2023-11-12',supplier:'测试供应商',plan_batch_codes:[],allocations:[]};
 const task={id:3,number:'PL-HISTORY',title:'历史发货计划',store:'Demo',country:'UK',channel:'sea',warehouse_id:1,warehouse_name:'测试仓',ship_date:'2023-11-10',status:'packed',items:[],source:'manual',source_refs:{historical_fba_id:'FBA-HISTORY-001'},historical_fba_id:'FBA-HISTORY-001',revision:2,packing_id:4,created_at:old,actor:'operator',quantity:10,packed:10,boxes:1,remaining:0,lock_inventory:false,locked:0,packing_history:[{id:4,filename:'历史装箱单.xlsx',actor:'operator',created_at:old}]};
 await page.route('**/api/**',async route=>{
  const req=route.request(),u=new URL(req.url()),p=u.pathname;if(req.method()!=='GET')writes.push(p);let data={};
  if(p==='/api/document-tags/purchase_order/2'&&req.method()==='POST'){
   editedTimes=req.postDataJSON();order.created_at=editedTimes.created_at;order.arrived_at=editedTimes.arrived_at;
   await route.fulfill({json:{historical:true,revision:23}});return;
  }
  if(p.startsWith('/api/document-tags/')){
   if(failLabels){await route.fulfill({status:403,json:{detail:'接口尚未授权'}});return}
   const kind=p.split('/')[3],business=kind==='shipping_plan'?shipTimes:kind==='purchase_order'?times:{created_at:old};
   if(p.endsWith('/logs'))data={total:historical?1:0,rows:historical?[{id:22,created_at:recorded,actor:'operator',title:'历史导入 / 时间补录',detail:{historical:true,business_times:business}}]:[]};
   else data={rows:Object.fromEntries(u.searchParams.get('keys').split(',').map(key=>[key,{historical:historical&&key!=='5',tags:historical&&key!=='5'?['历史']:[],revision:22,business_times:kind==='purchase_order'?{created_at:order.created_at,arrived_at:order.arrived_at}:business}]))};
  }else if(p==='/api/procurement/options'||p==='/api/shipping/options')data={stores:['Demo'],warehouses:[{id:1,name:'测试仓',store:'Demo'}],buyers:[],countries:{UK:'英国'},channels:{sea:'海运'}};
  else if(p==='/api/procurement/plans')data={total:1,rows:[{...planLine,id:'PP-HISTORY',batch_code:'PP-HISTORY',children:[planLine],products:[planLine],product_count:1}]};
  else if(p==='/api/procurement/orders')data={total:2,rows:[{...order,historical},{...order,id:7,code:'GM-SECOND',created_at:'2023-10-20T02:00:00Z',arrived_at:'2023-11-04T02:00:00Z',historical},{...order,id:5,number:'PO-NORMAL',created_at:recorded,arrived_at:null,historical:false}]};
  else if(p==='/api/procurement/orders/2/logs')data={total:2,rows:[3,5].map((day,index)=>({id:30+index,created_at:recorded,actor:'operator',kind:'received',product_code:'GM-HISTORY',detail:{received_delta:5,before:{status:'waiting',received:index*5,unit_cost:2,extra_cost:0},request:{status:index?'arrived':'waiting',received:(index+1)*5,unit_cost:2,extra_cost:0,arrived_at:`2023-11-0${day}T02:00:00Z`}}}))};
  else if(p.endsWith('/logs'))data={rows:[],total:0};
  else if(p==='/api/shipping')data={rows:[task],total:1};
  else if(p==='/api/shipping/3/detail')data=task;
  else if(p==='/api/logistics/channels')data=[];
  else if(p==='/api/logistics/options')data={countries:{UK:'英国'},channels:['海运']};
  else if(p==='/api/logistics/settlements')data={rows:[{id:6,shipment_id:'FBA-HISTORY-001',store:'Demo',status:'unsettled',channel:{name:'测试货代',country:'UK',channel:'海运',currency:'GBP'},total:20}],total:1};
  await route.fulfill({json:data});
 });
 const tags=where=>where.locator('.document-history .el-tag');
 async function assertInline(row){
  const header=row.locator('.history-heading').first(),id=await header.locator('button').first().boundingBox(),tag=await header.locator('.el-tag').boundingBox();
  expect(id).toBeTruthy();expect(tag).toBeTruthy();expect(tag.x).toBeGreaterThanOrEqual(id.x+id.width);
  expect(Math.abs((tag.y+tag.height/2)-(id.y+id.height/2))).toBeLessThan(3);
 }

 async function close(){await page.getByRole('dialog').getByRole('button',{name:'Close this dialog'}).click();await expect(page.getByRole('dialog')).toBeHidden()}
 await page.goto('http://127.0.0.1:5174/tests/documentHistory.html');
 await expect(tags(page)).toHaveCount(1);await page.getByRole('button',{name:'日志',exact:true}).click();
 await expect(page.getByRole('dialog')).toContainText('历史导入 / 时间补录');await expect(page.getByRole('dialog')).toContainText('2023/11/1');await expect(page.getByRole('dialog')).toContainText('2026/12/9');await close();
 await page.getByText('采购单',{exact:true}).first().click();
 await expect(tags(page)).toHaveCount(1);
 await expect(page.locator('.el-table__row').filter({hasText:'PO-NORMAL'}).locator('.document-history .el-tag,.document-history small,.history-note')).toHaveCount(0);
 const historyOrder=page.locator('.el-table__row').filter({hasText:'PO-HISTORY'});
 await assertInline(historyOrder);await page.screenshot({path:'docs/qa/history-inline-purchase.png',animations:'disabled'});
 await expect(historyOrder).not.toContainText('实际到货时间');await expect(historyOrder).not.toContainText('原创建时间');await expect(page.getByRole('columnheader',{name:'创建时间',exact:true})).toHaveCount(0);await expect(historyOrder).not.toContainText('2023/11/1');
 await historyOrder.getByRole('button',{name:'PO-HISTORY',exact:true}).click();
 const children=page.locator('.purchase-order-details'),first=children.locator('.el-table__row').filter({hasText:'GM-HISTORY'}),second=children.locator('.el-table__row').filter({hasText:'GM-SECOND'});
 await expect(children.getByRole('columnheader',{name:'创建时间',exact:true})).toBeVisible();await expect(children.getByRole('columnheader',{name:'到货时间',exact:true})).toBeVisible();
 await expect(first).toContainText('2023/11/1 09:30:00');await expect(first).toContainText('2023/11/5 10:00:00');await expect(second).toContainText('2023/10/20 10:00:00');await expect(second).toContainText('2023/11/4 10:00:00');
 await first.getByRole('button',{name:'修改时间',exact:true}).click();
 const timeDialog=page.getByRole('dialog');await expect(timeDialog).toContainText('修改历史明细时间');
 await timeDialog.getByPlaceholder('创建时间',{exact:true}).fill('2022-01-01 09:00:00');await timeDialog.getByPlaceholder('创建时间',{exact:true}).press('Tab');
 await timeDialog.getByPlaceholder('到货时间',{exact:true}).fill('2022-01-05 10:00:00');await timeDialog.getByPlaceholder('到货时间',{exact:true}).press('Tab');
 await timeDialog.getByRole('button',{name:'保存时间',exact:true}).click();await expect(timeDialog).toBeHidden();
 expect(editedTimes).toEqual({historical:true,revision:22,created_at:'2022-01-01T09:00:00+08:00',arrived_at:'2022-01-05T10:00:00+08:00'});
 // Refresh may collapse the expanded group; reopen when needed.
 if(!await children.isVisible())await historyOrder.getByRole('button',{name:'PO-HISTORY',exact:true}).click();
 await expect(first).toContainText('2022/1/1 09:00:00');await expect(first).toContainText('2022/1/5 10:00:00');await expect(second).toContainText('2023/11/4 10:00:00');
 await page.setViewportSize({width:2500,height:1100});await page.screenshot({path:'docs/qa/history-line-times.png',animations:'disabled'});
 await historyOrder.getByRole('button',{name:'PO-HISTORY',exact:true}).click();
 await historyOrder.getByRole('button',{name:'日志',exact:true}).click();await expect(page.getByRole('dialog')).toContainText('历史导入 / 时间补录');await expect(page.getByRole('dialog')).toContainText('本次实际到货时间：2023/11/3 10:00:00');await expect(page.getByRole('dialog')).toContainText('本次实际到货时间：2023/11/5 10:00:00');
 await expect(tags(page.getByRole('dialog')).first()).toBeVisible();await page.screenshot({path:'docs/qa/history-purchase-log.png',animations:'disabled'});await close();
 historical=false;await page.getByRole('button',{name:'刷新列表',exact:true}).click();await expect(tags(page)).toHaveCount(0);historical=true;
 await page.goto('http://127.0.0.1:5174/tests/documentHistory.html?panel=shipping');
 await expect(tags(page)).toHaveCount(1);await expect(page.getByText('FBA-HISTORY-001',{exact:true})).toBeVisible();
 await expect(page.locator('.document-history')).not.toContainText('计划发货日期');await expect(page.locator('.document-history')).not.toContainText('实际发货时间');
 await assertInline(page.locator('.el-table__row').filter({hasText:'PL-HISTORY'}));
 await page.getByRole('button',{name:'PL-HISTORY',exact:true}).click();await expect(tags(page.getByRole('dialog'))).toHaveCount(2);await expect(page.getByRole('dialog')).toContainText('历史装箱单.xlsx');
 await expect(tags(page.getByRole('dialog')).first()).toBeVisible();await page.screenshot({path:'docs/qa/history-shipping-packing.png',animations:'disabled'});await close();
 await page.getByRole('button',{name:'日志',exact:true}).click();await expect(tags(page.getByRole('dialog'))).toHaveCount(2);await close();
 await page.goto('http://127.0.0.1:5174/tests/documentHistory.html?panel=logistics');await page.getByText('结算中心',{exact:true}).click();await expect(tags(page)).toHaveCount(1);
 await page.getByRole('button',{name:'日志',exact:true}).click();await expect(page.getByRole('dialog')).toContainText('历史导入 / 时间补录');
 await close();
 // Normal documents have no label, metadata block or history-log decoration in every panel.
 historical=false;
 for(const panel of ['', 'shipping', 'logistics']){
  await page.goto('http://127.0.0.1:5174/tests/documentHistory.html?panel='+panel);
  if(panel==='logistics')await page.getByText('结算中心',{exact:true}).click();
  await expect(page.getByRole('button',{name:'日志',exact:true}).first()).toBeVisible();
  await expect(tags(page)).toHaveCount(0);await expect(page.locator('.document-history .el-tag,.document-history small,.history-note')).toHaveCount(0);
  await page.getByRole('button',{name:'日志',exact:true}).first().click();
  await expect(page.getByRole('dialog').locator('.document-history .el-tag,.document-history small,.history-note')).toHaveCount(0);await close();
 }
 // Old backend / unavailable metadata must not put warning text beside every ordinary document.
 failLabels=true;
 await page.goto('http://127.0.0.1:5174/tests/documentHistory.html');
 await expect(page.getByRole('button',{name:'PP-HISTORY',exact:true})).toBeVisible();
 await expect(page.locator('.history-error')).toHaveCount(0);await expect(tags(page)).toHaveCount(0);
 await page.getByRole('button',{name:'日志',exact:true}).click();
 await expect(page.getByRole('dialog').locator('.history-error')).toBeVisible();
 failLabels=false;historical=true;
 await page.getByRole('dialog').locator('.history-error').click();
 await expect(tags(page.getByRole('dialog'))).toHaveCount(1);await expect(page.getByRole('dialog').locator('.history-error')).toHaveCount(0);
 expect(errors).toEqual([]);expect(writes).toEqual(['/api/document-tags/purchase_order/2']);
 console.log('PASS: five document badges, normal-order exclusion, refreshed label removal, original dates vs real audit dates, FBA association and packing history, procurement/shipping/settlement logs; mocked per-line time edit, independent sibling dates, no parent dates.');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
