const {chromium,expect}=require('@playwright/test');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const page=await browser.newPage({viewport:{width:1500,height:1100}}),errors=[],writes=[];
 page.on('pageerror',e=>errors.push(e.message));
 const channel={id:1,name:'Test forwarder',country:'DE',channel:'海运',currency:'EUR',price:'5',clearance_fee:'4',declaration_fee:'5'};
 let row={id:1,revision:1,store:'DemoStoreA',shipment_id:'FBA-TEST',channel_id:1,channel,date:'2026-12-04',charge_weight:'20',unit_price:'5',surcharge:'3',clearance_fee:'4',declaration_fee:'5',miscellaneous:'6',total:'118.00',computed_total:'118.00',total_override:null,boxes:2,status:'unsettled',actual_charge_weight:null,note:''};
 await page.route('**/api/products/images/freight-test.webp', route=>route.fulfill({
  contentType:'image/svg+xml',body:'<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><rect width="32" height="32" fill="#217660"/></svg>'
 }));
 await page.route('**/api/**',async route=>{
  const req=route.request(),path=new URL(req.url()).pathname;
  if(path==='/api/products/images/freight-test.webp')return route.fallback();
  if(req.method()==='POST'){
   if(!['/api/logistics/settlements/1','/api/logistics/settlements/1/settle'].includes(path))throw Error('Unexpected mutation '+path);
   const body=req.postDataJSON();writes.push({path,body});const settled=path.endsWith('/settle')||row.status==='settled';
   const total=((settled?body.actual_charge_weight:body.charge_weight)*body.unit_price+body.surcharge+body.clearance_fee+body.declaration_fee+body.duty_fee+body.extra_product_name_fee+body.miscellaneous).toFixed(2);
   row={...row,...body,revision:row.revision+1,computed_total:total,total,status:settled?'settled':'unsettled'};
   return route.fulfill({json:row});
  }
  if(path==='/api/logistics/freight-statistics'){
   const q=new URL(req.url()).searchParams.get('q');
   const rows=q==='missing'?[]:[{product_id:4,code:'TEST-GM',name:'测试标品',image_url:'/api/products/images/freight-test.webp',store:'DemoStoreA',marketplace:'DE',currency:'EUR',average:'4.5000',dimensions_cm:[12,10,8],weight_g:200}];
   return route.fulfill({json:{rows,total:rows.length,countries:{DE:'德国',UK:'英国'}}});
  }
  const json=path==='/api/document-tags/settlement'?{rows:{'1':{historical:false,tags:[],revision:0}}}:path==='/api/logistics/channels'?[channel]:path==='/api/logistics/options'?{countries:{DE:'德国'},channels:['海运'],tax_modes:[],last_mile_modes:[]}:path==='/api/logistics/settlements'?{
   rows:[row],total:2,summary:{boxes:'5',charge_weight:'25.125',actual_charge_weight:null,
   amounts:[{currency:'EUR',surcharge:'3',clearance_fee:'4',declaration_fee:'5',duty_fee:'0',extra_product_name_fee:'0',miscellaneous:'6',total:'118.00'},
            {currency:'GBP',surcharge:'0',clearance_fee:'0',declaration_fee:'0',duty_fee:'0',extra_product_name_fee:'0',miscellaneous:'0',total:'32.00'}]}
  }:path==='/api/logistics/shipment'?{weight:'20',boxes:2}:null;
  if(json===null)throw Error('Unexpected read '+path);await route.fulfill({json});
 });
 await page.goto('http://127.0.0.1:5174/tests/logisticsFees.html');
 const footer=page.locator('.settlements-table .el-table__footer-wrapper');
 await expect(footer).toContainText('筛选合计（2 票）');
 await expect(footer).toContainText('EUR 118.00');
 await expect(footer).toContainText('GBP 32.00');
 const filterRequest=(key,value)=>page.waitForRequest(r=>{
  const url=new URL(r.url());return r.method()==='GET'&&url.pathname==='/api/logistics/settlements'&&url.searchParams.get(key)===value&&url.searchParams.get('page')==='1';
 });
 let request=filterRequest('store','DemoStoreA');
 await page.getByRole('combobox',{name:'结算店铺筛选'}).click();
 await page.getByRole('option',{name:'DemoStoreA',exact:true}).click();
 await request;
 request=filterRequest('country','DE');
 await page.getByRole('combobox',{name:'结算国家筛选'}).click();
 await page.getByRole('option',{name:'德国',exact:true}).click();
 await request;
 request=filterRequest('sort_order','asc');
 await page.getByRole('button',{name:'日期排序：降序'}).click();
 await request;
 await expect(page.getByRole('button',{name:'日期排序：升序'})).toBeVisible();
 await page.getByRole('button',{name:'编辑',exact:true}).click();
 let dialog=page.getByRole('dialog');
 const field=name=>dialog.getByRole('spinbutton',{name,exact:true});
 await expect(field('超品名费')).toHaveValue('0.00');
 await expect(field('Duty 关税')).toHaveValue('0.00');await field('Duty 关税').fill('12.50');
 await expect(dialog.getByText('杂费',{exact:true})).toHaveCount(0);
 await field('超品名费').fill('30.25');await field('其他费用').fill('-20.50');await field('其他费用').press('Tab');
 await expect(dialog).toContainText('计算总价 134.25');await expect(field('其他费用')).toHaveValue('-20.50');
 await page.screenshot({path:'../docs/logistics-fees-edit.png',fullPage:true,animations:'disabled'});
 await dialog.getByRole('button',{name:'保存',exact:true}).click();await expect(dialog).toBeHidden();
 expect(writes[0].body.duty_fee).toBe(12.5);expect(writes[0].body.extra_product_name_fee).toBe(30.25);expect(writes[0].body.miscellaneous).toBe(-20.5);
 await expect(page.locator('.el-table__header-wrapper').getByText('Duty 关税',{exact:true})).toHaveCount(1);
 await expect(page.locator('.el-table__header-wrapper').getByText('超品名费',{exact:true})).toHaveCount(1);
 await expect(page.locator('.el-table__header-wrapper').getByText('其他费用',{exact:true})).toHaveCount(1);
 await page.getByRole('button',{name:'编辑',exact:true}).click();dialog=page.getByRole('dialog');
 await expect(field('Duty 关税')).toHaveValue('12.50');await expect(field('其他费用')).toHaveValue('-20.50');await expect(field('超品名费')).toHaveValue('30.25');
 await dialog.getByRole('button',{name:'取消',exact:true}).click();
 await page.getByRole('button',{name:'结算',exact:true}).click();dialog=page.getByRole('dialog');
 await field('实际收费重量 kg').fill('25');await field('实际收费重量 kg').press('Tab');
 await expect(dialog.locator('.settlement-total')).toHaveText('159.25');
 await expect(dialog.locator('.settlement-hint')).toContainText('超品名费 ＋ 其他费用');
 await dialog.getByRole('button',{name:'确认结算',exact:true}).click();await expect(dialog).toBeHidden();
 expect(writes[1].path).toBe('/api/logistics/settlements/1/settle');expect(writes[1].body.miscellaneous).toBe(-20.5);
 await page.getByRole('button',{name:'编辑',exact:true}).click();dialog=page.getByRole('dialog');
 await expect(field('超品名费')).toHaveValue('30.25');await expect(dialog.locator('.settlement-total')).toHaveText('159.25');
 await dialog.getByRole('button',{name:'取消',exact:true}).click();
 await page.locator('.el-radio-button').filter({hasText:'头程统计'}).click();
 const freight=page.locator('.freight-statistics');
 await expect(freight.getByText('EUR 4.50 / 件')).toBeVisible();
 await expect(freight.getByText('12 × 10 × 8')).toBeVisible();
 await expect(freight.getByRole('img',{name:'测试标品'})).toBeVisible();
 const freightFilter=(key,value)=>page.waitForRequest(r=>{
  const url=new URL(r.url());return url.pathname==='/api/logistics/freight-statistics'&&url.searchParams.get(key)===value&&url.searchParams.get('page')==='1';
 });
 request=freightFilter('store','DemoStoreA');
 await freight.getByRole('combobox',{name:'头程店铺筛选'}).click();
 await page.getByRole('option',{name:'DemoStoreA',exact:true}).click();
 await request;
 request=freightFilter('country','DE');
 await freight.getByRole('combobox',{name:'头程国家筛选'}).click();
 await page.getByRole('option',{name:'德国',exact:true}).click();
 await request;
 const search=freight.getByPlaceholder('搜索标品 ID / 编码 / 品名');
 await search.fill('missing');await search.press('Enter');
 await expect(freight.getByText('TEST-GM')).toHaveCount(0);
 await search.fill('TEST-GM');await search.press('Enter');
 await expect(freight.getByText('TEST-GM')).toBeVisible();
 const dispatch=await browser.newPage({viewport:{width:1600,height:1000}});
 dispatch.on('pageerror',e=>errors.push(e.message));
 let links=[],submissions=[];
 await dispatch.route('**/api/procurement/flow/dispatch-preview',route=>route.fulfill({json:{rows:[{key:'p:1',product_id:4,store:'DemoStoreA',fixed_store:true,warehouse_id:1,warehouse_name:'测试仓',quantity:10,quantities:{UK_air:10},code:'TEST-GM',name:'测试标品',numbers:['PP-TEST'],listings:links}]}}));
 await dispatch.route('**/api/procurement/flow/dispatch',route=>{
  submissions.push(route.request().postDataJSON());return route.fulfill({json:{created_ids:[7]}});
 });
 const dispatchUrl='http://127.0.0.1:5174/tests/listFilters.html?panel=dispatch';
 await dispatch.goto(dispatchUrl);
 const submit=dispatch.getByRole('button',{name:'确认生成发货计划',exact:true});
 await submit.click();
 await expect(dispatch.getByRole('alert')).toContainText('没有已关联的 SKU');
 expect(submissions).toHaveLength(0);
 links=[{id:10,store:'DemoStoreA',marketplace:'UK',sku:'SKU-ONE'},{id:11,store:'DemoStoreA',marketplace:'UK',sku:'SKU-TWO'}];
 await dispatch.reload();
 await submit.click();
 await expect(dispatch.getByRole('alert')).toContainText('请选择');
 await dispatch.getByRole('combobox').last().click();
 await dispatch.getByRole('option',{name:'SKU-TWO'}).click();
 await submit.click();
 await expect.poll(()=>submissions.length).toBe(1);
 expect(submissions[0].rows[0].listing_ids).toEqual({UK:11});
 expect(errors).toEqual([]);console.log('PASS: legacy default, Duty fee, new fee, negative other fee, live total, save/reopen, table labels, settled totals, settlement filters, sorting, currency footer, freight search and dispatch SKU validation. Mock APIs only.');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
