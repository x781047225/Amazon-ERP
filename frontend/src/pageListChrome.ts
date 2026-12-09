import {onBeforeUnmount,onMounted,type Ref} from 'vue'

// Dialogs, row details and embedded pickers keep their own scrolling/pagination.
const embedded='.el-dialog,.el-drawer,.el-table__expanded-cell,.nested-detail,.dashboard-content,[data-embedded-list]'
const filterSelector='.filters,.purchase-filters,.shipping-filters,.catalog-filters,.warehouse-filters,.profit-filters,.ads-filters,.hub-tools,.settings-tools,.access-tools,.todo-filters,.mail-tools,.replenish-filters,.sta-list-filters,.product-tools,.compliance-tools,.code-tools,.customs-tools,.tools,.invoice-search,.document-search'
const summarySelector='.purchase-summary,.list-filter-summary,.shipment-totals,.stock-footer>span'
const pagers=new Set<HTMLElement>()
const bindings=new Map<HTMLElement,Binding>()
let observer:MutationObserver|undefined,frame=0
const visible=(el:HTMLElement)=>el.getClientRects().length>0&&getComputedStyle(el).visibility!=='hidden'
const before=(a:HTMLElement,b:HTMLElement)=>!!(a.compareDocumentPosition(b)&Node.DOCUMENT_POSITION_FOLLOWING)
function style(el:HTMLElement,key:string,value:string){if(el.style.getPropertyValue(key)!==value)el.style.setProperty(key,value)}
function px(n:number){return Math.round(n*100)/100+'px'}
type Target={root:HTMLElement,table:HTMLElement,filter:HTMLElement|null,summary:HTMLElement|null}
type Binding=Target&{pager:HTMLElement,resize:ResizeObserver,cleanup:()=>void,measure:()=>void}
function target(pager:HTMLElement):Target|null{
 if(!visible(pager)||pager.closest(embedded)||pager.closest('.listing-pagination'))return null
 const content=pager.closest<HTMLElement>('.content');if(!content)return null
 for(let root=pager.parentElement;root&&root!==content;root=root.parentElement){
  const tables=Array.from(root.querySelectorAll<HTMLElement>('.el-table')).filter(t=>visible(t)&&!t.closest(embedded)&&before(t,pager)&&!t.contains(pager))
  const table=tables.at(-1);if(!table)continue
  let filter:HTMLElement|null=null
  for(let scope:HTMLElement|null=root;scope&&scope!==content;scope=scope.parentElement){
   filter=Array.from(scope.querySelectorAll<HTMLElement>(filterSelector)).filter(e=>visible(e)&&!e.closest(embedded)&&before(e,table)).at(-1)||null
   if(filter)break
  }
  const summary=table.querySelector<HTMLElement>(':scope > .el-table__inner-wrapper > .el-table__footer-wrapper')||Array.from(root.querySelectorAll<HTMLElement>(summarySelector)).find(e=>visible(e)&&!e.closest(embedded)&&before(table,e))||null
  return {root,table,filter,summary}
 }
 return null
}
function bind(pager:HTMLElement,t:Target):Binding{
 const {root,table,filter,summary}=t
 const header=table.querySelector<HTMLElement>(':scope > .el-table__inner-wrapper > .el-table__header-wrapper')
 const shell=pager.parentElement?.matches('.table-footer,.purchase-footer,.catalog-footer,.profit-footer,.replenish-footer,.stock-footer')?pager.parentElement:null
 const classes:Array<[HTMLElement,string]>=[]
 const add=(e:HTMLElement|null,c:string)=>{if(e){e.classList.add(c);classes.push([e,c])}}
 add(root,'erp-page-list');add(pager,'erp-page-pagination');add(table,'erp-page-table');add(header,'erp-page-header');add(filter,'erp-page-filter');add(summary,'erp-page-summary');add(shell,'erp-page-footer-shell')
 // A hidden overflow ancestor would otherwise prevent sticky headers reaching the workspace scrollport.
 for(let e=table.parentElement;e&&e!==root.parentElement;e=e.parentElement)add(e,'erp-list-overflow')
 const body=table.querySelector<HTMLElement>('.el-table__body-wrapper .el-scrollbar__wrap')
 const syncBody=()=>{if(body&&summary&&summary.classList.contains('el-table__footer-wrapper')&&Math.abs(summary.scrollLeft-body.scrollLeft)>1)summary.scrollLeft=body.scrollLeft}
 const syncSummary=()=>{if(body&&summary?.classList.contains('el-table__footer-wrapper')&&Math.abs(body.scrollLeft-summary.scrollLeft)>1)body.scrollLeft=summary.scrollLeft}
 body?.addEventListener('scroll',syncBody,{passive:true});summary?.addEventListener('scroll',syncSummary,{passive:true})
 const measure=()=>{
  const rect=table.getBoundingClientRect(),main=pager.closest<HTMLElement>('.main')
  if(!rect.width)return
  const bar=main?.querySelector<HTMLElement>(':scope > .workspace-bar'),top=bar?.offsetHeight||0
  style(root,'--page-dock-left',px(rect.left));style(root,'--page-dock-width',px(rect.width))
  if(filter)style(filter,'--page-filter-top',px(top))
  if(header)style(header,'--page-header-top',px(top+(filter?.getBoundingClientRect().height||0)))
  const pageHeight=pager.getBoundingClientRect().height
  if(summary)style(summary,'--page-summary-bottom',px(pageHeight))
  style(root,'--page-dock-height',px(pageHeight+(summary?.getBoundingClientRect().height||0)+12))
  syncBody()
 }
 const resize=new ResizeObserver(schedule);[root,table,pager,filter,summary].forEach(e=>{if(e)resize.observe(e)})
 return {...t,pager,resize,measure,cleanup:()=>{
  resize.disconnect();body?.removeEventListener('scroll',syncBody);summary?.removeEventListener('scroll',syncSummary)
  classes.forEach(([e,c])=>e.classList.remove(c))
  for(const [e,keys] of [[root,['--page-dock-left','--page-dock-width','--page-dock-height']],[filter,['--page-filter-top']],[header,['--page-header-top']],[summary,['--page-summary-bottom']]] as Array<[HTMLElement|null,string[]]>)keys.forEach(k=>e?.style.removeProperty(k))
 }}
}
function reconcile(){
 frame=0
 for(const pager of pagers){
  const next=target(pager),old=bindings.get(pager)
  if(old&&(!next||old.root!==next.root||old.table!==next.table||old.filter!==next.filter||old.summary!==next.summary)){old.cleanup();bindings.delete(pager)}
  if(next&&!bindings.has(pager))bindings.set(pager,bind(pager,next))
  bindings.get(pager)?.measure()
 }
}
function schedule(){if(!frame)frame=requestAnimationFrame(reconcile)}
export function usePageListChrome(element:Ref<HTMLElement|undefined>,embeddedList:()=>boolean){
 onMounted(()=>{
  const pager=element.value;if(!pager||embeddedList())return
  pagers.add(pager)
  if(!observer){observer=new MutationObserver(schedule);observer.observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['class','style','hidden']});window.addEventListener('resize',schedule);window.addEventListener('scroll',schedule,true)}
  schedule()
 })
 onBeforeUnmount(()=>{
  const pager=element.value;if(pager){bindings.get(pager)?.cleanup();bindings.delete(pager);pagers.delete(pager)}
  if(!pagers.size){observer?.disconnect();observer=undefined;window.removeEventListener('resize',schedule);window.removeEventListener('scroll',schedule,true);cancelAnimationFrame(frame);frame=0}
 })
}
