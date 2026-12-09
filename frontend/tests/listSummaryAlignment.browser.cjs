const {chromium,expect}=require('@playwright/test');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const page=await browser.newPage({viewport:{width:1500,height:900}}),errors=[];page.on('pageerror',e=>errors.push(e.message));page.setDefaultTimeout(10000);
 let empty=false;
 const item={id:1,product_id:1,code:'DEMO-001',name:'测试商品',sku:'TEST-SKU',quantity:10,packed:6,fnsku:'X000000001'};
 await page.route('**/api/**',async route=>{const req=route.request(),u=new URL(req.url()),p=u.pathname;expect(req.method()).toBe('GET');let json={};
  if(p.endsWith('/options'))json={stores:['DemoStoreA'],warehouses:[{id:1,name:'测试仓'}],countries:{UK:'英国'},channels:{sea:'海运'},markets:['UK']};
  else if(p==='/api/warehouse/stock')json={rows:empty?[]:[{...item,warehouse_id:1,warehouse_name:'测试仓',store:'DemoStoreA',available:10,locked:2,pending:3,unit_cost:2,value:24,batches:1}],total:empty?0:60,summary:empty?{available:0,locked:0,pending:0,value:0}:{available:7753,locked:21,pending:50,value:56025.74}};
  else if(p==='/api/shipping')json={rows:empty?[]:[{...item,id:1,number:'PL-DEMO',store:'DemoStoreA',country:'UK',channel:'sea',warehouse_name:'测试仓',warehouse_id:1,status:'packed',inventory_status:'unlocked',source:'manual',source_refs:{},revision:1,items:[item],packing_id:1,boxes:1,remaining:4,ship_date:'2026-12-10',created_at:'2026-12-10T00:00:00Z'}],total:empty?0:60,summary:empty?{documents:0,quantity:0,packed:0,boxes:0}:{documents:60,quantity:1234,packed:987,boxes:56}};
  else if(p==='/api/fba/shipments')json={shipments:empty?[]:[{id:1,shipment_id:'FBA-DEMO',store:'DemoStoreA',name:'测试货件',status:'SHIPPED',destination_country:'GB',preview_items:[],markets:['UK'],shipped:10,received:8,remaining:2,over_received:0,decreased:0,item_count:1,tracking_codes:[]}],total:empty?0:60,summary:empty?{shipped:0,received:0,remaining:0,over_received:0,difference:0,unknown:0}:{shipped:350407,received:253157,remaining:97260,over_received:10,difference:97250,unknown:0}};
  else if(p==='/api/fba/jobs')json=[];
  else if(p==='/api/logistics/status')json={documents:[],settlements:[]};
  else if(p.startsWith('/api/document-tags/'))json={rows:{}};
  else throw Error('Unexpected API '+p);
  await route.fulfill({json});
 });
 async function verify(table,values){
  const headers=table.locator(':scope > .el-table__inner-wrapper > .el-table__header-wrapper th'),footer=table.locator(':scope > .el-table__inner-wrapper > .el-table__footer-wrapper');
  await expect(footer).toHaveClass(/erp-page-summary/);const names=(await headers.allTextContents()).map(t=>t.trim());
  for(const [label,value]of values){const i=names.indexOf(label);expect(i,label).toBeGreaterThan(-1);await expect(footer.locator('td').nth(i)).toHaveText(value);await expect.poll(async()=>{const a=await headers.nth(i).boundingBox(),b=await footer.locator('td').nth(i).boundingBox();return Math.max(Math.abs(a.x-b.x),Math.abs(a.width-b.width))},{message:label+' alignment'}).toBeLessThan(2);}
  const pager=page.locator('.erp-page-pagination'),a=await footer.boundingBox(),b=await pager.boundingBox();expect(Math.abs(a.y+a.height-b.y)).toBeLessThan(2);expect(b.y+b.height).toBeCloseTo(900,0);
 }
 const cases=[['warehouse','WarehousePanel/table-1',[['可用量','7,753'],['可用锁定量','21'],['待到货量','50'],['货值 (¥)','56,025.74'],['采购单价 (¥)','']]],['shipping','ShippingPanel/table-1',[['计划数量','1,234'],['已装箱数量','987 / 56 箱']]],['fba','FbaPanel/table-1',[['申报','350,407'],['已接收','253,157'],['未接收','97,260'],['超收','10'],['差异','97,250']]]];
 for(const [panel,key,values]of cases){
  empty=false;await page.goto('http://127.0.0.1:5174/tests/listFilters.html?panel='+panel);const table=page.locator(`[data-width-key="${key}"]`);await expect(table.locator('.el-table__row').first()).toBeVisible();await expect(table.locator(':scope > .el-loading-mask')).toBeHidden();await verify(table,values);
  const body=table.locator(':scope > .el-table__inner-wrapper > .el-table__body-wrapper .el-scrollbar__wrap'),footer=table.locator('.erp-page-summary');
  await body.evaluate(e=>e.scrollLeft=600);await expect.poll(()=>footer.evaluate(e=>e.scrollLeft)).toBe(await body.evaluate(e=>e.scrollLeft));await verify(table,values);
  await footer.evaluate(e=>e.scrollLeft=0);await expect.poll(()=>body.evaluate(e=>e.scrollLeft)).toBe(0);
  const header=table.locator(':scope > .el-table__inner-wrapper > .el-table__header-wrapper th').filter({hasText:values[0][0]}).first();
  await body.evaluate(e=>e.scrollLeft=400);await expect.poll(()=>footer.evaluate(e=>e.scrollLeft)).toBe(await body.evaluate(e=>e.scrollLeft));await page.waitForTimeout(150);const before=await header.boundingBox();await page.mouse.move(before.x+before.width/2,before.y+before.height/2);await page.mouse.move(before.x+before.width-2,before.y+before.height/2,{steps:5});await page.mouse.down();await page.mouse.move(before.x+before.width+58,before.y+before.height/2,{steps:8});await page.mouse.up();await expect.poll(async()=>(await header.boundingBox()).width).toBeGreaterThan(before.width+40);await verify(table,values);
  await page.screenshot({path:`../docs/${panel}-aligned-summary.png`});
  empty=true;await page.getByRole('button',{name:panel==='warehouse'?'刷新库存':panel==='shipping'?'刷新列表':'查询',exact:true}).click();await expect(table.locator('.el-table__row')).toHaveCount(0);
  await verify(table,values.map(([label,value])=>[label,value===''?'':panel==='shipping'&&label==='已装箱数量'?'0 / 0 箱':label==='货值 (¥)'?'0.00':'0']));
 }
 expect(errors).toEqual([]);console.log('PASS: warehouse/shipping/FBA cross-page totals aligned per column, no unit-price sum, bidirectional horizontal scrolling, resized columns, fixed compact pagination, empty totals; no writes.');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
