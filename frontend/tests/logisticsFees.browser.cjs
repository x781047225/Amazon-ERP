const {chromium,expect}=require('@playwright/test');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const page=await browser.newPage({viewport:{width:1500,height:1100}}),errors=[],writes=[];
 page.on('pageerror',e=>errors.push(e.message));
 const channel={id:1,name:'Test forwarder',country:'DE',channel:'海运',currency:'EUR',price:'5',clearance_fee:'4',declaration_fee:'5'};
 let row={id:1,revision:1,store:'DemoStoreA',shipment_id:'FBA-TEST',channel_id:1,channel,date:'2026-12-04',charge_weight:'20',unit_price:'5',surcharge:'3',clearance_fee:'4',declaration_fee:'5',miscellaneous:'6',total:'118.00',computed_total:'118.00',total_override:null,boxes:2,status:'unsettled',actual_charge_weight:null,note:''};
 await page.route('**/api/**',async route=>{
  const req=route.request(),path=new URL(req.url()).pathname;
  if(req.method()==='POST'){
   if(!['/api/logistics/settlements/1','/api/logistics/settlements/1/settle'].includes(path))throw Error('Unexpected mutation '+path);
   const body=req.postDataJSON();writes.push({path,body});const settled=path.endsWith('/settle')||row.status==='settled';
   const total=((settled?body.actual_charge_weight:body.charge_weight)*body.unit_price+body.surcharge+body.clearance_fee+body.declaration_fee+body.duty_fee+body.extra_product_name_fee+body.miscellaneous).toFixed(2);
   row={...row,...body,revision:row.revision+1,computed_total:total,total,status:settled?'settled':'unsettled'};
   return route.fulfill({json:row});
  }
  const json=path==='/api/document-tags/settlement'?{rows:{'1':{historical:false,tags:[],revision:0}}}:path==='/api/logistics/channels'?[channel]:path==='/api/logistics/options'?{countries:{DE:'德国'},channels:['海运'],tax_modes:[],last_mile_modes:[]}:path==='/api/logistics/settlements'?{rows:[row],total:1}:path==='/api/logistics/shipment'?{weight:'20',boxes:2}:null;
  if(json===null)throw Error('Unexpected read '+path);await route.fulfill({json});
 });
 await page.goto('http://127.0.0.1:5174/tests/logisticsFees.html');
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
 expect(errors).toEqual([]);console.log('PASS: legacy default, Duty fee, new fee, negative other fee, live total, save/reopen, table labels and settled totals. Mock APIs only.');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
