// Vite port 5175. All API requests use synthetic data.
const {chromium,expect}=require('@playwright/test')
;(async()=>{
 const browser=await chromium.launch({headless:true,channel:'chrome'})
 try{
  const page=await browser.newPage({viewport:{width:1600,height:1000}})
  page.setDefaultTimeout(8000)
  await page.route('**/api/**',async route=>{
   const path=new URL(route.request().url()).pathname
   let json={rows:[]}
   if(path.endsWith('/strategies'))json={templates:[{id:'1',kind:'bid',name:'Demo',country:'UK',enabled:true,config:{countries:['UK']}}],bindings:[]}
   if(path.endsWith('/strategy-options'))json={rows:[{id:'123',kind:'keyword',name:'manual',current_bid:1},{id:'456',kind:'target',name:'紧密匹配',current_bid:.2,bid_inherited:true}]}
   if(path.endsWith('/create/options'))json={campaigns:[],groups:[]}
   if(path.endsWith('/strategy-apply-jobs'))json={rows:[{id:'j',template_id:'2',name:'demo',status:'partial',failed_count:1,error:'已保存 1 个，异常 1 个',checked:2,total:2,bid_details:true}]}
   if(path.endsWith('/missing-bids'))json={rows:['Demo UK ｜ 测试活动 ｜ 测试组 ｜ 紧密匹配 （target ID 456）']}
   await route.fulfill({json})
  })
  await page.goto('http://127.0.0.1:5175/tests/strategyApply.html')
  await page.getByRole('button',{name:'应用',exact:true}).click()
  const left=page.locator('.available-pane')
  const source=page.locator('.el-select').filter({has:page.getByLabel('竞价来源')})
  await source.click()
  await page.getByRole('option',{name:'无独立竞价'}).click()
  await expect(left.locator('.el-table__body tr')).toHaveCount(1)
  await expect(left).toContainText('紧密匹配')
  await source.click()
  await page.getByRole('option',{name:'仅独立竞价'}).click()
  await expect(left.locator('.el-table__body tr')).toHaveCount(1)
  await expect(left).toContainText('manual')
  await page.getByRole('button',{name:'取消',exact:true}).click()
  await page.evaluate(async()=>{
   const {default:Tasks}=await import('/src/AdsSearchTaskStatus.vue')
   const app=document.querySelector('#app').__vue_app__
   const {createApp}=await import(performance.getEntriesByType('resource').find(e=>e.name.includes('/deps/vue.js')).name)
   const popup=createApp(Tasks)
   Object.assign(popup._context.components,app._context.components)
   popup.mount(document.body.appendChild(document.createElement('div')))
  })
  await page.getByLabel('查看后台任务').click()
  await expect(page.getByText('部分成功')).toBeVisible()
  await expect(page.getByText('仅重试异常对象')).toBeVisible()
  await page.getByText('查看异常对象（1）').click()
  await expect(page.getByText(/测试活动.*测试组.*紧密匹配.*456/)).toBeVisible()
  console.log('PASS bid filters and task details')
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
