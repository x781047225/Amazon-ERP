const {chromium,expect}=require('@playwright/test')
const assert=require('node:assert/strict')
;(async()=>{
 const browser=await chromium.launch({channel:'chrome'})
 try{
  const page=await browser.newPage({viewport:{width:1680,height:1000}})
  const templates=['budget','state','state_budget','bid','inventory'].map((kind,i)=>({
   id:'t'+i,name:'测试'+i,kind,enabled:i%2===0,country:'UK',owner:'demo',revision:4,
   config:{countries:i===1?[]:['UK','DE'],mode:'daily',baseline:'original',rollback:'original',
    start:'2026-12-01',end:null,execution:'auto',inventory_frequency:'hourly',inventory_fields:['available'],
    threshold:10,restore_threshold:20,windows:kind==='inventory'?[]:[{start:'07:30',end:'18:30',percent:-50,state:'ENABLED',budget_amount:3,budget_operator:'lt'}]}
  }))
  const writes=[]
  await page.route('**/api/**',route=>{
   const req=route.request(),path=new URL(req.url()).pathname
   if(req.method()!=='GET')writes.push([req.method(),path,req.postDataJSON()])
   return route.fulfill({json:path.endsWith('/strategies')?{templates,bindings:[]}:{rows:[]}})
  })
  await page.goto('http://127.0.0.1:5174/tests/adsInventory.html')
  const copies=page.getByRole('button',{name:'复制',exact:true})
  await expect(copies).toHaveCount(5)
  const dialog=page.getByRole('dialog',{name:/复制.*模板/})
  await copies.first().click()
  const input=dialog.locator('input[maxlength="120"]')
  await input.fill('取消修改')
  await dialog.getByRole('button',{name:'关闭',exact:true}).click()
  await expect(dialog).toBeHidden()
  assert.equal(writes.length,0)
  for(const [i,t] of templates.entries()){
   await copies.nth(i).click()
   await expect(input).toHaveValue(t.name+'（副本）')
   const name='独立副本'+i
   await input.fill(name)
   await dialog.getByRole('button',{name:'保存',exact:true}).click()
   await expect(dialog).toBeHidden()
   assert.deepEqual(writes[i],['POST','/api/advertising/strategies',{name,kind:t.kind,country:'UK',enabled:t.enabled,config:{...t.config,countries:i===1?['UK']:['UK','DE']}}])
  }
  assert.equal(writes.length,5)
  console.log('PASS all five template types, cancel, rename, standalone create, legacy site and multi-site settings')
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
