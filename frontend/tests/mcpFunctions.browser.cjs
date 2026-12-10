const {chromium,expect}=require('@playwright/test');
const {execFileSync}=require('child_process');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const page=await browser.newPage({viewport:{width:1600,height:1000}}),errors=[];page.on('pageerror',e=>errors.push(e.message));page.setDefaultTimeout(10000);
 let data=JSON.parse(execFileSync('../backend/.venv/bin/python',['-c',"import sys,json;sys.path.insert(0,'../backend');from app.mcp_features import catalog;print(json.dumps({'revision':0,'rows':[{**g,'enabled':True} for g in catalog()]}))"],{encoding:'utf8'})),writes=0,conflict=false;
 await page.route('**/api/**',async route=>{const r=route.request(),p=new URL(r.url()).pathname;let json={};
 if(p==='/api/settings/mcp-functions'){
  if(r.method()==='POST'){if(conflict)return route.fulfill({status:409,json:{detail:'MCP 功能设置已被修改，请刷新后重试'}});const b=r.postDataJSON();expect(b.revision).toBe(data.revision);for(const [id,enabled] of Object.entries(b.changes))data.rows.find(x=>x.id===id).enabled=enabled;data.revision++;writes++;}json=data;
 }else if(p==='/api/options')json={stores:['DemoStoreA']};else if(p==='/api/warehouse/options')json={warehouses:[]};else if(p==='/api/settings/stores')json=[];else throw Error('Unexpected API '+p);
 await route.fulfill({json});});
 async function open(){await page.goto('http://127.0.0.1:5174/tests/listFilters.html?panel=settings');await page.locator('.el-radio-button').filter({hasText:/^MCP功能$/}).click();}
 await open();await expect(page.locator('.mcp-functions .el-table__body tr')).toHaveCount(25);
 await page.getByPlaceholder('搜索 MCP 功能或工具名称').fill('shipping_packing_delete');
 const checkbox=page.getByRole('checkbox',{name:'开放 删除装箱单（发货计划当前版本）',exact:true});await expect(checkbox).toBeChecked();
 await page.locator('.mcp-functions label.el-checkbox').click();await expect(checkbox).not.toBeChecked();expect(writes).toBe(1);
 await open();await page.getByPlaceholder('搜索 MCP 功能或工具名称').fill('shipping_packing_delete');await expect(checkbox).not.toBeChecked();
 await page.locator('.mcp-functions label.el-checkbox').click();await expect(checkbox).toBeChecked();expect(writes).toBe(2);
 conflict=true;await page.locator('.mcp-functions label.el-checkbox').click();await expect(page.locator('.mcp-functions .el-alert')).toContainText('请刷新后重试');await expect(checkbox).toBeChecked();conflict=false;await page.locator('.mcp-function-tools').getByRole('button',{name:'刷新',exact:true}).click();await expect(page.locator('.mcp-functions .el-alert')).toHaveCount(0);
 await expect(checkbox).toBeEnabled();await page.getByPlaceholder('搜索 MCP 功能或工具名称').fill('');await expect(page.locator('.mcp-functions .el-table__body tr')).toHaveCount(25);const visibleChecks=page.locator('.mcp-functions .el-table__body input[type=checkbox]');await expect(visibleChecks).toHaveCount(25);for(const check of await visibleChecks.all())await expect(check).toBeChecked();await expect(page.locator('.mcp-functions .el-loading-mask')).toHaveCount(0);await page.screenshot({path:'docs/mcp-functions.png'});
 await page.goto('http://127.0.0.1:5174/tests/listFilters.html?panel=settings&operator');await expect(page.locator('.el-radio-button').filter({hasText:/^MCP功能$/})).toHaveCount(0);
 expect(errors).toEqual([]);console.log('PASS: full catalogue paging/search, immediate checkbox save/reload, reenable, conflict handling and admin-only settings. Mock APIs only.');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
