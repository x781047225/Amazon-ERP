import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
const require=createRequire(new URL('../package.json',import.meta.url)),{chromium,expect}=require('@playwright/test');
const source=readFileSync(new URL('../../backend/app/shipping_destinations.py',import.meta.url),'utf8');
const countries=JSON.parse(source.split('COUNTRIES=')[1].split('\nCHANNELS=')[0]);
const warehouses=[{id:1,name:'A一号仓',store:'DemoStoreA'},{id:2,name:'A二号仓',store:'DemoStoreA'},{id:3,name:'公共仓',store:null},{id:4,name:'B仓',store:'DemoStoreB'}].map(w=>({...w,manager:'Test',address:'Test'}));
const browser=await chromium.launch({headless:true,executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'});
const page=await browser.newPage({viewport:{width:1700,height:1000}}),errors=[],reads=[],writes=[];
page.on('pageerror',e=>errors.push(e.message));page.setDefaultTimeout(10000);
await page.route('**/api/**',async route=>{
 const req=route.request(),url=new URL(req.url()),path=url.pathname;let data={};
 if(req.method()!=='GET'){
  const body=req.postDataJSON();writes.push({path,body});
  if(path==='/api/shipping')data={id:1};
  else if(path.startsWith('/api/settings/warehouses/')){Object.assign(warehouses.find(w=>w.id===Number(path.split('/').at(-1))),body);data={ok:true};}
  else throw Error('Unexpected write '+path);
 }else{
  reads.push({path,params:Object.fromEntries(url.searchParams)});
  if(path==='/api/auth/me')data={id:1,username:'shipping-test',is_admin:true,stores:['DemoStoreA','DemoStoreB'],default_store:'DemoStoreA',current_store:'DemoStoreA'};
  else if(path==='/api/options')data={stores:['DemoStoreA','DemoStoreB'],markets:['UK','DE'],statuses:[]};
  else if(path==='/api/todos/summary')data={pending:0,review:0,unread:0,overdue:0};
  else if(path==='/api/shipping/options')data={stores:['DemoStoreA','DemoStoreB'],countries,channels:{air:'空派',truck:'卡航',rail:'铁路',sea:'海运'},warehouses,states:{}};
  else if(path==='/api/shipping')data={rows:[],total:0,counts:{}};
  else if(path==='/api/products')data={rows:[{id:1,code:'GM-DEMO',name:'演示商品'}],total:1};
  else if(path==='/api/shipping/candidates')data=[];
  else if(path==='/api/warehouse/options')data={warehouses};
  else if(path.endsWith('/jobs'))data=[];
 }
 await route.fulfill({json:data});
});
const combo=name=>page.getByRole('combobox',{name,exact:true});
const options=()=>page.locator('.el-select-dropdown:visible .el-select-dropdown__item');
async function pick(name,labels){await page.locator('.el-select').filter({has:combo(name)}).locator('.el-select__wrapper').click();for(const label of labels)await options().filter({hasText:new RegExp('^'+label+'$')}).click();await combo(name).press('Escape');await expect(options()).toHaveCount(0);}
async function labels(name){await page.locator('.el-select').filter({has:combo(name)}).locator('.el-select__wrapper').click();await expect(options().first()).toBeVisible();const result=await options().allTextContents();await combo(name).press('Escape');await expect(options()).toHaveCount(0);return result;}
async function clear(name){const select=page.locator('.el-select').filter({has:combo(name)});await select.hover();await select.locator('.el-select__clear').click();}
try{
 await page.addInitScript(()=>sessionStorage.setItem('erp:workspace-tabs:shipping-test',JSON.stringify({tabs:[{key:'shipping'}],active:'shipping'})));
 await page.goto('http://127.0.0.1:5174');
 await expect(combo('国家筛选')).toBeVisible();
 const all=await labels('国家筛选');expect(all.length).toBe(12);expect(all.slice(0,2)).toEqual(['英国','德国']);expect(all).toContain('阿联酋');expect(all).toContain('沙特阿拉伯');expect(all).not.toContain('美国');expect(all).not.toContain('中国');
 expect(await labels('渠道筛选')).toEqual(['空派','卡航','铁路','海运']);
 expect(await labels('发货仓库筛选')).toEqual(['A一号仓','A二号仓']);
 await pick('国家筛选',['英国','德国']);await pick('渠道筛选',['空派','铁路']);await pick('发货仓库筛选',['A一号仓','A二号仓']);
 await page.locator('.shipping-filters').getByRole('button',{name:'查询',exact:true}).click();
 await expect.poll(()=>reads.filter(r=>r.path==='/api/shipping').at(-1)?.params).toMatchObject({country:'UK,DE',channel:'air,rail',warehouse_id:'1,2'});
 for(const tag of await page.locator('.shipping-filters .el-select__tags-text').all()){if(!/^\+\s*\d+$/.test(await tag.innerText()))expect((await tag.boundingBox()).width).toBeGreaterThan(20);}
 await clear('发货店铺筛选');expect(await labels('发货仓库筛选')).toEqual(['A一号仓','A二号仓','公共仓','B仓']);
 await pick('发货店铺筛选',['DemoStoreB']);expect(await labels('发货仓库筛选')).toEqual(['B仓']);
 await page.locator('.shipping-filters').getByRole('button',{name:'查询',exact:true}).click();
 await expect.poll(()=>reads.filter(r=>r.path==='/api/shipping').at(-1)?.params.warehouse_id).toBeUndefined();
 await pick('发货店铺筛选',['DemoStoreA']);
 await page.getByRole('button',{name:'新增发货计划',exact:true}).click();
 let dialog=page.getByRole('dialog',{name:'新增发货计划',exact:true});
 await dialog.getByRole('button',{name:'保存',exact:true}).click();await expect(dialog.getByRole('alert')).toContainText('请选择国家');expect(writes.length).toBe(0);
 await pick('发货国家',['阿联酋']);await dialog.getByRole('button',{name:'保存',exact:true}).click();await expect(dialog.getByRole('alert')).toContainText('请选择渠道');
 await pick('发货渠道',['铁路']);expect(await labels('发货仓库')).toEqual(['A一号仓','A二号仓']);await pick('发货仓库',['A一号仓']);
 await pick('发货店铺',['DemoStoreB']);await expect(combo('发货仓库')).toHaveValue('');expect(await labels('发货仓库')).toEqual(['B仓']);
 await pick('发货店铺',['DemoStoreA']);await pick('发货仓库',['A一号仓']);await page.locator('.el-checkbox').filter({has:page.getByRole('checkbox',{name:'选择GM-DEMO',exact:true})}).click();
 await expect(dialog.getByRole('button',{name:'保存',exact:true})).toBeEnabled();
 await page.screenshot({path:'docs/qa/shipping-required-destinations.png'});
 await dialog.getByRole('button',{name:'保存',exact:true}).click();await expect(dialog).not.toBeVisible();
 expect(writes.find(w=>w.path==='/api/shipping').body).toMatchObject({country:'AE',channel:'rail',warehouse_id:1,store:'DemoStoreA'});
 await page.getByRole('button',{name:'上传发货计划',exact:true}).click();dialog=page.getByRole('dialog',{name:'上传发货计划',exact:true});
 await expect(combo('上传国家')).toHaveValue('');await expect(combo('上传渠道')).toHaveValue('');
 expect(await labels('上传发货仓库')).toEqual(['A一号仓','A二号仓']);await pick('上传发货仓库',['A一号仓']);await pick('上传店铺',['DemoStoreB']);await expect(combo('上传发货仓库')).toHaveValue('');expect(await labels('上传发货仓库')).toEqual(['B仓']);
 await dialog.getByRole('button',{name:'取消',exact:true}).click();
 await page.locator('.nav-item').filter({hasText:'设置'}).click();
 await page.locator('.settings .el-table__row').filter({hasText:'公共仓'}).getByRole('button',{name:'编辑',exact:true}).click();
 expect(await labels('仓库绑定店铺')).toEqual(['DemoStoreA','DemoStoreB']);await pick('仓库绑定店铺',['DemoStoreA']);
 await page.screenshot({path:'docs/qa/warehouse-store-binding.png'});
 await page.getByRole('dialog',{name:'编辑',exact:true}).getByRole('button',{name:'保存',exact:true}).click();
 await expect.poll(()=>writes.filter(w=>w.path==='/api/settings/warehouses/3').at(-1)?.body.store).toBe('DemoStoreA');
 await page.locator('.nav-item').filter({hasText:'发货计划'}).click();expect(await labels('发货仓库筛选')).toEqual(['A一号仓','A二号仓','公共仓']);
 await page.screenshot({path:'docs/qa/shipping-multiselect-filters.png'});
 expect(errors).toEqual([]);console.log('PASS: 12 operated marketplaces, required destinations, rail, three multi-select filters, warehouse/store linkage, upload and warehouse binding; no real business writes.');
}finally{await browser.close();}
