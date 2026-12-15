const {chromium}=require('../../frontend/node_modules/playwright')
const assert=require('node:assert/strict')
async function run(){
 const browser=await chromium.launch({channel:'chrome',headless:true})
 try{
  const page=await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true})
  page.setDefaultTimeout(6000)
  const errors=[],batches=[],sizes=[]
  await page.addInitScript(()=>{
   window.paints=[]
   function frame(){
    const el=document.querySelector('.app-content')
    const row=document.querySelector('[data-list-row]')
    if(el&&row&&row.getClientRects().length&&getComputedStyle(row).visibility==='visible')window.paints.push(el.scrollTop)
    if(document.querySelector('.mobile-session-loading,.live-empty'))window.paints.push(-1)
    requestAnimationFrame(frame)
   }
   requestAnimationFrame(frame)
  })
  page.on('pageerror',e=>errors.push(e.message))
  await page.route('**/*',async route=>{
   const url=new URL(route.request().url())
   if(url.origin!=='http://127.0.0.1:5176')return route.abort()
   if(!url.pathname.startsWith('/api/'))return route.continue()
   const path=url.pathname.slice(4)
   const n=Number(url.searchParams.get('page')||1)
   const size=Number(url.searchParams.get('page_size')||20)
   const rows=Array.from({length:size},(_,i)=>{
    const id=(n-1)*size+i+1,image_url='/mobile/icons/rich-180.png'
    return {id,asin:'TEST'+id,image_url,order_id:'DEMO'+id,estimate:{},items:[{id,image_url,quantity:1}],stores:['Demo'],marketplace:'UK',units:id}
   })
   let data={}
   if(path==='/auth/me')data={id:101,is_admin:false,permissions:['orders.view','advertising.view'],stores:['Demo']}
   if(path==='/mobile/options')data={markets:['UK']}
   if(['/mobile/statistics','/mobile/orders'].includes(path)){
    sizes.push(size)
    await new Promise(resolve=>setTimeout(resolve,180))
    data={rows,page:n,total:180,page_size:size}
   }
   if(path==='/mobile/statistics-detail')data={inventory:{stock:100,stock_value:200,rows:[]},orders:[],daily:[]}
   if(path.startsWith('/mobile/orders/'))data=rows[0]
   if(path==='/advertising/profiles')data={profiles:[{id:'demo',account:'Demo',country:'UK',currency:'GBP',timezone:'UTC'}]}
   if(path==='/advertising/workspace-overview')data={
    rows:rows.map(({id})=>({id:String(id),kind:'campaign',profile_id:'demo',name:'Demo '+id,budget:10,state:'ENABLED'})),total:80,trend:[],coverage:{}
   }
   if(path==='/advertising/campaign-current'){
    const ids=route.request().postDataJSON().campaign_ids
    batches.push(ids)
    const stamp=new Date().toISOString()
    data={status:'succeeded',checked_at:stamp,rows:ids.map(id=>({id,profile_id:'demo',state:'ENABLED',servingStatus:id==='1'?'OUT_OF_BUDGET':'STATUS_ENABLED',budget:10,spend_date:stamp.slice(0,10),today_spend:5,spend_updated_at:stamp}))}
   }
   return route.fulfill({json:data})
  })
  await page.goto('http://127.0.0.1:5176/mobile/')
  const content=page.locator('.app-content')
  for(const [tab,selector] of [['统计','.stats-row-main'],['订单','.mobile-order-card']]){
   await page.locator('.tabbar button').filter({hasText:tab}).click()
   const rows=page.locator(selector)
   await rows.first().waitFor()
   await page.waitForTimeout(100)
   await content.evaluate(el=>el.scrollTop=el.scrollHeight)
   await rows.nth(24).waitFor()
   await rows.nth(24).evaluate(el=>el.scrollIntoView({block:'center'}))
   await page.waitForTimeout(100)
   const top=await content.evaluate(el=>el.scrollTop)
   assert.ok(top>1000)
   const img=await rows.nth(24).locator('img').elementHandle()
   await rows.nth(24).tap()
   const back=page.getByRole('button',{name:'返回上一级'})
   await back.waitFor()
   if(tab==='统计'){
    await page.getByRole('tab',{name:'库存',exact:true}).tap()
    await page.getByText('总库存货值',{exact:true}).waitFor()
    assert.match(await page.locator('.asin-stock-summary').innerText(),/200/)
   }
   await back.tap()
   await rows.first().waitFor()
   await page.waitForTimeout(150)
   assert.ok(await img.evaluate(el=>el.isConnected))
   assert.equal(await content.evaluate(el=>el.scrollTop),top)
   await page.reload()
   await rows.nth(24).waitFor()
   await page.waitForTimeout(150)
   assert.equal(await content.evaluate(el=>el.scrollTop),top)
   assert.equal(sizes.at(-1),40)
   const paints=await page.evaluate(()=>window.paints)
   assert.ok(paints.length>0&&paints.every(y=>y===top),JSON.stringify(paints))
   if(tab==='订单'){
    const kept=await rows.nth(24).elementHandle()
    await page.getByRole('button',{name:'刷新订单'}).click()
    await page.waitForTimeout(350)
    assert.ok(await kept.evaluate(el=>el.isConnected))
    assert.ok(await page.evaluate(y=>window.paints.every(top=>top===y),top))
   }
   // Restore past the API limit without painting the first batch.
   for(const index of [40,80,120]){
    await content.evaluate(el=>el.scrollTop=el.scrollHeight)
    await rows.nth(index).waitFor()
   }
   await rows.nth(125).evaluate(el=>el.scrollIntoView({block:'center'}))
   await page.waitForTimeout(150)
   const deepTop=await content.evaluate(el=>el.scrollTop)
   await page.reload()
   await rows.nth(125).waitFor()
   await page.waitForTimeout(100)
   assert.deepEqual(sizes.slice(-2),[100,100])
   const deepPaints=await page.evaluate(()=>window.paints)
   assert.ok(deepPaints.length&&deepPaints.every(y=>y===deepTop),JSON.stringify(deepPaints))
   console.log(tab,'passed')
  }
  await page.locator('.tabbar button').filter({hasText:'广告'}).click()
  await page.getByText('广告活动',{exact:true}).first().click()
  const cards=page.locator('.campaign-budget-card')
  await cards.first().getByText('亚马逊预算不足').waitFor()
  assert.equal(await cards.first().locator('.budget-progress').count(),0)
  assert.doesNotMatch(await cards.first().innerText(),/剩余/)
  assert.match(await cards.nth(1).innerText(),/50%/)
  for(const i of [20,40,60]){
   await content.evaluate(el=>el.scrollTop=el.scrollHeight)
   await cards.nth(i).waitFor()
  }
  await cards.nth(65).evaluate(el=>el.scrollIntoView())
  await cards.nth(65).getByText(/50%/).waitFor()
  await content.evaluate(el=>el.scrollTop=0)
  await page.waitForTimeout(350)
  assert.ok(batches.every(batch=>batch.length<=50))
  assert.ok(batches.at(-1).includes('1'))
  console.log('budget and visible campaign refresh passed')
  assert.deepEqual(errors,[])
 }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1})
