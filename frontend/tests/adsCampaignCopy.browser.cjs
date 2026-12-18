const {chromium,expect}=require('@playwright/test');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'chrome'})
 try{
  const page=await browser.newPage({viewport:{width:1800,height:1050}})
  const errors=[],previews=[]
  page.on('pageerror',e=>{console.error(e.message);errors.push(e.message)})
  page.setDefaultTimeout(6000)
  let vendor=false,manual=true,groupCopy=false,mixed=false
  const product={sku:'DemoSKU',asin:'B0TEST0003'}
  await page.route('**/api/**',async route=>{
   const req=route.request(),u=new URL(req.url()),p=u.pathname
   let d={}
   if(p.endsWith('/profiles'))d={profiles:[['test','Demo','UK'],['222','Demo','DE'],['333','Other','GB']].map(([id,account,country])=>({id,account,country,currency:'GBP',timezone:'Europe/London',account_type:vendor?'vendor':'seller'}))}
   if(p.endsWith('/workspace')||p.endsWith('/workspace-overview'))d={rows:[{id:groupCopy?'g1':'1',kind:groupCopy?'adgroup':'campaign',campaign_id:groupCopy?'c1':'1',name:'测试',profile_id:'test',state:'ENABLED',dailyBudget:5,metrics:{}}],total:1,currency:'GBP',currencies:['GBP'],summary:{},coverage:{complete:true}}
   if(groupCopy&&d.rows){
    d.rows[0].key='g1'
    d.rows.push({...d.rows[0],id:'g2',key:'g2',campaign_id:mixed?'c2':'c1',name:'第二组'})
    d.total=2
   }
   if(p.endsWith('/jobs'))d=[]
   if(p.endsWith('/create/options'))d={today:'2026-12-16',campaigns:[],groups:[]}
   if(p.endsWith('/create/products'))d={rows:[],total:0}
   if(p.endsWith('/products/resolve'))errors.push('unexpected SKU lookup')
   const batch=p.endsWith('/create/copy-groups')
   if(batch||p.endsWith('/create/copy')){
    if(batch)expect(req.postDataJSON()).toEqual({profile_id:'test',campaign_id:'c1',adgroup_id:'g1',extra_adgroup_ids:['g2']})
    else{
    expect(u.searchParams.get('profile_id')).toBe('test')
    expect(u.searchParams.get('campaign_id')).toBe(groupCopy?'c1':'1')
    expect(u.searchParams.get('adgroup_id')).toBe(groupCopy?'g1':null)
    }
    d={campaign:{name:'测试（副本）',dailyBudget:5,startDate:'2026-12-16',site:'ALL',audiences:[],biddingStrategy:'MANUAL'},warnings:[],targeting:manual?'MANUAL':'AUTO',
     groups:(groupCopy&&!batch?['组一']:['组一','组二']).map(name=>({name,paused:false,default_bid:.3,products:vendor?[3,4,5,6].map(i=>({sku:'',asin:'B0TEST000'+i})):[product],auto_targets:manual?[]:['QUERY_HIGH_REL_MATCHES','QUERY_BROAD_REL_MATCHES','ASIN_SUBSTITUTE_RELATED','ASIN_ACCESSORY_RELATED'].map(type=>({type,enabled:true,bid:.3})),keywords:manual?[{text:'test',match:'EXACT',bid:.33}]:[],targets:manual?[{asin:'B0TEST0005',bid:.6}]:[],negative_keywords:[],negative_asins:['B0TEST0004']}))}
   }
   if(p.endsWith('/preview')){previews.push(req.postDataJSON());d={plan:previews.at(-1),currency:'GBP'}}
   if(p.endsWith('/confirm'))errors.push('unexpected confirmation')
   await route.fulfill({json:d})
  })
  const open=async()=>{
   await page.goto('http://127.0.0.1:5174/tests/adsTacos.html?copy')
   await page.getByRole('button',{name:'复制活动'}).first().click()
   await expect(page.getByPlaceholder('请输入广告活动名称')).toHaveValue('测试（副本）')
  }
  const select=()=>page.locator('.ads-create .el-select').first().click()
  await open()
  await page.getByRole('button',{name:'提交预览'}).click()
  await expect(page.getByRole('dialog')).toContainText('组二')
  expect(previews[0].extra_groups).toHaveLength(1)
  expect(previews[0].state).toBe('PAUSED')
  await page.keyboard.press('Escape')
  await select()
  await expect(page.getByRole('option',{name:/Demo · DE/})).toHaveCount(0)
  await page.getByRole('option',{name:/Other · UK/}).click()
  await expect(page.locator('.create-footer')).toContainText('已选 0 个商品')
  await expect(page.locator('.ads-create')).not.toContainText('B0TEST0005')
  await page.locator('.el-select').filter({hasText:'组一'}).first().click()
  await page.getByRole('option',{name:/组二/}).click()
  await expect(page.locator('.create-footer')).toContainText('已选 0 个商品')
  manual=false
  await open()
  await select()
  await page.getByRole('option',{name:/Demo · DE/}).click()
  await expect(page.locator('.create-footer')).toContainText('已选 1 个商品')
  await page.getByRole('button',{name:'提交预览'}).click()
  await expect(page.getByRole('dialog')).toContainText('组二')
  expect(previews[1].profile_id).toBe('222')
  groupCopy=true
  await page.goto('http://127.0.0.1:5174/tests/adsTacos.html?copy&context')
  await page.getByRole('button',{name:'复制为广告活动'}).first().click()
  await expect(page.locator('.ads-create .el-select').first().locator('.el-select__wrapper')).toHaveClass(/is-disabled/)
  await page.getByRole('button',{name:'提交预览'}).click()
  await expect(page.getByRole('dialog')).toContainText('组一')
  expect(previews[2]).toMatchObject({mode:'campaign',state:'PAUSED',profile_id:'test',campaign_id:'',copy_source:{profile_id:'test',campaign_id:'c1',adgroup_id:'g1'},extra_groups:[]})
  await page.goto('http://127.0.0.1:5174/tests/adsTacos.html?copy&context')
  const batch=page.getByRole('button',{name:'批量复制',exact:true})
  await expect(batch).toBeDisabled()
  await page.locator('.ads-list-table .el-table__header .el-checkbox').first().click()
  await expect(batch).toBeEnabled()
  await batch.click()
  await page.getByRole('button',{name:'提交预览'}).click()
  await expect(page.getByRole('dialog')).toContainText('组二')
  expect(previews[3]).toMatchObject({mode:'campaign',state:'PAUSED',profile_id:'test',name:'组一',extra_groups:[{name:'组二'}]})
  mixed=true
  await page.goto('http://127.0.0.1:5174/tests/adsTacos.html?copy&context')
  await page.locator('.ads-list-table .el-table__header .el-checkbox').first().click()
  await batch.click()
  await expect(page.getByText('请选择同一个广告活动下的广告组')).toBeVisible()
  await expect(page.locator('.ads-create')).toHaveCount(0)
  vendor=true;groupCopy=false;mixed=false;manual=false
  await open()
  const chosen=page.locator('.selected-list')
  await expect(chosen.locator('.product-row')).toHaveCount(4)
  await select()
  await page.getByRole('option',{name:/Demo · DE/}).click()
  await expect(chosen.locator('.product-row')).toHaveCount(4)
  await chosen.getByLabel('移除商品').first().click()
  await expect(chosen.locator('.product-row')).toHaveCount(3)
  await page.getByRole('button',{name:'提交预览'}).click()
  await expect(page.getByRole('dialog')).toContainText('B0TEST0006')
  expect(previews.at(-1).products.map(p=>p.asin)).toEqual(['B0TEST0004','B0TEST0005','B0TEST0006'])
  expect(previews.at(-1).extra_groups[0].products).toHaveLength(4)
  await page.keyboard.press('Escape')
  await select()
  await page.getByRole('option',{name:/Other · UK/}).click()
  await expect(chosen.locator('.product-row')).toHaveCount(0)
  expect(errors).toEqual([])
  console.log('Campaign copy passed')
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
