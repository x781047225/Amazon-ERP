const {chromium,expect}=require('@playwright/test');
const columns=require('../../backend/app/profit_columns.json');
(async()=>{const browser=await chromium.launch({headless:true,channel:'chrome'});try{
 const page=await browser.newPage({viewport:{width:1600,height:1100}}),errors=[];
 const initial=columns.slice(0,42).map(c=>c.key),storageKey='erp-profit-columns:991';
 page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(({initial,storageKey})=>{if(!localStorage.getItem(storageKey))localStorage.setItem(storageKey,JSON.stringify(initial))},{initial,storageKey});
 await page.route('**/api/**',async route=>{
  const u=new URL(route.request().url());let json;
  if(u.pathname==='/api/options')json={stores:['DemoStoreA'],order_markets:['UK']};
  else if(u.pathname==='/api/finance/summary/jobs')json=[];
  else if(u.pathname==='/api/finance/analysis')json={columns,currency:'GBP',start:'2026-12-01',end:'2026-12-07',basis:'测试数据',notes:[],rows:[],summary:{},points:[]};
  else throw Error('Unexpected API '+u.pathname);
  await route.fulfill({json});
 });
 await page.goto('http://127.0.0.1:5174/tests/financeAnalysis.html');
 const open=()=>page.getByRole('button',{name:'自定义列',exact:true}).click();
 const dialog=page.getByRole('dialog');const items=dialog.locator('.profit-selected-column');
 const order=()=>items.evaluateAll(els=>els.map(e=>e.dataset.column));
 await open();await expect(items).toHaveCount(42);
 await items.nth(0).dragTo(items.nth(2),{targetPosition:{x:60,y:32}});
 const moved=[initial[1],initial[2],initial[0],...initial.slice(3)];
 await expect.poll(order).toEqual(moved);
 await dialog.getByRole('button',{name:'取消',exact:true}).click();await expect(dialog).toBeHidden();
 await open();await expect.poll(order).toEqual(initial);
 // Move the third column before the first using real browser drag-and-drop.
 await items.nth(2).dragTo(items.nth(0),{targetPosition:{x:60,y:2}});
 const saved=[initial[2],initial[0],initial[1],...initial.slice(3)];
 await expect.poll(order).toEqual(saved);
 // A long list keeps scrolling while a dragged row hovers near the bottom edge.
 const transfer=await page.evaluateHandle(()=>new DataTransfer());
 await items.nth(0).dispatchEvent('dragstart',{dataTransfer:transfer});
 const aside=dialog.locator('.profit-column-picker aside'),box=await aside.boundingBox();
 await aside.dispatchEvent('dragover',{dataTransfer:transfer,clientY:box.y+box.height-5});
 await expect.poll(()=>aside.evaluate(el=>el.scrollTop)).toBeGreaterThan(0);
 await items.nth(0).dispatchEvent('dragend',{dataTransfer:transfer});
 await aside.evaluate(el=>el.scrollTop=0);
 await page.screenshot({path:'../docs/profit-column-drag.png',fullPage:true});
 await dialog.getByRole('button',{name:'保存',exact:true}).click();await expect(dialog).toBeHidden();
 await expect.poll(()=>page.evaluate(key=>JSON.parse(localStorage.getItem(key)),storageKey)).toEqual(saved);
 const expectedHeaders=saved.slice(0,3).map(k=>{const c=columns.find(c=>c.key===k);return c.group+' · '+c.label});
 await expect.poll(()=>page.locator('.el-table__header-wrapper th .cell').allTextContents()).toEqual(['商品 / SKU',...saved.map(k=>{const c=columns.find(c=>c.key===k);return c.group+' · '+c.label})]);
 await page.reload();await open();await expect.poll(order).toEqual(saved);
 expect(errors).toEqual([]);
 console.log('PASS: 42 columns drag up/down, edge scrolling, cancel rollback, saved table order and reload persistence.');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
