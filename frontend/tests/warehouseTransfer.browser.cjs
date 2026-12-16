const {chromium,expect}=require('@playwright/test');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'chrome'});
 try{
  const page=await browser.newPage({viewport:{width:1550,height:1000}});
  page.setDefaultTimeout(6000);
  const errors=[],writes=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/api/**',async route=>{
   const req=route.request(),path=new URL(req.url()).pathname;
   let data={};
   if(path==='/api/warehouse/options') data={warehouses:[{id:1,name:'深圳仓'},{id:2,name:'英国仓'}]};
   if(path==='/api/warehouse/stock'){
    const summary={available:writes.length?5:8,locked:2,pending:0,value:20};
    data={summary,total:1,rows:[{...summary,warehouse_id:1,warehouse_name:'深圳仓',product_id:9,code:'Cup',name:'纸杯',unit_cost:2,batches:1}]};
   }
   if(path==='/api/warehouse/transfers'){
    writes.push(req.postDataJSON());
    data={transfer_id:writes[0].request_id};
   }
   if(path==='/api/warehouse/logs') data={total:1,rows:[{kind:'out',quantity:3,cost:6,actor:'fixture',note:'调拨',detail:{allocations:[],transfer_id:writes[0].request_id,source_name:'深圳仓',destination_name:'英国仓'}}]};
   await route.fulfill({json:data});
  });
  await page.goto('http://127.0.0.1:5174/tests/listFilters.html?panel=warehouse');
  const button=name=>page.getByRole('button',{name,exact:true});
  await button('移库').click();
  const dialog=page.getByRole('dialog');
  await expect(button('确认移库')).toBeDisabled();
  await dialog.locator('.el-select').last().click();
  await expect(page.getByRole('option',{name:'深圳仓'})).toHaveCount(0);
  await page.getByRole('option',{name:'英国仓'}).click();
  await dialog.getByRole('spinbutton').fill('3');
  await dialog.locator('textarea').fill('调拨');
  await button('确认移库').click();
  await expect(dialog).toBeHidden();
  expect(writes).toHaveLength(1);
  expect(writes[0]).toMatchObject({warehouse_id:1,destination_id:2,product_id:9,quantity:3,note:'调拨'});
  await button('日志').click();
  await expect(dialog).toContainText('移出');
  await expect(dialog).toContainText('深圳仓 → 英国仓');
  await expect(dialog).toContainText(writes[0].request_id);
  expect(errors).toEqual([]);
  console.log('warehouse transfer passed');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
