const {chromium,expect}=require('@playwright/test');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const page=await browser.newPage({viewport:{width:1800,height:1000}}),errors=[],writes=[],reads=[],queries=[];
 await page.addInitScript(()=>{window.copied=[];Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async text=>window.copied.push(text)}})});
 page.on('pageerror',e=>errors.push(e.message));page.setDefaultTimeout(10000);
 const item={product_id:1,quantity:10,code:'DEMO-SKU',name:'测试商品',sku:'SKU-1',fnsku:'X000000001',packed:10};
 const base={number:'PL-CURRENT',packing_id:11,inventory_status:'unlocked',workflow_status:'packed',title:'发货计划',store:'DemoStoreA',country:'UK',channel:'sea',warehouse_id:1,warehouse_name:'测试仓',ship_date:'2026-12-10',status:'packed',items:[item],source:'manual',source_refs:{},revision:7,created_at:'2026-12-10T01:30:00Z',actor:'tester',quantity:10,packed:10,boxes:1,remaining:0,lock_inventory:false,locked:0};
 const tasks=[{...base,id:1},{...base,id:2,number:'PL-EMPTY',packing_id:null,packed:0,boxes:0,items:[{...item,packed:0}]},{...base,id:3,number:'PL-HISTORY',historical:true},{...base,id:4,number:'PL-OUTBOUND',outbound_at:'2026-12-10T02:00:00Z',inventory_status:'outbound'},{...base,id:5,number:'PL-STA',sta:{id:1,status:'ready'}}];
 await page.route('**/api/**',async route=>{const req=route.request(),u=new URL(req.url()),p=u.pathname;let data={};
  if(req.method()!=='GET'){
   writes.push({path:p,body:req.postDataJSON()});
   if(p==='/api/shipping/1/packing-delete')Object.assign(tasks[0],{packing_id:null,packed:0,boxes:0,revision:tasks[0].revision+1});
   else if(p==='/api/shipping/inventory-batch'){expect(req.postDataJSON()).toEqual({action:'lock-stock',tasks:[{id:1,revision:tasks[0].revision}]});Object.assign(tasks[0],{lock_inventory:true,locked:10,inventory_status:'locked'});}
   else throw Error('Unexpected write '+p);
   return route.fulfill({json:{ok:true}});
  }
  reads.push(p);
  if(p==='/api/shipping/options')data={stores:['DemoStoreA'],warehouses:[{id:1,name:'测试仓',store:'DemoStoreA'}],countries:{UK:'英国'},channels:{sea:'海运'}};
  else if(p==='/api/shipping'){queries.push(u.searchParams.get('q')||'');data={rows:tasks,total:tasks.length};}
  else if(/^\/api\/shipping\/\d+\/detail$/.test(p)){const t=tasks.find(t=>t.id===Number(p.split('/')[3]));data={...t,packing:{boxes:[{number:1,quantity:10,weight_kg:2,length_cm:30,width_cm:20,height_cm:10,items:[item]}]},packing_history:[]};}
  else if(p.endsWith('/packing-template'))return route.fulfill({body:'mock workbook',contentType:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'});
  else if(p.startsWith('/api/document-tags/'))data={rows:{}};
  else throw Error('Unexpected read '+p);
  await route.fulfill({json:data});
 });
 await page.goto('http://127.0.0.1:5174/tests/listFilters.html?panel=shipping');
 const row=code=>page.locator('.shipping-plan-table > .el-table__inner-wrapper > .el-table__body-wrapper .el-table__row').filter({hasText:code});
 const menu=()=>page.locator('.el-dropdown-menu:visible');
 async function open(code,name='装箱单'){await row(code).getByRole('button',{name,exact:true}).click();await expect(menu()).toBeVisible();await expect(page.locator('.el-popper:visible').filter({has:menu()})).toHaveCSS('opacity','1');}
 async function closeMenu(){await page.keyboard.press('Escape');await page.locator('.workspace-bar').click();await expect(menu()).toHaveCount(0);}
 await expect(row('PL-CURRENT')).toBeVisible();await expect(page.locator('.shipping-filters').getByRole('button',{name:'库存',exact:true})).toHaveCount(0);
 for(const label of ['下载装箱单','上传装箱单','编辑装箱单'])await expect(page.locator('.shipping-actions').getByRole('button',{name:label,exact:true})).toHaveCount(0);
 await row('PL-CURRENT').getByRole('button',{name:'复制 发货计划编号',exact:true}).click();
 await expect.poll(()=>page.evaluate(()=>window.copied)).toEqual(['PL-CURRENT']);
 await expect(page.getByRole('dialog')).toHaveCount(0);
 await page.evaluate(()=>{Object.defineProperty(navigator,'clipboard',{configurable:true,value:undefined});document.execCommand=command=>{if(command==='copy'){window.copied.push(document.activeElement.value);return true}return false}});
 await row('PL-HISTORY').getByRole('button',{name:'复制 发货计划编号',exact:true}).click();
 await expect.poll(()=>page.evaluate(()=>window.copied)).toEqual(['PL-CURRENT','PL-HISTORY']);
 await expect(page.getByRole('dialog')).toHaveCount(0);
 const search=page.getByPlaceholder('批次编号 / FBA货件号 / 采购单号 / SKU / 品名');
 for(const q of ['PL-CURRENT','FBA-SEARCH-400','']){await search.fill(q);await page.locator('.shipping-filters').getByRole('button',{name:'查询',exact:true}).click();await expect.poll(()=>queries.at(-1)).toBe(q);}
 await open('PL-CURRENT');await expect(menu().getByRole('menuitem')).toHaveText(['下载','上传','重装','查看','编辑','删除']);
 await expect(menu().getByRole('menuitem',{name:'上传',exact:true})).toHaveAttribute('aria-disabled','true');
 await page.screenshot({path:'../docs/shipping-packing-menu.png'});
 await menu().getByRole('menuitem',{name:'查看',exact:true}).click();const detail=page.getByRole('dialog',{name:'发货与装箱详情',exact:true});await expect(detail).toContainText('第1箱 · 10件');await expect(detail.locator('input')).toHaveCount(0);expect(writes).toEqual([]);await detail.getByRole('button',{name:'Close this dialog'}).click();
 await open('PL-CURRENT');const downloaded=page.waitForEvent('download');await menu().getByRole('menuitem',{name:'下载',exact:true}).click();await downloaded;expect(reads).toContain('/api/shipping/1/packing-template');
 await open('PL-CURRENT');await menu().getByRole('menuitem',{name:'编辑',exact:true}).click();const editor=page.getByRole('dialog',{name:'编辑装箱单',exact:true});await expect(editor.getByRole('button',{name:'保存',exact:true})).toBeVisible();await editor.getByRole('button',{name:'取消',exact:true}).first().click();
 await open('PL-CURRENT');await menu().getByRole('menuitem',{name:'重装',exact:true}).click();await page.getByRole('button',{name:'取消',exact:true}).click();expect(writes).toEqual([]);
 await open('PL-CURRENT');await menu().getByRole('menuitem',{name:'重装',exact:true}).click();await page.getByRole('button',{name:'清除并重装',exact:true}).click();await expect.poll(()=>writes.length).toBe(1);expect(writes[0]).toEqual({path:'/api/shipping/1/packing-delete',body:{revision:7}});
 await open('PL-CURRENT');await expect(menu().getByRole('menuitem',{name:'重装',exact:true})).toHaveAttribute('aria-disabled','true');await expect(menu().getByRole('menuitem',{name:'查看',exact:true})).toHaveAttribute('aria-disabled','true');await menu().getByRole('menuitem',{name:'上传',exact:true}).click();const upload=page.getByRole('dialog',{name:'上传装箱单',exact:true});await expect(upload.locator('input[type=file]')).toBeVisible();await upload.getByRole('button',{name:'取消',exact:true}).click();
 // A separate delete command clears the same current packing, using its refreshed revision.
 Object.assign(tasks[0],{packing_id:12,packed:10,boxes:1});await page.getByRole('button',{name:'刷新列表',exact:true}).click();await open('PL-CURRENT');await menu().getByRole('menuitem',{name:'删除',exact:true}).click();await page.locator('.el-message-box').getByRole('button',{name:'删除',exact:true}).click();await expect.poll(()=>writes.length).toBe(2);expect(writes[1]).toEqual({path:'/api/shipping/1/packing-delete',body:{revision:8}});
 for(const code of ['PL-HISTORY','PL-OUTBOUND','PL-STA']){await open(code);for(const label of ['上传','重装','编辑','删除'])await expect(menu().getByRole('menuitem',{name:label,exact:true})).toHaveAttribute('aria-disabled','true');await expect(menu().getByRole('menuitem',{name:'查看',exact:true})).not.toHaveAttribute('aria-disabled','true');await closeMenu();}
 // Inventory applies to the current row even when another row is selected.
 await page.locator('.shipping-plan-table > .el-table__inner-wrapper > .el-table__body-wrapper .el-scrollbar__wrap').evaluate(e=>e.scrollLeft=0);await row('PL-EMPTY').locator('label.el-checkbox').click();await expect(row('PL-EMPTY').getByRole('checkbox')).toBeChecked();await open('PL-CURRENT','库存');await expect(menu().getByRole('menuitem')).toHaveText(['锁定库存','释放库存','出库','撤销出库']);await expect(menu().getByRole('menuitem',{name:'释放库存',exact:true})).toHaveAttribute('aria-disabled','true');await page.screenshot({path:'../docs/shipping-inventory-menu.png'});await menu().getByRole('menuitem',{name:'锁定库存',exact:true}).click();await page.getByRole('button',{name:'确定锁定库存',exact:true}).click();await expect.poll(()=>writes.length).toBe(3);await expect(row('PL-CURRENT').locator('.inventory-inline')).toContainText('已锁定');
 await page.goto('http://127.0.0.1:5174/tests/listFilters.html?panel=shipping&operator');await open('PL-HISTORY');await expect(menu().getByRole('menuitem')).toHaveText(['下载','查看']);await expect(page.locator('.shipping-actions').getByRole('button',{name:'库存',exact:true})).toHaveCount(0);await closeMenu();
 expect(errors).toEqual([]);console.log('PASS: six packing actions, read-only view, download/edit/upload, cancel and shared clear flow, status guards, row inventory independent of selection; APIs mocked.');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
