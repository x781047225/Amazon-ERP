const {chromium,expect}=require('@playwright/test');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'chrome'})
 try{
  const page=await browser.newPage({viewport:{width:1720,height:960}})
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  page.setDefaultTimeout(5000)
  const line={id:1,product_id:1,batch_code:'PP1',name:'样品',store:'DemoStoreA',code:'TEST',warehouse_id:1,country:'UK',channel:'air',quantity:10,revision:3,status:'processed',shipping_quantity:10}
  await page.route('**/api/**',async route=>{
   const path=new URL(route.request().url()).pathname
   let json={}
   if(path.endsWith('/profiles'))json={profiles:[{id:'test',account:'Demo',country:'UK',currency:'GBP',timezone:'Europe/London',account_type:'seller'}]}
   else if(path.endsWith('/jobs'))json=[]
   else if(path.includes('/workspace'))json={rows:[],total:0,currency:'GBP',currencies:['GBP'],summary:{},coverage:{complete:true}}
   else if(path.endsWith('/keyword-pool'))json={updated_at:'2026-12-14T05:00:00+08:00',rows:Array.from({length:51},()=>({store:'Demo',country:'UK',account:'1234',currency:'GBP',sku:'TEST',asin:'B0TEST0003',name:'测试商品',sources:[{campaign:'测试活动',adgroup:'橙色广告组',campaign_id:'1',adgroup_id:'3'},{campaign:'另一活动',adgroup:'蓝色广告组',campaign_id:'2',adgroup_id:'4'}],terms:[{term:'red bag',cost:4,acos:40}]}))}
   else if(path.endsWith('/procurement/options'))json={stores:['DemoStoreA'],countries:{UK:'英国'},channels:{air:'空派'},warehouses:[],creators:[],buyers:[],states:{}}
   else if(path.endsWith('/procurement/plans'))json={rows:[line,{...line,id:2,batch_code:'PP2',order_id:12}].map(r=>({...r,id:r.batch_code,children:[r],products:[{...r,children:[r]}]})),total:2,summary:{}}
   await route.fulfill({json})
  })
  const base='http://127.0.0.1:5174/tests/'
  await page.goto(base+'adsTacos.html')
  const nav=page.locator('.ads-sections')
  await expect(nav).toContainText(/广告位\s*广告策略\s*关键池/)
  await nav.getByText('关键池').click()
  const footer=page.locator('.keyword-pool > .el-pagination')
  for(const viewport of [{width:1720,height:960},{width:1024,height:720}]){
   await page.setViewportSize(viewport)
   await expect.poll(()=>footer.evaluate(el=>Math.abs(window.innerHeight-el.getBoundingClientRect().bottom-12))).toBeLessThanOrEqual(1)
  }
  await footer.locator('.btn-next').click()
  await expect(page.locator('.pool-table .el-table__row')).toHaveCount(1)
  expect(await footer.evaluate(el=>Math.abs(window.innerHeight-el.getBoundingClientRect().bottom-12))).toBeLessThanOrEqual(1)
  await page.setViewportSize({width:1720,height:960})
  await expect(page.locator('.pool-source')).toHaveText(['测试活动','另一活动','橙色广告组','蓝色广告组'])
  const search=page.locator('.pool-tools .el-input__inner').last()
  await search.fill('蓝色广告组')
  await expect(page.locator('.pool-table .el-table__row')).toHaveCount(50)
  await page.locator('.keyword-pool').getByRole('button',{name:'1',exact:true}).first().click()
  const dialog=page.getByRole('dialog')
  for(const s of ['red bag','4.00 GBP','40.00%'])await expect(dialog).toContainText(s)
  await page.goto(base+'listFilters.html')
  const order=page.getByRole('button',{name:'生成采购单',exact:true})
  await expect(order.first()).toBeEnabled()
  await expect(order.nth(1)).toBeDisabled()
  await page.locator('[data-width-key="ProcurementPanel/table-1"] .el-table__body .el-checkbox').first().click()
  await expect(page.getByRole('button',{name:/批量生成采购单/})).toBeEnabled()
  expect(errors).toEqual([])
  console.log('PASS keyword pool and procurement')
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
