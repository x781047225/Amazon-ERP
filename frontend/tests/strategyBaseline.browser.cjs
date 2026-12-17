// Run against Vite with mocked ERP requests only.
const {chromium,expect}=require('@playwright/test');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'chrome'});
 try{
  const page=await browser.newPage({viewport:{width:1650,height:980}});
  page.setDefaultTimeout(6000);
  for(const kind of ['budget','bid']){
   const budget=kind==='budget',label=budget?'预算':'竞价';
   let value=4;
   await page.unrouteAll();
   await page.route('**/api/**',async route=>{
    const req=route.request(),path=new URL(req.url()).pathname;
    if(path.endsWith('/strategy-bindings/b/baseline')){
     expect(req.postDataJSON()).toEqual({expected:4,value:6});
     value=6;
     return route.fulfill({json:{ok:true}});
    }
    expect(req.method()).toBe('GET');
    return route.fulfill({json:{templates:[{id:'t',name:'测试分时'+label,kind,country:'UK',enabled:true,config:{},owner:'test'}],
     bindings:[{id:'b',template_id:'t',profile_id:'test',field:budget?'dailyBudget':'bid',active:true,name:'商品',runtime:{status:'idle',last_value:2},['base_'+kind]:value,['target_'+kind]:value/2}]}});
   });
   await page.goto('http://127.0.0.1:5174/tests/strategyApply.html');
   await page.getByRole('button',{name:'1 个',exact:true}).click();
   const dlg=page.getByRole('dialog',{name:/应用记录/});
   await expect(dlg).toContainText('基准'+label);
   await dlg.getByRole('button',{name:'修改',exact:true}).click();
   const box=page.locator('.el-message-box');
   await box.locator('input').fill('6');
   await box.getByText('保存',{exact:true}).click();
   await expect(dlg).toContainText('6.00 GBP');
   await expect(dlg).toContainText('3.00 GBP');
  }
  console.log('PASS budget and bid baseline editing and target refresh');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
