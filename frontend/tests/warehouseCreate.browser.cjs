const {chromium,expect}=require('@playwright/test');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const page=await browser.newPage({viewport:{width:1550,height:1000}}),errors=[],writes=[];
 page.on('pageerror',e=>errors.push(e.message));
 const warehouses=[{id:1,name:'测试仓库',manager:'测试负责人',address:'',store:''}];let failSave=false;
 await page.route('**/api/**',async route=>{
  const req=route.request(),p=new URL(req.url()).pathname;let data={};
  if(req.method()==='POST')writes.push({path:p,body:req.postDataJSON()});
  if(p==='/api/options')data={stores:['Demo']};
  else if(p==='/api/warehouse/options')data={warehouses};
  else if(p==='/api/warehouse/warehouses'){
   if(failSave){await route.fulfill({status:409,json:{detail:'仓库名称已存在'}});return;}
   data={id:warehouses.length+1};warehouses.push({...data,...req.postDataJSON()});
  }
  await route.fulfill({json:data});
 });
 await page.goto('http://127.0.0.1:5174/tests/documentHistory.html?panel=settings');
 await expect(page.getByRole('cell',{name:'测试仓库',exact:true})).toBeVisible();
 await page.getByPlaceholder('搜索仓库名称').fill('测试');await page.getByRole('button',{name:'查询',exact:true}).click();
 await page.getByRole('button',{name:'新增仓库',exact:true}).click();const dialog=page.getByRole('dialog');await expect(dialog).toBeVisible();
 await dialog.getByRole('button',{name:'保存',exact:true}).click();await expect(dialog).toContainText('请填写仓库名称和负责人');expect(writes).toHaveLength(0);
 for(const name of ['新仓库甲','新仓库乙']){
  if(!await dialog.isVisible())await page.getByRole('button',{name:'新增仓库',exact:true}).click();
  await dialog.getByLabel('仓库名称',{exact:true}).fill(name);await dialog.getByLabel('负责人',{exact:true}).fill('测试负责人');
  await dialog.getByRole('button',{name:'保存',exact:true}).click();await expect(dialog).toBeHidden();
  await expect(page.getByRole('cell',{name,exact:true})).toBeVisible();
 }
 await expect(page.getByPlaceholder('搜索仓库名称')).toHaveValue('');
 await page.screenshot({path:'docs/qa/warehouse-created-visible.png',animations:'disabled'});
 failSave=true;await page.getByRole('button',{name:'新增仓库',exact:true}).click();
 await dialog.getByLabel('仓库名称',{exact:true}).fill('新仓库甲');await dialog.getByLabel('负责人',{exact:true}).fill('测试负责人');
 await dialog.getByRole('button',{name:'保存',exact:true}).click();await expect(dialog.getByRole('alert')).toContainText('仓库名称已存在');await expect(dialog).toBeVisible();
 expect(writes).toHaveLength(3);expect(errors).toEqual([]);
 console.log('PASS: warehouse dialog, required validation, two successful creates shown after refresh with search cleared, duplicate error stays in dialog; mock API only.');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
