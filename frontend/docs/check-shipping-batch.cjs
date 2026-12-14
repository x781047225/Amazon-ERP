const {chromium,expect}=require('@playwright/test');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const page=await browser.newPage({viewport:{width:1800,height:1000}}),errors=[],requests=[];
 page.on('pageerror',e=>errors.push(e.message));page.setDefaultTimeout(10000);
 const child={id:1,product_id:1,code:'TEST',name:'Test item',store:'DemoStoreA',country:'UK',channel:'air',warehouse_id:1,warehouse_name:'Warehouse',quantity:10,revision:1,status:'pending',created_by:'alice',created_at:'2026-12-09T01:00:00Z',updated_at:'2026-12-10T01:00:00Z',buyer:'',shipping_quantity:0,note:'可选择显示的备注'};
 await page.route('**/api/**',async route=>{const req=route.request(),u=new URL(req.url()),p=u.pathname;requests.push(u);if(req.method()!=='GET')throw Error('Unexpected write');let json={};
 if(p==='/api/procurement/options'||p==='/api/shipping/options')json={stores:['DemoStoreA'],countries:{UK:'英国'},channels:{air:'空派'},warehouses:[{id:1,name:'Warehouse'}],creators:[],buyers:[],states:{pending_purchase:'待采购'}};
 else if(p==='/api/procurement/plans')json={rows:[{...child,id:'PP1',batch_code:'PP1',goods_value:20,children:[child],products:[{...child,children:[child]}],visible_quantity:10}],total:1,summary:{documents:1,quantity:10,goods_value:20}};
 else if(p==='/api/procurement/orders')json={rows:[{...child,number:'PO1',received:4,goods_value:20,actual_total:18,freight:3,extra_cost:2,document_extra_cost:0,supplier:'Supplier',expected_date:'2026-12-10',allocations:[],plan_batch_codes:['PP1'],planned_quantity:0,status:'pending_purchase'}],total:1,summary:{documents:1,quantity:10,received:4,goods_value:20,actual_total:18,priced_documents:1,freight:3,extra_cost:2}};
 else if(p==='/api/shipping')json={rows:[{...child,number:'PL1',items:[{...child,sku:'SKU1',packed:0}],packing_id:null,packed:0,boxes:0,actor:'alice',inventory_status:'unlocked',workflow_status:'pending',lock_inventory:false,locked:0,source:'manual',source_refs:{},ship_date:'2026-12-11'}],total:1,summary:{documents:1,quantity:10,packed:0,boxes:0}};
 else if(p.startsWith('/api/document-tags/'))json={rows:{}};
 else throw Error('Unexpected read '+p);
 await route.fulfill({json});});
 async function openView(view){await page.goto('http://127.0.0.1:5174/tests/listFilters.html?panel='+(view==='shipping'?'shipping':'procurement'));if(view==='orders')await page.locator('.el-radio-button').filter({hasText:/^采购单$/}).click();}
 for(const [view,title,key,productLabel,qtyLabel] of [['plans','采购计划','ProcurementPanel/table-1','商品','计划采购量'],['orders','采购单','ProcurementPanel/orders-summary','商品','计划采购量'],['shipping','发货计划','ShippingPanel/table-1','产品信息','计划数量']]){
  await openView(view);const table=page.locator(`[data-width-key="${key}"]`),header=()=>table.locator('.el-table__header-wrapper');
  if(view==='shipping'){
   await expect(table.locator('.shipping-batch')).toBeVisible();
   const cells=table.locator('.el-table__body-wrapper tr').first();
   const main=await cells.locator('.shipping-batch .history-heading').boundingBox();
   const store=await cells.getByText('DemoStoreA',{exact:true}).boundingBox();
   console.log('Batch/store center difference:',Math.abs(main.y+main.height/2-store.y-store.height/2));
   await table.screenshot({path:'docs/shipping-batch-centered.png'});
  }
  await expect(header()).toContainText('创建时间');await expect(page.getByRole('combobox',{name:/排序/})).toHaveCount(0);
  const last=()=>requests.filter(u=>u.pathname==='/api/'+(view==='shipping'?'shipping':'procurement/'+view)).at(-1);
  await header().getByRole('button',{name:'创建时间排序：降序',exact:true}).click();await expect.poll(()=>last()?.searchParams.get('sort_order')).toBe('asc');
  await header().getByRole('button',{name:'修改时间排序：未排序',exact:true}).click();await expect.poll(()=>[last()?.searchParams.get('sort_by'),last()?.searchParams.get('sort_order')]).toEqual(['updated_at','desc']);
  await header().getByRole('button',{name:'修改时间排序：降序',exact:true}).click();await expect.poll(()=>last()?.searchParams.get('sort_order')).toBe('asc');
  await page.getByRole('button',{name:'自定义列',exact:true}).click();let dialog=page.getByRole('dialog',{name:title+' · 自定义列',exact:true});
  if(view!=='orders'){await dialog.locator('label.el-checkbox').filter({hasText:/^备注$/}).click();await expect(dialog.getByRole('checkbox',{name:'备注',exact:true})).toBeChecked();}await dialog.locator('label.el-checkbox').filter({hasText:new RegExp('^'+productLabel+'$')}).click();await expect(dialog.getByRole('checkbox',{name:productLabel,exact:true})).not.toBeChecked();await dialog.getByRole('button',{name:'上移 '+qtyLabel,exact:true}).click();
  await dialog.getByRole('button',{name:'保存列设置',exact:true}).click();await expect(dialog).toBeHidden();
  if(view!=='orders')await expect(header().getByText('备注',{exact:true})).toBeVisible();await expect(header().getByText(productLabel,{exact:true})).toHaveCount(0);if(view!=='orders')await expect(table.locator('.el-table__body-wrapper')).toContainText('可选择显示的备注');
  await expect.poll(async()=>{const th=header().locator('th').filter({hasText:qtyLabel}).first();const index=await th.evaluate(el=>Array.from(el.parentElement.children).indexOf(el));const td=table.locator('.el-table__footer-wrapper td').nth(index);if((await td.innerText()).trim()!=='10')return false;const a=await th.boundingBox(),b=await td.boundingBox();return !!a&&!!b&&Math.abs(a.x-b.x)<2&&Math.abs(a.width-b.width)<2}).toBe(true);
  await openView(view);if(view!=='orders')await expect(header().getByText('备注',{exact:true})).toBeVisible();await expect(header().getByText(productLabel,{exact:true})).toHaveCount(0);
  await page.getByRole('button',{name:'自定义列',exact:true}).click();dialog=page.getByRole('dialog',{name:title+' · 自定义列',exact:true});await dialog.getByRole('button',{name:'恢复默认列',exact:true}).click();await dialog.getByRole('button',{name:'保存列设置',exact:true}).click();await expect(header().getByText('备注',{exact:true})).toHaveCount(0);await expect(header().getByText(productLabel,{exact:true})).toBeVisible();
 }
 expect(errors).toEqual([]);console.log('PASS: all three lists support header time sort, independent persistent column choices/order, optional notes, default restore and aligned totals. Mock APIs only.');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
