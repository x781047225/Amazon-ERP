<script setup lang="ts">
import {orderedCountries} from './countryOrder'

import {freightPrice} from './freightPrice'
import CountryMultiSelect from './CountryMultiSelect.vue'
const emit=defineEmits(['open-ads','open-listing','open-product','back','listing-updated'])
import {can,session} from './session'
import ListingCompactCell from './ListingCompactCell.vue'
import {useTableWidths} from './tableWidths'
const tableWidths=useTableWidths('ListingPanel')

const props=defineProps<{initialStore?:string,listingId?:number}>()
import {ref,reactive,computed,onMounted,onBeforeUnmount,onActivated,watch,provide,h,nextTick} from 'vue'
import {ElMessage} from 'element-plus'
import {Search,Refresh,ArrowLeft,ArrowDown,Box,InfoFilled} from '@element-plus/icons-vue'
import {pendingPrice,trackPriceJobs} from './priceJobs'
import ListingSyncDialog from './ListingSyncDialog.vue'
const syncListingOpen=ref(false)
const listingFilters=ref<HTMLElement|null>(null),listingHeaderTop=ref(46)
watch(listingFilters,(element,_previous,onCleanup)=>{
 if(!element)return
 const measure=()=>{listingHeaderTop.value=46+element.offsetHeight}
 const observer=new ResizeObserver(measure)
 observer.observe(element)
 measure()
 onCleanup(()=>observer.disconnect())
},{flush:'post'})
const feeUnit=(unit:string)=>({centimeters:'cm',millimeters:'mm',meters:'m',inches:'in',feet:'ft',grams:'g',kilograms:'kg',pounds:'lb',ounces:'oz',cubic_feet:'ft³',cubic_meters:'m³'} as Record<string,string>)[unit?.toLowerCase()]||unit
const feeWeightFormat=new Intl.NumberFormat('en-US',{minimumFractionDigits:1,maximumFractionDigits:1,useGrouping:false})
function feeWeight(value:unknown){if(value==null||String(value).trim()==='')return '';const weight=Number(value);return Number.isFinite(weight)?feeWeightFormat.format(weight):''}

import ListingValue from './ListingValue.vue'
import ListingLog from './ListingLog.vue'
const logRow=ref<Listing|null>(null)
import {isolateInput,valueAt,replaceAt,sameValue,normalizeEmptyInputs} from './listingEditorValues'
import ListingAttributeEditor from './ListingAttributeEditor.vue'
import ListingSubmitPreview from './ListingSubmitPreview.vue'
import ListingEditorRead from './ListingEditorRead.vue'
import CopyValue from './CopyValue.vue'
import ListingProductDialog from './ListingProductDialog.vue'
import ListingBulkLinkDialog from './ListingBulkLinkDialog.vue'
const bulkLinkRows=ref<any[]>([])
import ListingIncomeDialog from './ListingIncomeDialog.vue'
import ListingPriceDialog from './ListingPriceDialog.vue'
import ListingBulkPriceDialog from './ListingBulkPriceDialog.vue'
const checked=ref<Listing[]>([]),bulkPriceRows=ref<Listing[]>([]),listingTable=ref<any>(null)
const listingPagination=ref<HTMLElement|null>(null)
const dock=reactive({left:0,width:0,pagination:60,summary:44})
const dockStyle=computed(()=>({'--listing-dock-left':dock.left+'px','--listing-dock-width':dock.width+'px','--listing-pagination-height':dock.pagination+'px','--listing-dock-height':(dock.pagination+dock.summary+20)+'px'}))
watch([listingTable,listingPagination],([table,pagination],_old,onCleanup)=>{
 const element=table?.$el as HTMLElement|undefined
 if(!element||!pagination)return
 const footer=element.querySelector<HTMLElement>('.el-table__footer-wrapper')
 const measure=()=>{const rect=element.getBoundingClientRect();if(rect.width){dock.left=rect.left;dock.width=rect.width;dock.pagination=pagination.offsetHeight;dock.summary=footer?.offsetHeight||44}}
 const observer=new ResizeObserver(measure);observer.observe(element);observer.observe(pagination);if(footer)observer.observe(footer)
 const scroll=()=>{const body=element.querySelector<HTMLElement>('.el-scrollbar__wrap');if(body&&footer&&Math.abs(body.scrollLeft-footer.scrollLeft)>1)table.setScrollLeft(footer.scrollLeft)}
 footer?.addEventListener('scroll',scroll,{passive:true});window.addEventListener('resize',measure);window.addEventListener('scroll',measure,true);measure();void nextTick(measure)
 onCleanup(()=>{observer.disconnect();footer?.removeEventListener('scroll',scroll);window.removeEventListener('resize',measure);window.removeEventListener('scroll',measure,true)})
},{flush:'post'})
type SummaryValue={value:number|string|null,missing:number}
type ListingSummary={scope:string,total:number,sales:Record<string,SummaryValue>,inventory:Record<string,SummaryValue>,inventory_stale:number,advertising:{currency:string,values:Record<string,SummaryValue>}[],advertising_unavailable:number}
const summary=ref<ListingSummary|null>(null),summaryLoading=ref(false),summaryError=ref('')
let summaryRequest=0,summaryQuery=''
async function loadSummary(query:string){
 const request=++summaryRequest,params=new URLSearchParams(query);for(const key of ['page','page_size','sort_period','sort_order'])params.delete(key)
 const key=params.toString();if(key!==summaryQuery)summary.value=null;summaryQuery=key;summaryLoading.value=true;summaryError.value=''
 try{const value=await api('/summary?'+key);if(!disposed&&request===summaryRequest)summary.value=value}catch(e){if(!disposed&&request===summaryRequest){summary.value=null;summaryError.value=(e as Error).message}}finally{if(request===summaryRequest)summaryLoading.value=false}
}
function sumText(value:SummaryValue|undefined,money=false){return value?.value==null?'—':(money?Number(value.value).toFixed(2):Number(value.value).toLocaleString())+(value.missing?'*':'')}
function listingSummaries({columns}:{columns:any[]}){
 const metricKeys=['salesToday','salesPeriods','inventoryFba','inventoryFlow','adsCost']
 const label=columns.find((c:any)=>c.type!=='selection'&&!metricKeys.includes(c.columnKey))?.columnKey
 const note='统计当前筛选的全部结果，不受分页影响。* 表示部分数据缺失；本地库存按店铺/标品去重，广告花费按店铺/站点/ASIN去重，不同币种分别展示。'
 const group=(values:(SummaryValue|undefined)[],tip=note)=>{const text=values.map(v=>sumText(v)).join(' ｜ ');return h('div',{class:'listing-summary-values',title:text+'。'+tip},text)}
 return columns.map((column:any)=>{
  const key=column.columnKey
  if(key===label)return h('span',{class:'listing-summary-label',title:summaryError.value||note},summaryLoading.value?'统计中…':summaryError.value?'汇总失败':'筛选合计')
  if(!metricKeys.includes(key))return ''
  if(summaryLoading.value)return '…'
  const value=summary.value;if(!value)return '—'
  if(key==='salesToday')return group([value.sales.today])
  if(key==='salesPeriods')return group(['yesterday','7','14','30'].map(k=>value.sales[k]))
  if(key==='inventoryFba')return group(['available','receiving','transfer'].map(k=>value.inventory[k]),note+` 库存待刷新/异常：${value.inventory_stale} 条。`)
  if(key==='inventoryFlow')return group(['processing','shipped','local'].map(k=>value.inventory[k]),note+` 库存待刷新/异常：${value.inventory_stale} 条。`)
  return h('div',{class:'listing-summary-ads',title:note+` 无法确定广告币种或 ASIN 的分组：${value.advertising_unavailable}。`},value.advertising.length?value.advertising.map(ad=>{const text=`${ad.currency} ${['yesterday','7','14','30'].map(k=>sumText(ad.values[k],true)).join(' ｜ ')}`;return h('div',{title:text+'。'+note},text)}):value.total?'—':'0.00 ｜ 0.00 ｜ 0.00 ｜ 0.00')
 })
}
const selectablePrice=(row:Listing)=>!!row.pricing.currency&&row.pricing.editable&&!pendingPrice(row)
function openBulkPrice(){const chosen=checked.value.filter(selectablePrice);if(!chosen.length)return;bulkPriceRows.value=JSON.parse(JSON.stringify(chosen))}
import ListingArrivalDialog from './ListingArrivalDialog.vue'
import type {Listing,ListingDetail,SubmitPreview,Submission} from './listingTypes'
const tableVersion=ref(0)
const columnWidths=computed(()=>tableWidths.tables['table-1']||{})
function resizeColumn(width:number,_old:number,column:{columnKey:string}){tableWidths.resize('table-1',width,column)}


const listingColumnLabels:Record<string,string>={product:'商品 / SKU',asin:'ASIN',fnsku:'FNSKU',brand:'品牌',title:'标题',localName:'品名',status:'状态',store:'店铺 / 站点',pricing:'售价｜促销价',salesToday:'今日销量',salesPeriods:'昨天｜7｜14｜30天销量',inventory:'FBA可售｜接收中｜待调仓',availableDays:'可售天数',inventoryFlow:'入库中｜在途｜本地',arrivals:'15天｜30天｜60天内到达',referralFee:'销售佣金',fbaFees:'FBA运费｜尺寸重量',actualFreight:'实际平均头程',storageFees:'当月／预计超龄仓储费',adsCost:'昨｜7｜14｜30天广告费',actions:'操作'}
const defaultListingColumns=Object.keys(listingColumnLabels)
const columnPreferenceKey=`erp:listing-columns:v1:${session.value?.username||'guest'}`
const visibleListingColumns=ref([...defaultListingColumns]),columnOrder=ref([...defaultListingColumns]),columnsOpen=ref(false),draftColumns=ref<{key:string,visible:boolean}[]>([])
try{const saved=JSON.parse(localStorage.getItem(columnPreferenceKey)||'null');if(saved&&Array.isArray(saved.order)&&Array.isArray(saved.visible)){
 if(!saved.order.includes('inventoryFlow')&&saved.order.includes('inventory')){saved.order.splice(saved.order.indexOf('inventory')+1,0,'inventoryFlow');if(saved.visible.includes('inventory'))saved.visible.push('inventoryFlow')}
 if(!saved.order.includes('availableDays')&&saved.order.includes('inventory')){
  saved.order.splice(saved.order.indexOf('inventory')+1,0,'availableDays')
  saved.visible.push('availableDays')
 }
 const order=[...new Set<string>(saved.order.filter((k:unknown)=>typeof k==='string'&&defaultListingColumns.includes(k)))];columnOrder.value=[...order,...defaultListingColumns.filter(k=>!order.includes(k))]
 const visible=columnOrder.value.filter(k=>saved.visible.includes(k)||!order.includes(k));if(visible.length)visibleListingColumns.value=visible
}}catch{}
const orderedListingColumns=computed(()=>[...visibleListingColumns.value.filter(k=>k!=='actions'),...visibleListingColumns.value.filter(k=>k==='actions')])
function openColumns(){draftColumns.value=[...columnOrder.value.filter(k=>k!=='actions'),'actions'].map(key=>({key,visible:visibleListingColumns.value.includes(key)}));columnsOpen.value=true}
function moveColumn(index:number,offset:number){const target=index+offset;if(target<0||target>=draftColumns.value.length||draftColumns.value[index]?.key==='actions'||draftColumns.value[target]?.key==='actions')return;const [item]=draftColumns.value.splice(index,1);draftColumns.value.splice(target,0,item!)}
const draggingColumn=ref(''),columnDropTarget=ref(''),columnDropAfter=ref(false)
function startColumnDrag(event:DragEvent,key:string){
 if(key==='actions'){event.preventDefault();return}
 draggingColumn.value=key
 if(event.dataTransfer){event.dataTransfer.effectAllowed='move';event.dataTransfer.setData('text/plain',key)}
}
function overColumn(event:DragEvent,key:string){
 if(!draggingColumn.value||key==='actions'||key===draggingColumn.value)return
 event.preventDefault();if(event.dataTransfer)event.dataTransfer.dropEffect='move'
 const rect=(event.currentTarget as HTMLElement).getBoundingClientRect()
 columnDropTarget.value=key;columnDropAfter.value=event.clientY>rect.top+rect.height/2
}
function endColumnDrag(){draggingColumn.value='';columnDropTarget.value='';columnDropAfter.value=false}
function dropColumn(event:DragEvent,key:string){
 event.preventDefault()
 const from=draftColumns.value.findIndex(c=>c.key===draggingColumn.value)
 if(from<0||key==='actions'||key===draggingColumn.value){endColumnDrag();return}
 const after=columnDropTarget.value===key&&columnDropAfter.value
 const [item]=draftColumns.value.splice(from,1)
 const target=draftColumns.value.findIndex(c=>c.key===key)
 draftColumns.value.splice(target+(after?1:0),0,item!)
 endColumnDrag()
}
function saveColumns(){const visible=draftColumns.value.filter(c=>c.visible).map(c=>c.key);if(!visible.length){ElMessage.warning('请至少保留一列');return}columnOrder.value=draftColumns.value.map(c=>c.key);visibleListingColumns.value=visible;try{localStorage.setItem(columnPreferenceKey,JSON.stringify({order:columnOrder.value,visible}))}catch{ElMessage.warning('浏览器未允许保存列设置，本次页面内仍然有效')}tableVersion.value++;columnsOpen.value=false}
function commissionTip(row:any){const fee=row.fees?.referral;return fee?.amount!=null?`销售佣金预估 / 每件；估算售价 ${fee.currency} ${fee.price}。${fee.source||''}；${time(fee.at)}${fee.stale?'；快照待刷新':''}`:fee?.reason||'暂无销售佣金估算，可在“计算”中获取当前售价的费用估算'}

const incomeRow=ref<Listing|null>(null),incomeResults=ref<Record<number,any>>({})
const linkRow=ref<Listing|null>(null)
const priceRow=ref<Listing|null>(null),arrivalRow=ref<Listing|null>(null),stockBusy=ref(false),arrivalBusy=ref(false),priceEditing=ref(false),priceBusy=ref(false)
let arrivalPoll:ReturnType<typeof setTimeout>|undefined
const rows=ref<Listing[]>([]),types=ref<string[]>([]),stores=ref<string[]>([]),markets=ref<string[]>([]),total=ref(0),loading=ref(false),busy=ref(false),error=ref(''),selected=ref<ListingDetail|null>(null),section=ref('content'),preview=ref<SubmitPreview|null>(null)
const filters=reactive({q:'',store:props.initialStore||'',marketplace:'',unlinked_only:false,sort_period:'today',sort_order:'desc',page:1,page_size:25}),form=ref<Record<string,any[]>>({}),baseline=ref<Record<string,any[]>>({})
const checking=ref(false),previewError=ref(''),submissionRefreshing=ref(false)
let previewGeneration=0
const edits=new Map<number,{data:ListingDetail,form:Record<string,any[]>,base:Record<string,any[]>}>()
const typeNames:Record<string,string>={DISHWARE_PLACE_SETTING:'餐具套装',WATER_FLOTATION_DEVICE:'水上漂浮用品',COSTUME_HEADWEAR:'装扮帽饰',FOOD_STORAGE_BAG:'食品储存袋',SNOW_GLOBE:'雪景装饰品'}
const marketNames:Record<string,string>={UK:'英国',DE:'德国',FR:'法国',IT:'意大利',ES:'西班牙',BE:'比利时',NL:'荷兰',PL:'波兰',SE:'瑞典',IE:'爱尔兰'}
const time=(s:string|null)=>s?new Date(s).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false}):'尚未获取'
const clone=<T,>(x:T):T=>JSON.parse(JSON.stringify(x))
const changes=computed(()=>Object.fromEntries(Object.keys(form.value).map(k=>[k,normalizeEmptyInputs(form.value[k],baseline.value[k]||[],selected.value?.edit_fields.find(f=>f.key===k)?.schema||{})||[]] as [string,any[]]).filter(([k,value])=>!sameValue(value,baseline.value[k]||[]))))
const dirty=computed(()=>!!Object.keys(changes.value).length)
const arrivalRunning=computed(()=>arrivalBusy.value||rows.value.some(r=>['queued','running'].includes(r.arrivals.status)))
const otherGroups=computed(()=>(selected.value?.groups||[]).filter(g=>!['shipping','safety_and_compliance'].includes(g.key)).map(g=>({...g,fields:g.fields.filter(f=>!selected.value!.edit_fields.some(e=>e.key===f.key))})).filter(g=>g.fields.length))
const catalogSummary=computed(()=>selected.value?.catalog_data?.summaries?.[0])
const images=computed(()=>{const all=selected.value?.catalog_data?.images?.flatMap(g=>g.images)||[];const seen=new Set<string>();return all.filter(i=>{if(!i.link?.startsWith('https://')||seen.has(i.variant))return false;seen.add(i.variant);return true}).slice(0,9)})
async function api(path:string,body?:unknown){const response=await fetch('/api/listings'+path,{method:body===undefined?'GET':'POST',headers:{'Content-Type':'application/json','X-ERP-Client':'web'},body:body===undefined?undefined:JSON.stringify(body)});const raw=await response.text();let data;try{data=JSON.parse(raw)}catch{throw new Error(`服务器未返回有效数据（HTTP ${response.status}），请稍后重试`)};if(response.status===401)window.dispatchEvent(new Event('erp:unauthorized'));if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'操作失败，请检查输入');return data}
const salesText=(r:Listing,k:string)=>`${r.sales.values[k]?.units??'—'}${r.sales.values[k]?.complete?'':'*'}`
function availableDays(row:Listing){
 const sales=row.sales.cover_units_7??row.sales.values['7']?.units
 if(sales===0)return '365天'
 const {available,receiving,transfer}=row.inventory
 if(sales==null||sales<0||available==null||receiving==null||transfer==null)return '—'
 return Math.floor((available+receiving+transfer)*7/sales)+'天'
}
const priceText=(v:string|null)=>v===null?'—':Number(v).toFixed(2)
const saleText=(r:Listing)=>r.pricing.sale_status==='expired'?'—':priceText(r.pricing.sale_price)
function localStockTip(r:Listing){const x=r.local_inventory;if(!x)return '本地库存尚未获取';if(x.reason==='unlinked_product')return '本地库存：请先关联标品';if(x.reason==='no_accessible_warehouse')return '本地库存：店铺未绑定仓库或没有对应仓库权限';return `本地可用 ${x.available??'—'}；${x.warehouses.map(w=>w.name+'：'+w.available).join('；')}。已扣除锁定量，不含采购待到货，仅统计有权限访问的仓库；同店铺同标品跨站点共享。`}
function stockTip(r:Listing){const x=r.inventory;return `${x.error||''} 可售 ${x.available??'未获取'}；接收中 ${x.receiving??'未获取'}；待调仓 ${x.transfer??'未获取'}；入库中（仓内处理中，可能含测量、检查）${x.processing??'未获取'}；已发货未接收（可能含已送达待接收）${x.shipped??'未获取'}；计划未发货 ${x.working??'未获取'}（不计在途）。读取时间：${time(x.synced_at)}`}
async function syncArrivals(){arrivalBusy.value=true;try{await api('/arrivals/refresh',{});await load();ElMessage.success('预计到达信息已开始后台同步，可继续使用页面')}catch(e){ElMessage.error((e as Error).message)}finally{arrivalBusy.value=false}}
function pollArrivals(){if(arrivalPoll)clearTimeout(arrivalPoll);if(!disposed&&rows.value.some(r=>['queued','running'].includes(r.arrivals.status)))arrivalPoll=setTimeout(()=>load(true),4000)}
async function syncStock(){stockBusy.value=true;try{const d=await api('/inventory/refresh',{});await load();if(d.failed)ElMessage.warning(`库存读取完成：${d.succeeded} 个成功，${d.failed} 个未成功，已保留旧值`);else ElMessage.success(`已读取 ${d.succeeded} 个商品库存`)}catch(e){ElMessage.error((e as Error).message)}finally{stockBusy.value=false}}

let listingRequest=0,inFlight=0,disposed=false,appliedQuery=''
async function load(silent=false){
 if(disposed)return
 if(silent&&(inFlight>0||loading.value||selected.value||checked.value.length>0||document.hidden)){pollArrivals();return}
 if(arrivalPoll)clearTimeout(arrivalPoll)
 const request=++listingRequest
 if(!silent){listingTable.value?.clearSelection();checked.value=[];filters.q=filters.q.replace(/^[\s\u200B\uFEFF]+|[\s\u200B\uFEFF]+$/g,'');appliedQuery=new URLSearchParams(Object.fromEntries(Object.entries(filters).map(([k,v])=>[k,String(v??'')]))).toString();loading.value=true}
 inFlight++
 try{
  const data=await api('?'+appliedQuery);if(disposed||request!==listingRequest)return
  if(silent&&checked.value.length>0)return
  const old=new Map(rows.value.map(r=>[r.id,r]))
  const next=data.listings.map((r:Listing)=>{const previous=old.get(r.id);return previous&&JSON.stringify(previous)===JSON.stringify(r)?previous:r})
  if(next.length!==rows.value.length||next.some((r:Listing,i:number)=>r!==rows.value[i]))rows.value=next
  void loadRatings(request);trackPriceJobs(rows.value);if(!silent)incomeResults.value={}
  types.value=data.product_types;stores.value=data.stores;markets.value=data.markets;total.value=data.total;error.value='';void loadSummary(appliedQuery)
 }catch(e){if(!silent&&!disposed&&request===listingRequest)error.value=(e as Error).message}
 finally{inFlight--;if(request===listingRequest){if(!silent)loading.value=false;pollArrivals()}}
}
const ratingRows=ref<Record<number,any>>({})
let ratingTimer:ReturnType<typeof setTimeout>|undefined
async function loadRatings(request:number){
 if(ratingTimer)clearTimeout(ratingTimer)
 if(disposed||!rows.value.length||request!==listingRequest)return
 const ids=rows.value.map(row=>row.id)
 try{
  const data=await api('/ratings/read',{ids});if(disposed||request!==listingRequest)return
  const next:Record<number,any>={}
  for(const item of data.rows||[]){const row=rows.value.find(r=>r.id===item.id);if(row&&row.asin===item.asin&&row.marketplace===item.marketplace)next[item.id]=item}
  ratingRows.value=next
  if(Object.values(next).some((r:any)=>r.status==='loading'))ratingTimer=setTimeout(()=>loadRatings(request),3000)
 }catch{if(!disposed&&request===listingRequest)ratingRows.value={}}
}
function rating(row:Listing){const r=ratingRows.value[row.id];return r?.asin===row.asin&&r?.marketplace===row.marketplace?r:undefined}
function ratingTip(row:Listing){const r=rating(row);return r?.synced_at?`前台评分读取时间：${time(r.synced_at)}。与前台口径一致，可能合并变体评分。${r.error||''}`:r?.error||'正在读取前台评分；未获取的数据不按零计算'}
onBeforeUnmount(()=>{if(ratingTimer)clearTimeout(ratingTimer)})
function search(){filters.page=1;load()}
function hydrate(data:ListingDetail){
 if(selected.value?.id!==data.id)inputFeedback.value={}
 selected.value=data;baseline.value=Object.fromEntries(data.edit_fields.map(f=>[f.key,clone(f.value)]));form.value=clone(baseline.value)
 draftConflicts.value=(data.draft?.diff||[]).filter(d=>d.conflict).map(d=>d.key);draftAcknowledged.value=false
 for(const [key,value] of Object.entries(data.draft?.changes||{}))if(Array.isArray(value))form.value[key]=clone(value)
 for(const [path,status] of Object.entries(inputFeedback.value)){const [key,...parts]=path.split('.');if(key&&sameValue(valueAt(baseline.value[key],parts),status.value))inputFeedback.value[path]={...status,status:'verified',message:'已核对最新读取值'}}
 draftStatus.value=data.draft?.saved_at?`草稿保存于 ${time(data.draft.saved_at)}`:'';scheduleResolve()
}
function stash(){if(!selected.value)return;if(dirty.value)edits.set(selected.value.id,{data:clone(selected.value),form:clone(form.value),base:clone(baseline.value)});else edits.delete(selected.value.id)}
function open(row:Listing){emit('open-listing',row)}
async function loadEditor(id:number){loading.value=true;try{hydrate(await api('/'+id));section.value='editor';error.value='';if(selected.value&&(!selected.value.template||!selected.value.template.native_options||selected.value.template_error)&&can('listing','operate'))await loadTemplate();if(selected.value?.asin&&(selected.value.catalog_error||!selected.value.catalog_notice||!selected.value.catalog_checked_at||Date.now()-new Date(selected.value.catalog_checked_at).getTime()>86400000)&&(!selected.value.catalog_data||selected.value.catalog_error||selected.value.catalog_notice)&&can('listing','operate'))await loadCatalog()}catch(e){ElMessage.error((e as Error).message)}finally{loading.value=false}}
async function loadTemplate(){
 if(!selected.value||busy.value)return
 const id=selected.value.id,pending=clone(changes.value);busy.value=true
 try{const data=await api('/'+id+'/template',{});if(selected.value?.id!==id)return;hydrate(data);for(const [key,value] of Object.entries(pending))form.value[key]=value}
 catch(e){if(selected.value?.id===id)selected.value.template_error=(e as Error).message;ElMessage.error((e as Error).message)}
 finally{busy.value=false}
}
async function loadCatalog(){
 if(!selected.value||busy.value)return
 const id=selected.value.id,pending=clone(changes.value);busy.value=true
 try{const data=await api('/'+id+'/catalog',{});if(selected.value?.id!==id)return;hydrate(data);for(const [key,value] of Object.entries(pending))form.value[key]=value}
 catch(e){if(selected.value?.id===id)selected.value.catalog_error=(e as Error).message;ElMessage.error((e as Error).message)}
 finally{busy.value=false}
}
async function canLeave(){if(busy.value||draftSaving.value||priceBusy.value){ElMessage.info('当前操作尚未结束，请稍候');return false}if(preview.value||priceRow.value||bulkPriceRows.value.length||linkRow.value||incomeRow.value){ElMessage.info('请先关闭提交预览或调价窗口');return false}if(attributeEditor.value&&!(await attributeEditor.value.saveChildren()))return false;if(dirty.value&&!(await saveEditorDraft()))return false;stash();return true}
defineExpose({canLeave,refresh:()=>load(true)})
async function back(){if(props.listingId){emit('back');return}if(await canLeave()){selected.value=null;load()}}
async function refreshDetail(){if(!selected.value)return;if(dirty.value&&!(await saveEditorDraft()))return;const pending=clone(changes.value);busy.value=true;try{hydrate(await api('/'+selected.value.id+'/refresh',{}));for(const [key,v] of Object.entries(pending))form.value[key]=v;ElMessage.success(Object.keys(pending).length?'最新信息已读取，前端编辑已保留；请在提交预览核对差异':'最新信息已读取')}catch(e){ElMessage.error((e as Error).message)}finally{busy.value=false}}
function closePreview(){previewGeneration++;preview.value=null;checking.value=false;previewError.value='';busy.value=false}
async function showPreview(){
 if(!selected.value||!dirty.value)return
 if(Object.entries(inputFeedback.value).some(([path,s])=>['accepted','unknown','submitting'].includes(s.status)&&path.split('.')[0]! in changes.value)){ElMessage.warning('有单项提交尚待核对，请先刷新商品信息或核对提交记录');return}
 if(draftConflicts.value.length&&!draftAcknowledged.value){ElMessage.warning('草稿涉及的线上属性已变化，请先核对冲突');return}
 if(!(await saveEditorDraft()))return
 const generation=++previewGeneration,d=selected.value,pending=clone(changes.value)
 previewError.value='';checking.value=true;busy.value=true
 preview.value={preview_id:null,can_submit:false,expires_at:'',store:d.store,marketplace:d.marketplace,sku:d.sku,counts:{},warnings:[],issues:[],diff:Object.entries(pending).map(([key,value])=>{const f=d.edit_fields.find(f=>f.key===key);return {key,label:f?.label||key,before:clone(baseline.value[key]),after:value,schema:f?.schema||null}})}
 try{const result=await api('/'+d.id+'/preview',{expected_version:d.version,changes:pending});if(generation===previewGeneration)preview.value=result}
 catch(e){if(generation===previewGeneration)previewError.value=(e as Error).message}
 finally{if(generation===previewGeneration){checking.value=false;busy.value=false}}
}

const attributeEditor=ref<InstanceType<typeof ListingAttributeEditor>|null>(null),familyDirty=ref(false)
const inputFeedback=ref<Record<string,{status:string,message:string,value:any}>>({})
provide('listing-input-feedback',inputFeedback)
async function submitInput(path:string){
 if(!selected.value||busy.value||draftSaving.value)return
 const d=selected.value,[key,...parts]=path.split('.'),field=d.edit_fields.find(f=>f.key===key)
 if(!key||!field?.schema||!field.editable)return
 if(Object.entries(inputFeedback.value).some(([path,s])=>path.split('.')[0]===key&&['accepted','unknown','submitting'].includes(s.status))){ElMessage.warning('此属性已经提交，请先核对提交记录或刷新商品信息');return}
 if(draftConflicts.value.includes(key)&&!draftAcknowledged.value){ElMessage.warning('请先核对此属性的草稿冲突');return}
 const pending=clone(changes.value),before=clone(baseline.value[key]||[]),inputValue=valueAt(form.value[key],parts)
 let sentRequest=false
 try{
  const isolated=normalizeEmptyInputs(isolateInput(before,form.value[key],parts,field.schema),before,field.schema)||[]
  if(!(await saveEditorDraft()))return
  busy.value=true;inputFeedback.value[path]={status:'submitting',message:'正在校验并提交…',value:inputValue}
  const p=await api('/'+d.id+'/preview',{expected_version:d.version,changes:{[key]:isolated}})
  if(!p.can_submit||!p.preview_id)throw new Error(p.issues?.map((i:any)=>i.message).join('；')||'校验未通过；有关联必填项时请使用“预览并提交”')
  sentRequest=true
  const result=await api('/'+d.id+'/submit',{preview_id:p.preview_id,confirmed:true})
  inputFeedback.value[path]={status:result.status,message:result.message||result.status,value:inputValue}
  d.submissions=[result,...d.submissions.filter(s=>s.id!==result.id)]
  if(result.status==='verified'){
   const data=await api('/'+d.id);hydrate(data)
   // Restore all other edits; only the clicked leaf adopts the verified value.
   const verified=clone(baseline.value[key]||[])
   for(const [k,v] of Object.entries(pending))form.value[k]=v
   form.value[key]=replaceAt(pending[key],parts,valueAt(verified,parts))
   if(sameValue(form.value[key],verified))form.value[key]=verified
   await saveEditorDraft(false,[key])
  }
 }catch(e){inputFeedback.value[path]={status:sentRequest?'unknown':'rejected',message:sentRequest?'提交或回读中断，请到提交记录核对结果，避免重复提交。':(e as Error).message,value:inputValue}}
 finally{busy.value=false}
}

async function submitted(result:Submission){
 if(!selected.value)return
 selected.value.submissions=[result,...selected.value.submissions.filter(s=>s.id!==result.id)]
 if(['accepted','verified'].includes(result.status)){
  submissionRefreshing.value=true;busy.value=true
  try{const data=await api('/'+selected.value.id);edits.delete(selected.value.id);hydrate(data)}
  catch(e){ElMessage.warning('提交已记录，但页面刷新失败；请到提交记录核对。')}
  finally{submissionRefreshing.value=false;closePreview();ElMessage.success(result.message||'修改已提交');emit('listing-updated')}
 }
}
async function verify(s:Submission){if(!selected.value)return;busy.value=true;try{const result=await api(`/${selected.value.id}/submissions/${s.id}/verify`,{});selected.value.submissions=selected.value.submissions.map(x=>x.id===result.id?result:x);ElMessage.info(result.message)}catch(e){ElMessage.error((e as Error).message)}finally{busy.value=false}}
const draftSaving=ref(false),draftStatus=ref(''),draftConflicts=ref<string[]>([]),draftAcknowledged=ref(false)
const editorIssues=ref<{fields:string[],message:string,path:string}[]>([]),resolving=ref(false)
let resolveTimer:ReturnType<typeof setTimeout>|undefined,resolveSequence=0
function scheduleResolve(){
 if(resolveTimer)clearTimeout(resolveTimer)
 const seq=++resolveSequence
 if(!selected.value)return
 resolveTimer=setTimeout(async()=>{
  const id=selected.value?.id;if(!id)return
  const pending=clone(changes.value);resolving.value=true
  try{const result=await api(`/${id}/editor/resolve`,{changes:pending});if(seq!==resolveSequence||selected.value?.id!==id)return
   selected.value.edit_fields=result.fields;editorIssues.value=result.issues
   for(const field of result.fields){if(!(field.key in baseline.value))baseline.value[field.key]=clone(field.value);if(!(field.key in form.value))form.value[field.key]=clone(field.value)}
  }catch(e){if(seq===resolveSequence)ElMessage.warning('关联检查失败：'+(e as Error).message)}
  finally{if(seq===resolveSequence)resolving.value=false}
 },350)
}
watch(form,()=>{scheduleResolve();if(selected.value)draftStatus.value=JSON.stringify(changes.value)!==JSON.stringify(selected.value.draft?.changes||{})?'有尚未保存的修改':selected.value.draft?.saved_at?`草稿已保存 ${time(selected.value.draft.saved_at)}`:'暂无未提交修改'},{deep:true})
async function saveEditorDraft(clear=false,rebase:string[]=[]){
 if(!selected.value||draftSaving.value)return false
 const id=selected.value.id;draftSaving.value=true
 try{
  const result=await api(`/${id}/editor/draft`,{expected_version:selected.value.version,expected_draft_revision:selected.value.draft?.revision||0,changes:clear?{}:changes.value,rebase_fields:[...new Set([...rebase,...(draftAcknowledged.value?draftConflicts.value:[])])]})
  if(selected.value?.id===id){selected.value.draft={...result,diff:clear?[]:selected.value.draft?.diff||[]};draftStatus.value=`草稿已保存 ${time(result.saved_at)}`;if(clear){form.value=clone(baseline.value);draftConflicts.value=[];edits.delete(id)}}
  return true
 }catch(e){ElMessage.error((e as Error).message);return false}finally{draftSaving.value=false}
}
onBeforeUnmount(()=>{if(resolveTimer)clearTimeout(resolveTimer);resolveSequence++})
function beforeUnload(e:BeforeUnloadEvent){if(familyDirty.value||dirty.value||edits.size||busy.value||priceEditing.value||priceBusy.value||bulkPriceRows.value.length){e.preventDefault();e.returnValue=''}}
onActivated(()=>{if(props.initialStore&&filters.store!==props.initialStore){filters.store=props.initialStore;filters.page=1;load()}})
function priceFinished(event:Event){const d=(event as CustomEvent).detail;for(const r of [...rows.value,...(selected.value?[selected.value]:[])]){if(r.id!==d.pk)continue;if(r.pending_price?.id===d.id)r.pending_price=null;if(d.pricing)r.pricing={...r.pricing,...d.pricing}}}
onMounted(()=>{window.addEventListener('erp:price-finished',priceFinished);if(props.listingId)void loadEditor(props.listingId);else void load();window.addEventListener('beforeunload',beforeUnload)})
onBeforeUnmount(()=>{disposed=true;listingRequest++;window.removeEventListener('erp:price-finished',priceFinished);window.removeEventListener('beforeunload',beforeUnload);if(arrivalPoll)clearTimeout(arrivalPoll)})
</script>
<template>

 <el-dialog v-model="columnsOpen" title="自定义列" width="480px" class="listing-columns-dialog">
 <p>勾选要展示的列，拖动手柄或使用上下箭头调整顺序。</p><div class="listing-column-options"><div v-for="(column,index) in draftColumns" :key="column.key" class="listing-column-option" :data-column="column.key" :class="{'column-dragging':draggingColumn===column.key,'column-drop-before':columnDropTarget===column.key&&!columnDropAfter,'column-drop-after':columnDropTarget===column.key&&columnDropAfter}" @dragover="overColumn($event,column.key)" @drop="dropColumn($event,column.key)"><span class="column-drag-handle" :class="{'is-fixed':column.key==='actions'}" :draggable="column.key!=='actions'" :title="column.key==='actions'?'操作列固定在右侧':'拖动调整顺序'" @dragstart="startColumnDrag($event,column.key)" @dragend="endColumnDrag">⠿</span><el-checkbox v-model="column.visible">{{listingColumnLabels[column.key]}}{{column.key==='actions'?'（固定右侧）':''}}</el-checkbox><el-button :disabled="index===0||column.key==='actions'" :aria-label="`上移${listingColumnLabels[column.key]}`" @click="moveColumn(index,-1)">↑</el-button><el-button :disabled="index>=draftColumns.length-2||column.key==='actions'" :aria-label="`下移${listingColumnLabels[column.key]}`" @click="moveColumn(index,1)">↓</el-button></div></div>
 <template #footer><el-button @click="draftColumns=defaultListingColumns.map(key=>({key,visible:true}))">恢复默认</el-button><el-button @click="columnsOpen=false">取消</el-button><el-button type="primary" @click="saveColumns">保存</el-button></template></el-dialog>
 <ListingIncomeDialog :row="incomeRow" @close="incomeRow=null" @calculated="d=>{incomeResults[d.listing_id]=d;load(true)}"/>
 <ListingBulkLinkDialog v-if="bulkLinkRows.length" :rows="bulkLinkRows" @close="bulkLinkRows=[]" @saved="load()"/>
 <ListingProductDialog :row="linkRow" @close="linkRow=null" @saved="load()"/>
 <ListingArrivalDialog :row="arrivalRow" @close="arrivalRow=null"/>
 <ListingBulkPriceDialog v-if="bulkPriceRows.length" :rows="bulkPriceRows" @close="bulkPriceRows=[]" @saved="load()" @busy="v=>priceBusy=v"/>
 <ListingPriceDialog :row="priceRow" @close="priceRow=null" @saved="load()" @editing="v=>priceEditing=v" @busy="v=>priceBusy=v"/>
 <ListingSubmitPreview :preview="preview" :checking="checking" :validation-error="previewError" :listing-id="selected?.id||0" @close="closePreview" @submitted="submitted" @busy="v=>busy=v||submissionRefreshing"/>
 <el-alert v-if="error" :title="error" type="error" class="error-alert" :closable="false"/>
 <template v-if="!selected&&!listingId">
 
 <section class="panel listing-results" :style="{...dockStyle,'--listing-sticky-top':listingHeaderTop+'px'}"><form ref="listingFilters" class="filters listing-filters" @submit.prevent="search"><el-input v-model="filters.q" class="keyword" placeholder="搜索 SKU / ASIN / 标题 / 品名" clearable :prefix-icon="Search"/><el-select v-model="filters.store" :value-on-clear="''" aria-label="店铺筛选" placeholder="全部店铺" clearable style="width:150px" @change="search"><el-option v-for="store in stores" :key="store" :value="store" :label="store"/></el-select><CountryMultiSelect v-model="filters.marketplace" aria-label="站点筛选" placeholder="全部站点" clearable style="width:130px" @change="search"><el-option v-for="market in orderedCountries(markets)" :key="market" :value="market" :label="`${marketNames[market]||market} · ${market}`"/></CountryMultiSelect><el-select v-model="filters.sort_period" aria-label="排序指标" style="width:145px" @change="search"><el-option v-for="(label,k) in {today:'今日销量',yesterday:'昨日销量','7':'7天销量','14':'14天销量','30':'30天销量',fba_available:'FBA可售库存'}" :key="k" :value="k" :label="label"/></el-select><el-select v-model="filters.sort_order" aria-label="排序方向" style="width:100px" @change="search"><el-option value="desc" label="降序"/><el-option value="asc" label="升序"/></el-select><el-button type="primary" native-type="submit">查询</el-button><el-checkbox v-model="filters.unlinked_only" @change="search" title="仅展示没有关联标品的 Listing">未关联</el-checkbox><el-button v-if="can('listing','operate')" :disabled="!checked.some(selectablePrice)||loading" @click="openBulkPrice">批量调价{{checked.length?`（${checked.length}）`:''}}</el-button><el-button v-if="can('listing','operate')" :disabled="!checked.length||loading" @click="bulkLinkRows=clone(checked)">批量关联{{checked.length?`（${checked.length}）`:''}}</el-button><el-button @click="Object.assign(filters,{q:'',store:props.initialStore||'',marketplace:'',unlinked_only:false,sort_period:'today',sort_order:'desc',page:1});load()">重置</el-button><el-button :icon="Refresh" @click="load()">刷新列表</el-button><TableReset table-key="ListingPanel/table-1"/><el-button class="listing-custom-columns" @click="openColumns">自定义列</el-button></form>
 <template v-if="true"><el-table data-width-key="ListingPanel/table-1" @header-contextmenu="(column: any, event: MouseEvent) => tableWidths.resetColumn('table-1', column, event)" ref="listingTable" @selection-change="(items:Listing[])=>checked=items" class="listing-table" show-summary :summary-method="listingSummaries" border :key="tableVersion" :data="rows" @header-dragend="resizeColumn" v-loading="loading" row-key="id" @row-dblclick="(row:Listing,column:any)=>{if(column.type!=='selection')open(row)}"><el-table-column v-if="can('listing','operate')" type="selection" column-key="selection" width="36" :resizable="false" class-name="listing-selection-cell" /><template v-for="columnKey in orderedListingColumns" :key="columnKey"><el-table-column v-if="columnKey==='product'" column-key="product" label="商品" :width="columnWidths.product||250"><template #default="{row}"><ListingCompactCell><div class="listing-product"><el-image :src="row.image_url" fit="contain" class="listing-thumb"><template #error><el-icon><Box/></el-icon></template></el-image><div class="listing-product-copy"><div class="identifier-line"><button class="order-link" :title="row.sku" @click="open(row)">{{row.sku}}</button><CopyValue label="SKU" :value="row.sku"/></div></div></div></ListingCompactCell></template></el-table-column>
<el-table-column v-if="columnKey==='localName'" column-key="localName" label="品名" :width="columnWidths.localName||170" show-overflow-tooltip><template #default="{row}"><ListingCompactCell :details="''"><template v-if="row.local_product"><div class="identifier-line local-product-id"><button type="button" class="order-link listing-product-link" :title="`查看产品详情：${row.local_product.code}`" @click.stop="emit('open-product',row.local_product.id)" @dblclick.stop>{{row.local_product.code}}</button><CopyValue label="标品编码" :value="row.local_product.code"/></div><div>{{row.local_product.name}}</div></template></ListingCompactCell></template></el-table-column>
<el-table-column v-if="columnKey==='status'" column-key="status" label="状态" :width="Math.max(columnWidths.status||200,180)"><template #default="{row}"><ListingCompactCell :details="ratingTip(row)"><div class="listing-status-line"><el-tag :type="row.statuses.includes('BUYABLE')?'success':'info'">{{row.statuses.includes('BUYABLE')?'可售':row.buyable===null?'状态待同步':'不可售'}}</el-tag><span class="listing-rating" :title="ratingTip(row)"><template v-if="rating(row)?.count!=null">{{rating(row).stars!=null?rating(row).stars.toFixed(1)+'★':'—'}}（{{Number(rating(row).count).toLocaleString('zh-CN')}}）</template><template v-else>评分 {{rating(row)?.status==='loading'?'…':'—'}}</template></span></div><div class="compact-note cell-sub">{{row.issue_count}} 项接口问题</div></ListingCompactCell></template></el-table-column>
<el-table-column v-if="columnKey==='store'" column-key="store" label="店铺 / 站点" :width="columnWidths.store||105"><template #default="{row}"><ListingCompactCell :details="''">{{row.store}}<div class="cell-sub">{{marketNames[row.marketplace]||row.marketplace}} · {{row.marketplace}}</div></ListingCompactCell></template></el-table-column>
<el-table-column v-if="columnKey==='pricing'" column-key="pricing" label="售价｜促销价" :width="columnWidths.pricing||155" align="center"><template #default="{row}"><ListingCompactCell :details="''"><div v-if="pendingPrice(row)" class="pending-price" title="后台调价处理中；亚马逊受理成功后显示新价格。"><div v-if="pendingPrice(row)!.promotion_only">售价：{{priceText(row.pricing.price)}}（保持不变）</div><div v-else>售价：<strong>调价中 {{priceText(pendingPrice(row)!.price)}}</strong></div><div v-if="pendingPrice(row)!.price_only">促销：{{saleText(row)}}（保持不变）</div><div v-else>促销：<strong>{{pendingPrice(row)!.sale_price===null?(row.pricing.sale_price!==null?'取消中':'—'):'调价中 '+priceText(pendingPrice(row)!.sale_price)}}</strong></div></div><div v-else class="metric-values" :title="row.pricing.price_source==='accepted_submission'?'亚马逊已受理的提交价格，实际生效以亚马逊为准':row.pricing.price_source==='current_offer'?'亚马逊当前普通买家报价；未返回常规售价':'常规售价'">{{priceText(row.pricing.price)}} <i>｜</i> <el-tooltip :content="`促销：${row.pricing.sale_price||'无'}，${row.pricing.sale_start||'—'} 至 ${row.pricing.sale_end||'—'}；${row.pricing.sale_status==='expired'?'已过期':row.pricing.sale_status==='scheduled'?'尚未开始':row.pricing.sale_status==='active'?'生效中':'无生效促销'}`"><span>{{saleText(row)}}</span></el-tooltip></div><div class="price-row-actions"><span class="muted">{{row.pricing.currency||'未返回币种'}}</span><el-button type="primary" link v-if="can('listing','operate')" @click.stop="priceRow=row">调价</el-button></div></ListingCompactCell></template></el-table-column>
<el-table-column v-if="columnKey==='salesToday'" column-key="salesToday" class-name="listing-metric-cell" align="center" :width="columnWidths.salesToday||80"><template #header><el-tooltip content="今日当地零点至最近同步时点的下单件数，排除取消订单"><span class="metric-heading">销量 <el-icon><InfoFilled/></el-icon></span></el-tooltip></template><template #default="{row}"><ListingCompactCell :details="''"><div class="metric-stack"><el-tooltip :content="`今日销量；${row.sales.timezone}；订单截至 ${time(row.sales.as_of)}`"><span class="metric-values">{{salesText(row,'today')}}</span></el-tooltip><div class="metric-notes"></div></div></ListingCompactCell></template></el-table-column>
<el-table-column v-if="columnKey==='salesPeriods'" column-key="salesPeriods" class-name="listing-metric-cell" align="center" :width="columnWidths.salesPeriods||225"><template #header><el-tooltip content="昨天及截至昨天的近 7/14/30 个完整自然日；按站点当地日期，下单商品件数，排除取消订单，* 表示数据未补齐"><span class="metric-heading">昨天｜7｜14｜30天销量 <el-icon><InfoFilled/></el-icon></span></el-tooltip></template><template #default="{row}"><ListingCompactCell :details="`销量按 ${row.sales.timezone}；截至 ${time(row.sales.as_of)}`"><div class="metric-stack"><div class="metric-values"><template v-for="(key,i) in ['yesterday','7','14','30']" :key="key"><i v-if="i">｜</i>{{salesText(row,key)}}</template></div><div class="compact-note metric-notes"><div class="compact-note cell-sub" v-if="['yesterday','7','14','30'].some(key=>!row.sales.values[key]?.complete)">历史数据待补齐</div></div></div></ListingCompactCell></template></el-table-column>
<el-table-column v-if="columnKey==='inventory'" column-key="inventoryFba" class-name="listing-metric-cell" align="center" :width="columnWidths.inventoryFba||240"><template #header><el-tooltip content="可售＝可配送库存；接收中＝亚马逊接收中；待调仓＝亚马逊仓库之间调拨的库存。"><span class="metric-heading">FBA可售｜接收中｜待调仓 <el-icon><InfoFilled/></el-icon></span></el-tooltip></template><template #default="{row}"><ListingCompactCell :details="stockTip(row)"><div class="metric-values">{{row.inventory.available??'—'}} <i>｜</i> {{row.inventory.receiving??'—'}} <i>｜</i> {{row.inventory.transfer??'—'}}</div></ListingCompactCell></template></el-table-column>
<el-table-column v-if="columnKey==='availableDays'" column-key="availableDays" label="可售天数" align="center" :width="columnWidths.availableDays||115">
 <template #header><el-tooltip content="（FBA可售＋接收中＋待调仓）× 7 ÷ 近7天销量，向下取整。欧洲共享库存只计一次，合并同店铺、同SKU和ASIN的欧洲站销量，英国单独计算。合计销量为0时显示365天。"><span class="metric-heading">可售天数 <el-icon><InfoFilled/></el-icon></span></el-tooltip></template>
 <template #default="{row}"><span class="listing-available-days" :title="row.sales.cover_units_7!=null?'计算用近7天销量合计 '+row.sales.cover_units_7+' 件':undefined">{{availableDays(row)}}</span></template>
</el-table-column>
<el-table-column v-if="columnKey==='inventoryFlow'" column-key="inventoryFlow" class-name="listing-metric-cell" align="center" :width="columnWidths.inventoryFlow||220"><template #header><el-tooltip content="入库中＝亚马逊仓内处理中；在途＝亚马逊已发货未接收口径；本地＝店铺绑定且有权限访问的本地仓库中，关联标品的可用数量（扣除锁定，不含采购待到货）。同一标品在多个站点共享本地库存。"><span class="metric-heading">入库中｜在途｜本地 <el-icon><InfoFilled/></el-icon></span></el-tooltip></template><template #default="{row}"><ListingCompactCell :details="stockTip(row)+'；'+localStockTip(row)"><div class="metric-values">{{row.inventory.processing??'—'}} <i>｜</i> {{row.inventory.shipped??'—'}} <i>｜</i> {{row.local_inventory?.available??'—'}}</div></ListingCompactCell></template></el-table-column>
<el-table-column v-if="columnKey==='arrivals'" column-key="arrivals" class-name="listing-metric-cell" align="center" :width="columnWidths.arrivals||205"><template #header><el-tooltip content="未来 15/30/60 天内累计预计到仓件数（含今天）；按当前站点计划的送达窗口结束日期统计。三个数字不能相加；* 表示有缺失或逾期数据。点击数字查看货件。"><span class="metric-heading">15天｜30天｜60天内到达 <el-icon><InfoFilled/></el-icon></span></el-tooltip></template><template #default="{row}"><ListingCompactCell :details="''"><div class="metric-stack"><button class="arrival-link metric-values" @click.stop="arrivalRow=row" :aria-label="`${row.sku} 预计到达明细`"><template v-for="(days,i) in ['15','30','60']" :key="days"><i v-if="i">｜</i>{{row.arrivals.values[days]??'—'}}</template><sup v-if="row.arrivals.partial">*</sup></button><div class="compact-note metric-notes"><div class="compact-note cell-sub arrival-note">{{['queued','running'].includes(row.arrivals.status)?'正在同步…':row.arrivals.error?'同步异常，请查看明细':row.arrivals.unknown+row.arrivals.unverified?`待核对 ${row.arrivals.unknown+row.arrivals.unverified} 件`:row.arrivals.overdue?`已逾期 ${row.arrivals.overdue} 件`:!row.arrivals.synced_at?'尚未同步':row.arrivals.stale?'到达数据待刷新':row.arrivals.later?`60天后 ${row.arrivals.later} 件`:'预计到仓 · 点击查看'}}</div></div></div></ListingCompactCell></template></el-table-column>
<el-table-column v-if="columnKey==='fbaFees'" column-key="fbaFees" class-name="listing-fba-fees-cell" label="FBA运费｜尺寸重量" :width="columnWidths.fbaFees||220" align="center"><template #default="{row}"><ListingCompactCell :details="''" expanded><template v-if="row.fees?.fba?.length"><div v-for="v in row.fees.fba" :key="v.currency+v.basis"><b>{{v.currency}} {{v.min==null?'—':Number(v.min).toFixed(2)}}{{v.max!==v.min?'～'+Number(v.max).toFixed(2):''}}</b><div v-for="(m,i) in v.measurements||[]" :key="i" class="cell-sub listing-fba-measurement" title="亚马逊费用报告中的含包装尺寸、体积及重量；不是自填商品尺寸"><span v-if="m['longest-side']&&m['median-side']&&m['shortest-side']">{{m['longest-side']}}×{{m['median-side']}}×{{m['shortest-side']}} {{feeUnit(m['unit-of-dimension'])}}</span><span v-if="m['item-volume']"> · {{m['item-volume']}} {{feeUnit(m['volume-units'])}}</span><span v-if="feeWeight(m['item-package-weight'])"> · {{feeWeight(m['item-package-weight'])}} {{feeUnit(m['unit-of-weight'])}}</span></div><div v-if="v.basis" class="compact-note cell-sub">{{v.basis}}</div></div></template><span v-else>{{row.fees?.sources?.fees?.at?'报告未返回该 ASIN':'尚未同步'}}</span><div v-if="row.fees?.sources?.fees?.error||row.fees?.sources?.fees?.stale" class="compact-note cell-sub">{{row.fees.sources.fees.error?'同步异常，旧值保留':'费用快照待刷新'}}</div><div class="compact-note cell-sub">{{row.fees?.sources?.fees?.at?time(row.fees.sources.fees.at):'设置 → 商品费用报告'}}</div></ListingCompactCell></template></el-table-column>
<el-table-column v-if="columnKey==='actualFreight'" column-key="actualFreight" label="实际平均头程" :width="columnWidths.actualFreight||150" align="right">
 <template #default="{row}"><div v-for="cost in row.actual_freight" :key="cost.currency">{{freightPrice(cost)}}</div><span v-if="!row.actual_freight?.length">—</span></template>
</el-table-column>
<el-table-column v-if="columnKey==='storageFees'" column-key="storageFees" align="center" label="当月／预计超龄仓储费" :width="columnWidths.storageFees||260"><template #default="{row}"><ListingCompactCell :details="row.fees?.storage_estimate?.note||'同步每日库存及体积费率后计算'"><el-tooltip :content="row.fees?.storage_estimate?.note||'同步每日库存及体积费率后计算'"><div>整月预估：<span v-for="v in row.fees?.storage_estimate?.amounts||[]">{{v.currency}} {{v.amount}} </span><span v-if="!row.fees?.storage_estimate?.complete">—</span></div></el-tooltip><div>预计超龄：<span v-for="v in row.fees?.aged_estimate?.amounts||[]">{{v.currency}} {{v.amount}} </span><span v-if="!row.fees?.aged_estimate?.complete">—</span></div><div class="compact-note cell-sub">{{row.fees?.aged_estimate?.complete?'亚马逊预估 · '+row.fees.aged_estimate.snapshot_date:row.fees?.aged_estimate?.reason||'库存健康报告待同步'}}</div><div v-if="row.fees?.sources?.storage?.error||row.fees?.sources?.ledger?.error||row.fees?.sources?.['planning-'+row.marketplace]?.error" class="compact-note cell-sub">同步异常，旧值保留</div></ListingCompactCell></template></el-table-column>
<el-table-column v-if="columnKey==='adsCost'" column-key="adsCost" class-name="listing-metric-cell" align="center" label="昨｜7｜14｜30天广告费" :width="columnWidths.adsCost||255"><template #default="{row}"><ListingCompactCell :details="row.fees?.advertising?.note||'请先同步广告日报'"><div class="metric-stack"><el-tooltip :content="row.fees?.advertising?.note||'请先同步广告日报'"><div class="metric-values"><template v-for="(k,i) in ['yesterday','7','14','30']"><i v-if="i">｜</i>{{row.fees?.advertising?.values?.[k]?.amount==null?'—':Number(row.fees.advertising.values[k].amount).toFixed(2)}}</template></div></el-tooltip><div class="compact-note metric-notes"><div class="compact-note cell-sub">{{row.fees?.advertising?.currency||''}} · SP 商品推广</div><div class="compact-note cell-sub" v-if="!row.fees?.advertising?.values?.['30']?.complete">日报待补齐</div></div></div></ListingCompactCell></template></el-table-column>
<el-table-column v-if="columnKey==='actions'" column-key="actions" label="操作" fixed="right" :width="Math.max(columnWidths.actions||200,200)"><template #default="{row}"><div class="listing-row-actions" @click.stop><el-button type="primary" link @click="incomeRow=row">计算</el-button><el-button type="primary" link v-if="can('advertising')" @click="emit('open-ads',row)">广告</el-button><el-dropdown trigger="click"><el-button type="primary" link>操作<el-icon class="el-icon--right"><ArrowDown/></el-icon></el-button><template #dropdown><el-dropdown-menu><el-dropdown-item @click="open(row)">{{can('listing','operate')?'编辑':'查看'}}</el-dropdown-item><el-dropdown-item v-if="can('listing','operate')" @click="linkRow=row">关联</el-dropdown-item><el-dropdown-item @click="logRow=row">日志</el-dropdown-item></el-dropdown-menu></template></el-dropdown></div></template></el-table-column>
<el-table-column v-if="columnKey==='asin'" column-key="asin" label="ASIN" :width="columnWidths.asin||145" ><template #default="{row}"><ListingCompactCell ><div class="identifier-line"><a v-if="row.asin&&row.public_url" class="listing-asin-link" :href="row.public_url" target="_blank" rel="noopener noreferrer" :title="`打开 ${row.store} · ${marketNames[row.marketplace]||row.marketplace} 商品前台`" @click.stop @dblclick.stop>{{row.asin}}</a><span v-else>{{row.asin||'—'}}</span><CopyValue label="ASIN" :value="row.asin"/></div></ListingCompactCell></template></el-table-column>
<el-table-column v-if="columnKey==='fnsku'" column-key="fnsku" label="FNSKU" :width="columnWidths.fnsku||145"><template #default="{row}"><ListingCompactCell><div class="identifier-line"><span>{{row.fnsku||'—'}}</span><CopyValue label="FNSKU" :value="row.fnsku"/></div></ListingCompactCell></template></el-table-column>
<el-table-column v-if="columnKey==='brand'" column-key="brand" label="品牌" :width="columnWidths.brand||120" ><template #default="{row}"><ListingCompactCell >{{row.brand||'—'}}</ListingCompactCell></template></el-table-column>
<el-table-column v-if="columnKey==='title'" column-key="title" label="标题" :width="columnWidths.title||280" ><template #default="{row}"><ListingCompactCell >{{row.title||'—'}}</ListingCompactCell></template></el-table-column>
<el-table-column v-if="columnKey==='referralFee'" column-key="referralFee" label="销售佣金" :width="columnWidths.referralFee||125" align="center"><template #default="{row}"><ListingCompactCell :details="commissionTip(row)">{{row.fees?.referral?.amount==null?'—':row.fees.referral.currency+' '+Number(row.fees.referral.amount).toFixed(2)}}</ListingCompactCell></template></el-table-column></template><template #empty><el-empty description="没有匹配的 Listing"/></template></el-table></template><div ref="listingPagination" class="listing-pagination"><AppPagination v-model:current-page="filters.page" :total="total" @change="load()" v-model:page-size="filters.page_size"/></div></section>
 </template>
 <template v-else-if="selected">
 <div class="listing-detail-toolbar"><el-button :icon="ArrowLeft" @click="back">返回列表</el-button><div class="ld-actions"><span class="muted">{{dirty?`有 ${Object.keys(changes).length} 项未提交修改`:'当前为亚马逊读取信息'}}</span><el-button type="primary" :loading="busy" :disabled="!dirty||!can('listing','operate')" @click="showPreview">提交预览</el-button></div></div>
 <div class="listing-hero panel"><el-image :src="selected.image_url" fit="contain" class="hero-image"/><div class="hero-copy"><div class="eyebrow">{{selected.store}} · {{marketNames[selected.marketplace]||selected.marketplace}}</div><div class="identifier-line"><h2>{{selected.sku}}</h2><CopyValue label="SKU" :value="selected.sku"/></div><div class="identifier-line muted"><span>ASIN：{{selected.asin||'未返回'}}</span><CopyValue label="ASIN" :value="selected.asin"/></div><div class="identifier-line muted"><span>FNSKU：{{selected.fnsku||'未返回'}}</span><CopyValue label="FNSKU" :value="selected.fnsku"/></div><p>{{selected.title}}</p><el-tag effect="plain">{{typeNames[selected.product_type]||selected.product_type}}</el-tag></div><div class="hero-meta"><span>最近读取</span><b>{{time(selected.synced_at)}}</b><span>当前属性 {{selected.attribute_count}} 项</span></div></div>
 <p v-if="!selected.template||selected.template_error" class="listing-note">{{busy?'正在加载品类编辑模板…':'品类编辑模板尚未就绪，请重试加载；也可在设置 → 同步数据中重新初始化 Listing。'}} <el-button v-if="can('listing','operate')" :loading="busy" @click="loadTemplate">加载编辑模板</el-button></p>
 <p v-if="selected.catalog_error||(!selected.catalog_data&&!selected.catalog_notice)" class="listing-note">目录资料包括图片、分类等，未就绪时不影响已加载模板的字段编辑。<el-button v-if="can('listing','operate')" :disabled="!selected.asin" :loading="busy" @click="loadCatalog">加载目录信息</el-button></p>
 <p class="listing-note">草稿保存在 ERP，重新打开后继续编辑。绿色勾提交单项，多项修改可预览后提交。<el-button :loading="draftSaving" :disabled="busy||!can('listing','operate')" @click="saveEditorDraft()">保存草稿</el-button><el-button :disabled="busy||draftSaving||!can('listing','operate')" @click="saveEditorDraft(true)">放弃草稿</el-button><span>{{draftStatus}}</span></p>
 <p v-if="selected.catalog_notice&&!selected.catalog_error" class="muted">{{selected.catalog_notice}}</p>
 <el-alert v-if="selected.sync_error||selected.template_error||selected.catalog_error" :title="selected.sync_error||selected.template_error||selected.catalog_error||''" type="warning" :closable="false"/>
 <div class="panel listing-detail-body"><el-tabs v-model="section">
 <el-tab-pane label="编辑商品信息" name="editor"><el-alert v-if="draftConflicts.length" title="以下草稿属性的线上值已变化，请核对后再提交" type="warning" :closable="false"><p>{{draftConflicts.map(k=>selected!.edit_fields.find(f=>f.key===k)?.label||k).join('、')}}</p><details v-for="key in draftConflicts" :key="key"><summary>{{selected.edit_fields.find(f=>f.key===key)?.label||key}}</summary><p>当前线上值</p><ListingValue :value="selected.attributes[key]"/><p>草稿内容</p><ListingValue :value="form[key]"/></details><el-checkbox v-model="draftAcknowledged">已核对，保留我的草稿修改</el-checkbox></el-alert><ListingAttributeEditor ref="attributeEditor" @busy="v=>busy=v" @dirty="v=>familyDirty=v" :detail="selected" :form="form" :baseline="baseline" :disabled="busy||draftSaving||!can('listing','operate')" :issues="editorIssues" :resolving="resolving" @submit="submitInput" @change="(key,value)=>form[key]=value"/></el-tab-pane>
 <el-tab-pane :label="`问题与状态 (${selected.issue_count})`" name="issues"><div class="listing-tab-content"><template v-if="true"><TableReset table-key="ListingPanel/table-2"/><el-table border data-width-key="ListingPanel/table-2" @header-dragend="(width: number, _old: number, column: any) => tableWidths.resize('table-2', width, column)" @header-contextmenu="(column: any, event: MouseEvent) => tableWidths.resetColumn('table-2', column, event)" :data="selected.listing_data.issues"><el-table-column :column-key="'severity'" prop="severity" label="级别" :width="tableWidths.width('table-2', 'severity', '100')"/><el-table-column :column-key="'code'" prop="code" label="编号" :width="tableWidths.width('table-2', 'code', '110')"/><el-table-column :column-key="'message'" :width="tableWidths.width('table-2', 'message', undefined)" prop="message" label="亚马逊说明"/></el-table></template><h3>父子与变体关系</h3><ListingValue :value="selected.listing_data.relationships"/></div></el-tab-pane>
 <el-tab-pane label="提交记录" name="submissions"><div class="listing-tab-content"><el-empty v-if="!selected.submissions.length" description="还没有正式提交记录"/><div v-for="record in selected.submissions" :key="record.id" class="submission-record"><div><strong>{{({submitting:'提交结果待确认',accepted:'已受理，待回读确认',verified:'回读已确认',rejected:'未接受',unknown:'结果待核对'} as Record<string,string>)[record.status]||record.status}}</strong> · {{time(record.created_at)}} <el-button v-if="record.status!=='rejected'" link :disabled="busy||!can('listing','operate')" @click="verify(record)">核对结果</el-button></div><p>{{record.message}}</p><p v-for="(issue,i) in record.response?.readback_issues||record.response?.issues||[]" :key="i">{{issue.code}} · {{issue.message}}</p><details><summary>查看本次提交内容</summary><div v-for="(v,key) in record.proposed" :key="key"><h3>{{selected.edit_fields.find(f=>f.key===key)?.label||key}}</h3><ListingEditorRead :value="v" :schema="selected.edit_fields.find(f=>f.key===key)?.schema"/></div></details></div></div></el-tab-pane>
 <el-tab-pane label="日志" name="history"><div class="listing-tab-content"><ListingLog v-if="section==='history'" :listing-id="selected.id"/></div></el-tab-pane>
 </el-tabs></div>
 <div class="editor-footer"><span>{{draftStatus}} · {{Object.keys(changes).length}} 项待提交</span><el-button type="primary" :loading="busy" :disabled="!dirty||draftSaving||resolving||!can('listing','operate')" @click="showPreview">预览并提交</el-button></div>
 </template>
<el-dialog :model-value="!!logRow" :title="'Listing 日志 · '+(logRow?.sku||'')" width="min(1280px, 96vw)" @close="logRow=null"><ListingLog v-if="logRow" :listing-id="logRow.id"/></el-dialog>
</template>
<style scoped>
.listing-row-actions{display:flex;align-items:center;gap:12px;white-space:nowrap}.listing-row-actions>.el-button+.el-button{margin-left:0}
.listing-detail-body{overflow:visible}.listing-detail-body :deep(.el-tabs__content){overflow:visible}.listing-detail-body :deep(.el-tab-pane){overflow:visible}.editor-footer{position:sticky;bottom:0;z-index:900;background:#fff;border-top:1px solid #dfe8e3;padding:14px 22px;display:flex;align-items:center;justify-content:space-between;gap:12px}.editor-footer>span{font-size:12px;color:#718679}.listing-status-line{display:flex;align-items:center;gap:7px;flex-wrap:wrap}.listing-rating{font-size:12px;color:#69877a;white-space:nowrap}
.listing-results{overflow:visible;padding-bottom:var(--listing-dock-height,120px)}
.listing-results>.listing-filters{position:sticky;top:46px;z-index:902;background:white}
.listing-results>.listing-table{overflow:visible}
.listing-results>.listing-table :deep(.el-table__inner-wrapper){overflow:visible}
.listing-results>.listing-table :deep(.el-table__header-wrapper){position:sticky;top:var(--listing-sticky-top);z-index:901;background:#f7faf8;box-shadow:0 2px 4px #183d2910}

.pending-price{font-size:12px;line-height:1.6;white-space:normal}.pending-price strong{color:#b7791f;font-weight:600}

.metrics-note{font-size:11px;color:#89978e;margin:0;padding:0 22px 12px;line-height:1.7}.metric-heading{display:inline-flex;align-items:center;gap:4px}.metric-heading .el-icon{color:#a3b4ab}.metric-values{font-size:14px;font-variant-numeric:tabular-nums;white-space:nowrap;color:#31473a}.metric-values i{font-style:normal;color:#bcc9c0;margin:0 3px}.price-row-actions{display:flex;align-items:center;gap:12px;margin-top:5px}.price-row-actions .el-button{font-size:12px}.listing-table :deep(td.el-table__cell){padding:4px 0}.listing-table :deep(.cell){padding-left:12px;padding-right:10px}.listing-table .listing-thumb{width:40px;height:40px}.listing-table .listing-product{gap:10px}.listing-table .listing-title{margin:0;font-size:11px;line-height:16px;-webkit-line-clamp:1}.listing-table .identifier-line{font-size:11px;line-height:1.25}.listing-table .fnsku-line{margin-top:0}.listing-table .cell-sub{margin-top:3px}.listing-table .order-link{font-size:11px}.listing-table .listing-product-copy{min-width:0}

.list-toolbar{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.list-toolbar .el-button{margin-left:0}.identifier-line{display:flex;align-items:center;gap:3px;flex-wrap:wrap;overflow-wrap:anywhere}.identifier-line .order-link{text-align:left;min-width:0;overflow-wrap:anywhere;white-space:normal}.listing-product-copy{min-width:0;flex:1}.fnsku-line{margin-top:3px}.hero-copy>.identifier-line{margin-bottom:6px}.identity-summary{margin:18px 0}.listing-table :deep(th .cell){border-right:2px solid #d5e1d9;text-align:center}.listing-table :deep(.listing-selection-cell .cell){padding-left:6px;padding-right:6px;text-align:center;border-right:0}.listing-table :deep(.el-table__cell){border-right-color:#edf2ef}.resize-hint{font-size:11px}

.listing-intro{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:20px 24px;background:#eaf3ee;border:1px solid #dfebe3;border-radius:10px;margin-bottom:18px}.listing-intro b{font-size:15px;color:#315d48}.listing-intro p{font-size:12px;color:#71907c;margin:9px 0 0}.listing-product{display:flex;gap:16px;align-items:center}.listing-thumb{width:68px;height:68px;flex-shrink:0;border:1px solid #edf1ed;border-radius:8px;background:#fff}.listing-title{font-size:12px;line-height:1.6;margin:7px 0;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}.type-code{font-size:9px;overflow-wrap:anywhere;display:block}.listing-detail-toolbar{display:flex;justify-content:space-between;gap:12px;margin-bottom:18px;position:sticky;top:46px;z-index:902;background:#f5f7f6;padding:12px 0}.ld-actions{display:flex;align-items:center;gap:10px}.ld-actions .el-button{margin-left:0}.listing-hero{display:flex;align-items:center;gap:22px;padding:24px}.hero-image{width:100px;height:100px;flex-shrink:0}.hero-copy{flex:1;min-width:0}.hero-copy h2{font-size:19px;margin:10px 0;overflow-wrap:anywhere}.hero-copy p{font-size:12px;line-height:1.7;margin:0 0 12px;color:#7a8d80}.hero-tags{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.hero-meta{display:grid;gap:9px;font-size:10px;color:#8a9c8f;min-width:170px}.hero-meta b{font-size:12px;color:#536d5b;font-weight:500}.listing-note{font-size:11px;line-height:1.7;color:#88988d;margin:16px 4px}.listing-detail-body{padding:12px 24px}.listing-tab-content{padding:14px 0 24px;max-width:1250px;margin:0 auto}.section-caption{display:flex;align-items:center;justify-content:space-between;gap:14px;margin-bottom:9px}.section-caption>span{font-size:11px;color:#92a095}.listing-tab-content h3{font-size:14px;color:#4f6b58;margin:24px 0 16px}.catalog-compare{padding-top:14px}.catalog-images{display:flex;flex-wrap:wrap;gap:12px;margin-top:20px}.catalog-images .el-image{height:100px;width:100px;border:1px solid #e9eee9;border-radius:8px}.diff-card{border:1px solid #e3eae5;border-radius:9px;margin-top:18px;overflow:hidden}.diff-title{display:flex;justify-content:space-between;align-items:center;background:#f6f9f7;padding:14px 18px;font-size:13px}.diff-columns{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px;padding:18px}.diff-columns>div{min-width:0;max-height:360px;overflow:auto}.diff-columns h4{font-size:11px;color:#8a9b90;margin:0 0 12px}.diff-actions{padding:0 18px 18px;text-align:right}@media(max-width:1100px){.hero-meta{display:none}.ld-actions>.muted{display:none}.listing-detail-body{padding:10px 16px}.section-caption{flex-wrap:wrap}}@media(max-width:760px){.listing-intro{align-items:flex-start;flex-direction:column}.listing-detail-toolbar{flex-wrap:wrap}.listing-hero{padding:16px;gap:12px}.hero-image{width:65px;height:65px}.hero-copy h2{font-size:15px}.diff-columns{grid-template-columns:1fr}.hero-tags>.muted{display:none}}
.listing-table .identifier-line{flex-wrap:nowrap;white-space:nowrap;line-height:18px;height:18px}.listing-table .identifier-line .order-link{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;display:block;line-height:18px}.listing-table .identifier-line>span{overflow:hidden;text-overflow:ellipsis}.listing-table :deep(.copy-value){height:18px;min-height:18px;width:20px;padding:2px;flex-shrink:0}.listing-table .cell-sub{line-height:15px;margin-top:2px}.listing-table .metric-values{font-size:13px}.arrival-link{border:0;padding:0;background:none;color:#22765f;cursor:pointer;text-align:left}.arrival-link:hover{text-decoration:underline}.arrival-link sup{color:#b77e2a}.arrival-note{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.listing-pagination{position:fixed;left:var(--listing-dock-left);width:var(--listing-dock-width);bottom:0;box-sizing:border-box;padding:0 12px;display:flex;justify-content:flex-end;background:#fff;z-index:904;border-top:1px solid #e0e8e3}.listing-pagination :deep(.app-pagination){padding:10px 0}.listing-table :deep(.el-table__footer-wrapper){display:block!important;position:fixed;left:var(--listing-dock-left);width:var(--listing-dock-width)!important;bottom:var(--listing-pagination-height);z-index:903;background:#f1f7f3;box-shadow:0 -2px 8px #183d2914;overflow-x:auto}.listing-table :deep(.el-table__footer td){background:#f1f7f3;font-weight:600;text-align:center;padding:10px 0}.listing-table :deep(.listing-summary-values),.listing-table :deep(.listing-summary-ads){font-size:12px;white-space:nowrap;line-height:20px}.listing-table :deep(.listing-summary-values),.listing-table :deep(.listing-summary-ads>div){overflow:hidden;text-overflow:ellipsis}.listing-table :deep(.listing-summary-label){font-size:12px;white-space:nowrap}.submission-record{border:1px solid #e2ebe5;padding:16px;border-radius:8px;margin-bottom:16px;font-size:12px;line-height:1.8}.submission-record summary{cursor:pointer;color:#237158}
.listing-table :deep(td.listing-metric-cell .cell){overflow:hidden}.metric-stack{line-height:18px}.metric-stack .metric-values{display:block;line-height:22px;white-space:nowrap}.metric-notes{position:absolute;left:0;right:0;top:100%;line-height:15px}.metric-notes .cell-sub{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}

.listing-custom-columns{margin-left:auto!important}
.listing-column-options{max-height:55vh;overflow:auto}.listing-column-option{display:flex;align-items:center;gap:6px;padding:4px 0}.listing-column-option .el-checkbox{flex:1;min-width:0}.listing-column-option .el-button{margin-left:0}
.listing-table :deep(td.el-table__cell){height:50px;padding:6px 0;vertical-align:middle}
.listing-table :deep(td.el-table__cell>.cell){line-height:18px;max-height:40px;overflow:hidden}
.listing-table .listing-thumb{width:36px;height:36px}.listing-table .listing-status-line{flex-wrap:nowrap;height:24px}
.listing-table .identifier-line{height:auto;min-height:18px;white-space:normal}.listing-table .identifier-line .order-link{white-space:normal;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;max-height:36px;overflow:hidden}
.listing-table .arrival-link{display:block;width:100%;text-align:center;line-height:18px}
.listing-table .price-row-actions{margin-top:0;line-height:18px;height:18px;justify-content:center}.listing-table .pending-price{line-height:18px}
.listing-table .metric-stack .metric-values{line-height:18px;white-space:normal}
.listing-asin-link{color:#22765f;text-decoration:none;overflow-wrap:anywhere}.listing-asin-link:hover{text-decoration:underline}
.column-drag-handle{cursor:grab;user-select:none;color:#8b9d93;padding:5px;font-size:20px;line-height:22px}.column-drag-handle:active{cursor:grabbing}.column-drag-handle.is-fixed{cursor:default;opacity:.25}.listing-column-option.column-dragging{opacity:.45}.listing-column-option.column-drop-before{box-shadow:inset 0 2px #22765f}.listing-column-option.column-drop-after{box-shadow:inset 0 -2px #22765f}
</style>

<style scoped>
.listing-table :deep(td.listing-fba-fees-cell>.cell){max-height:none;overflow:visible}
.listing-table .listing-fba-measurement{display:flex;flex-wrap:wrap;justify-content:center;gap:0 6px;margin-top:0;line-height:18px}
.listing-fba-measurement>span{min-width:0;overflow-wrap:anywhere}
</style>
