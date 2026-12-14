const {chromium,expect}=require('@playwright/test');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const page=await browser.newPage({viewport:{width:1440,height:1100}}),errors=[],writes=[];
 page.setDefaultTimeout(10000);
 page.on('pageerror',e=>errors.push(e.message));
 const kinds=['state','state_budget','budget','bid'];
 const templates=kinds.map(kind=>({id:kind,name:'测试-'+kind,country:'UK',kind,enabled:true,config:{start:'2026-12-04',end:null,mode:'daily',windows:[{start:'18:00',end:'23:00',weekdays:[0,1,2,3,4,5,6],dates:[],state:'ENABLED',percent:20,budget_operator:'le',budget_amount:3}],baseline:'original',rollback:'original'}}));
 templates.push({id:'inventory',name:'测试-inventory',country:'UK',kind:'inventory',enabled:true,config:{windows:[],inventory_fields:['available'],inventory_frequency:'daily',inventory_time:'08:00',threshold:10,restore_threshold:10,execution:'auto'}});
 await page.route('**/api/**',async route=>{
  const u=new URL(route.request().url()),p=u.pathname;let d={};
  if(p.endsWith('/logs'))d={rows:[{id:'log1',created_at:'2026-12-03T23:12:22Z',store:'Demo',country:'UK',timezone:'Europe/London',name:'测试广告',kind:'campaign',action:'apply',status:'succeeded',changes:{state:'PAUSED'},before:{state:'ENABLED'}}],total:1};
  else if(route.request().method()==='PUT'){const body=route.request().postDataJSON();writes.push(body);Object.assign(templates.find(t=>p.endsWith('/'+t.id)),body);d={ok:true};}
  else if(p.endsWith('/strategies'))d={templates,bindings:[],execution_enabled:true};
  await route.fulfill({json:d});
 });
 await page.goto('http://127.0.0.1:5174/tests/adsSchedule.html');
 await expect(page.locator('#app').getByText('分时竞价',{exact:true})).toBeVisible();await expect(page.getByText('分时调价',{exact:true})).toHaveCount(0);
 for(const kind of kinds){
  const row=page.locator('.el-table__body tr').filter({hasText:'测试-'+kind}).filter({has:page.getByRole('button',{name:'修改',exact:true})});
  await row.first().getByRole('button',{name:'修改',exact:true}).click();
  const dialog=page.getByRole('dialog').filter({has:page.getByText('模板名称',{exact:true})});
  await expect(dialog).toContainText('英国时间');
  const end=dialog.getByRole('combobox',{name:'结束时间'});
  await end.press('ArrowDown');await expect(page.getByRole('option',{name:'05:15',exact:true})).toHaveCount(0);
  await expect(page.getByRole('option',{name:'24:00',exact:true})).toBeVisible();
  await page.getByRole('option',{name:'05:30',exact:true}).click();await expect(dialog.locator('.next-day')).toHaveText('次日');
  await expect(dialog.locator('.beijing-preview')).toContainText('北京时间');
  const controls=dialog.locator('.window-controls');
  const layout=await controls.evaluate(el=>{
   const items=[...el.querySelectorAll('.el-select,.el-input-number,button.el-button')];
   return {rows:new Set(items.map(item=>Math.round(item.getBoundingClientRect().top + item.offsetHeight/2))).size,
    clipped:[...el.querySelectorAll('.el-select__selected-item:not(.is-transparent)')].some(item=>item.scrollWidth>item.clientWidth+1)};
  });
  expect(layout,kind).toEqual({rows:1,clipped:false});
  if(kind==='state'){
   const start=dialog.getByRole('combobox',{name:'开始时间'});await start.press('ArrowDown');
   await expect(page.getByRole('option',{name:'24:00',exact:true})).toHaveCount(0);
   await expect(page.getByRole('option',{name:'08:30',exact:true})).toBeVisible();
   await page.getByRole('option',{name:'05:30',exact:true}).click();
   await dialog.getByRole('button',{name:'保存',exact:true}).click();await expect(page.getByText(/第 1 个时段起止时间不能相同/)).toBeVisible();if(writes.length)throw Error('invalid clock saved');
   await start.press('ArrowDown');await page.getByRole('option',{name:'18:30',exact:true}).click();
   await page.screenshot({path:'docs/qa/ads-schedule-overnight.png',fullPage:true,animations:'disabled'});
  }
  if(kind==='bid')await expect(dialog).toContainText('分时竞价调整关键词、自动投放和商品投放的竞价');
  await dialog.getByRole('button',{name:'保存',exact:true}).click();await expect(dialog).toBeHidden();
  if(kind==='state')expect(writes.at(-1).config.windows[0].start).toBe('18:30');
  if(writes.at(-1).config.windows[0].end!=='05:30')throw Error(kind+' overnight not normalized');
 }
 await page.locator('.el-table__body tr').filter({hasText:'测试-inventory'}).first().getByRole('button',{name:'修改',exact:true}).click();
 const inventory=page.getByRole('dialog').filter({has:page.getByText('模板名称',{exact:true})});
 await inventory.getByRole('combobox',{name:'执行时间'}).press('ArrowDown');
 await page.getByRole('option',{name:'23:30',exact:true}).click();
 await inventory.getByRole('button',{name:'保存',exact:true}).click();
 await expect(inventory).toBeHidden();
 expect(writes.at(-1).config.inventory_time).toBe('23:30');
 await page.locator('.el-table__body tr').filter({hasText:'测试-state'}).first().getByRole('button',{name:'执行日志',exact:true}).click();
 const log=page.getByRole('dialog',{name:'执行日志 · 测试-state',exact:true});
 await expect(log).toContainText('英国时间');await expect(log).toContainText('北京时间');
 await expect(log).toContainText('2026/12/3 23:12:22');await expect(log).toContainText('2026/12/4 07:12:22');await expect(log).not.toContainText('Europe/London');
 await expect(log.locator('.el-loading-mask')).toBeHidden();await page.screenshot({path:'docs/qa/ads-schedule-dual-time-log.png',fullPage:true,animations:'disabled'});
 if(errors.length)throw Error(errors.join('\n'));
 console.log('PASS: all four templates save overnight, half-hour dropdowns and inventory daily time, 24:00 end only, Chinese error, bid naming, UK/Beijing execution logs');
 }finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
