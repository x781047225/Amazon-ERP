<script setup lang="ts">
import {orderedCountries} from './countryOrder'

import {ref,computed,onMounted,onUnmounted,watch} from 'vue'
import {ElMessage} from 'element-plus'
import {api,session} from './session'
import {displayCurrency} from './currency'
import {useTableWidths} from './tableWidths'
const props=defineProps<{store:string}>()
const widths=useTableWidths('ProfitAnalysisPanel')
const store=ref(props.store),market=ref(''),currency=ref(displayCurrency.value),days=ref<number|'custom'>(30),range=ref<string[]>([])
const stores=ref<string[]>([]),markets=ref<string[]>([]),data=ref<any>(null),busy=ref(false),error=ref(''),metric=ref('c6'),page=ref(1),pageSize=ref(25)
const names:Record<string,string>={UK:'英国',DE:'德国',FR:'法国',IT:'意大利',ES:'西班牙',NL:'荷兰',BE:'比利时',PL:'波兰',SE:'瑞典',IE:'爱尔兰',AE:'阿联酋',SA:'沙特',US:'美国',CA:'加拿大',JP:'日本'}
type Column={key:string,group:string,label:string,kind:string,default:boolean,card:boolean}
const columns=computed<Column[]>(()=>data.value?.columns||[]),cards=computed(()=>columns.value.filter(c=>c.card))
const chosen=ref<string[]>([]),draft=ref<string[]>([]),columnSearch=ref(''),columnsOpen=ref(false)
const draggedColumn=ref(''),dropTarget=ref(''),dropAfter=ref(false)
function endColumnDrag(){draggedColumn.value='';dropTarget.value='';dropAfter.value=false}
function startColumnDrag(event:DragEvent,key:string){
 if((event.target as HTMLElement).closest('button')){event.preventDefault();return}
 draggedColumn.value=key
 if(event.dataTransfer){event.dataTransfer.effectAllowed='move';event.dataTransfer.setData('text/plain',key)}
}
function overColumn(event:DragEvent,key:string){
 if(!draggedColumn.value)return
 event.preventDefault();if(event.dataTransfer)event.dataTransfer.dropEffect='move'
 const rect=(event.currentTarget as HTMLElement).getBoundingClientRect()
 dropTarget.value=key;dropAfter.value=event.clientY>rect.top+rect.height/2
}
function scrollColumns(event:DragEvent){
 if(!draggedColumn.value)return
 const panel=event.currentTarget as HTMLElement,rect=panel.getBoundingClientRect()
 if(event.clientY<rect.top+40)panel.scrollTop-=18
 else if(event.clientY>rect.bottom-40)panel.scrollTop+=18
}
function dropColumn(event:DragEvent,key:string){
 event.preventDefault()
 const source=draggedColumn.value
 if(!source||source===key||!draft.value.includes(source)||!draft.value.includes(key)){endColumnDrag();return}
 const next=draft.value.filter(k=>k!==source)
 next.splice(next.indexOf(key)+(dropTarget.value===key&&dropAfter.value?1:0),0,source)
 draft.value=next;endColumnDrag()
}
const columnKey=()=>`erp-profit-columns:${session.value?.id}`
const selected=computed(()=>chosen.value.map(k=>columns.value.find(c=>c.key===k)).filter(Boolean) as Column[])
const groups=computed(()=>[...new Set(columns.value.filter(c=>(c.group+c.label).toLowerCase().includes(columnSearch.value.toLowerCase())).map(c=>c.group))])
const filtered=(group:string)=>columns.value.filter(c=>c.group===group&&(c.group+c.label).toLowerCase().includes(columnSearch.value.toLowerCase()))
function openColumns(){endColumnDrag();draft.value=[...chosen.value];columnSearch.value='';columnsOpen.value=true}
function saveColumns(){if(!draft.value.length){ElMessage.warning('请至少选择一个指标');return}chosen.value=[...draft.value];localStorage.setItem(columnKey(),JSON.stringify(chosen.value));columnsOpen.value=false}
function move(index:number,offset:number){const copy=[...draft.value];[copy[index],copy[index+offset]]=[copy[index+offset],copy[index]];draft.value=copy}
const today=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date())
function dates(){if(days.value==='custom')return range.value;const end=today(),start=new Date(end+'T00:00:00Z');start.setUTCDate(start.getUTCDate()-Number(days.value)+1);return [start.toISOString().slice(0,10),end]}
let seq=0
let activeRequest:AbortController|undefined
async function load(){
 const datesValue=dates();if(datesValue.length!==2){ElMessage.warning('请选择完整日期范围');return}if(!store.value)return
 const id=++seq;activeRequest?.abort();const controller=new AbortController();activeRequest=controller;busy.value=true;error.value='';data.value=null
 try{const d=await api('/finance/analysis?'+new URLSearchParams({store:store.value,marketplace:market.value||'',currency:currency.value,start:datesValue[0],end:datesValue[1]}),undefined,{signal:controller.signal});if(id!==seq)return;data.value=d;page.value=1
  if(!chosen.value.length){try{const saved=JSON.parse(localStorage.getItem(columnKey())||'null');if(Array.isArray(saved))chosen.value=saved.filter(k=>d.columns.some((c:Column)=>c.key===k))}catch{}if(!chosen.value.length)chosen.value=d.columns.filter((c:Column)=>c.default).map((c:Column)=>c.key)}
 }catch(e){if(id===seq)error.value=(e as Error).message}finally{if(id===seq)busy.value=false}
}
function format(value:any,kind='money'){if(value==null||value==='')return '—';const n=Number(value);return kind==='percent'?n.toLocaleString('zh-CN',{maximumFractionDigits:2})+'%':kind==='quantity'?n.toLocaleString('zh-CN',{maximumFractionDigits:0}):new Intl.NumberFormat('zh-CN',{style:'currency',currency:data.value?.currency||currency.value}).format(n)}
const sort=ref({key:'c6',order:'descending'})
const sorted=computed(()=>[...(data.value?.rows||[])].sort((a,b)=>{const x=a.values[sort.value.key],y=b.values[sort.value.key];if(x==null)return y==null?0:1;if(y==null)return -1;return (Number(x)-Number(y))*(sort.value.order==='ascending'?1:-1)}))
const rows=computed(()=>sorted.value.slice((page.value-1)*pageSize.value,page.value*pageSize.value))
function sortChange(e:any){sort.value={key:e.prop||'c6',order:e.order||'descending'};page.value=1}
const points=computed<any[]>(()=>data.value?.points||[])
const bounds=computed(()=>{const ns=points.value.map(p=>p.values[metric.value]).filter(v=>v!=null).map(Number);return {min:Math.min(0,...ns),max:Math.max(1,...ns)}})
const x=(i:number)=>80+i*1000/Math.max(1,points.value.length-1)
const y=(v:number)=>235-(v-bounds.value.min)/(bounds.value.max-bounds.value.min)*190
const path=computed(()=>{let active=false;return points.value.map((p,i)=>{const v=p.values[metric.value];if(v==null){active=false;return ''}const s=`${active?'L':'M'}${x(i)},${y(Number(v))}`;active=true;return s}).join(' ')})
const currentMetric=computed(()=>cards.value.find(c=>c.key===metric.value))
function summary({columns:tableColumns}:any){return tableColumns.map((c:any,i:number)=>i===0?'总计（含账户费用）':format(data.value?.summary[c.property],columns.value.find(f=>f.key===c.property)?.kind))}
onMounted(async()=>{try{const o=await api('/options');stores.value=o.stores;markets.value=o.order_markets||Object.keys(o.markets||{});if(!stores.value.includes(store.value))store.value=stores.value[0]||'';await load()}catch(e){error.value=(e as Error).message}})
watch(()=>props.store,v=>{store.value=v;void load()});onUnmounted(()=>{seq++;activeRequest?.abort()})
</script>
<template><section class="panel profit-analysis" v-loading="busy">
<form class="profit-filters" @submit.prevent="load">
<el-select v-model="store" aria-label="利润分析店铺"><el-option v-for="s in stores" :key="s" :value="s" :label="s"/></el-select>
<el-select v-model="market" aria-label="利润分析国家" placeholder="全部国家" clearable :value-on-clear="''"><el-option v-for="m in orderedCountries(markets)" :key="m" :value="m" :label="`${names[m]||m} · ${m}`"/></el-select>
<el-select v-model="currency" aria-label="利润分析币种"><el-option v-for="c in ['CNY','EUR','GBP']" :key="c" :value="c" :label="c"/></el-select>
<el-select v-model="days" aria-label="利润分析时间"><el-option v-for="d in [1,7,14,30,90,180,365]" :key="d" :value="d" :label="`最近${d}天`"/><el-option value="custom" label="自定义时间"/></el-select>
<el-date-picker v-if="days==='custom'" v-model="range" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" range-separator="至"/>
<el-button native-type="submit" type="primary" :disabled="!store">查询</el-button><el-button :disabled="!columns.length" @click="openColumns">自定义列</el-button><TableReset table-key="ProfitAnalysisPanel/sku"/>
</form>
<el-alert v-if="error" :title="error" type="error" :closable="false"/>
<template v-if="data">
<el-alert v-if="data.source_status==='unreconciled'" class="profit-source-warning" title="当前为结算流水测算，尚未与亚马逊利润分析核对一致" description="销售、广告和仓储费用的日期及归集口径正在核对，暂不能作为亚马逊后台利润数据使用。" type="warning" show-icon :closable="false"/>
<div class="profit-heading"><h3>利润分析 <span>（{{data.rows.filter((r:any)=>r.sku).length}} 个 SKU / 国家）</span></h3><el-tooltip placement="bottom" :content="[data.basis,...data.notes].join('；')"><span class="basis">计算口径 ⓘ · {{data.start}} 至 {{data.end}}</span></el-tooltip></div>
<div class="profit-cards"><button v-for="c in cards" :key="c.key" :class="{active:metric===c.key}" @click="metric=c.key"><span>{{c.group==='销售广告成本'?'广告成本':c.group}}</span><strong>{{format(data.summary[c.key])}}</strong></button></div>
<div class="profit-chart"><h4>{{currentMetric?.group}} · {{data.currency}}</h4><svg viewBox="0 0 1140 275" role="img" :aria-label="currentMetric?.group+'按日趋势'">
<g v-for="n in 5" :key="n"><line x1="80" x2="1080" :y1="45+(n-1)*47.5" :y2="45+(n-1)*47.5" stroke="#dce8e1"/><text x="70" :y="49+(n-1)*47.5" text-anchor="end">{{Math.round(bounds.max-(bounds.max-bounds.min)*(n-1)/4).toLocaleString()}}</text></g>
<path :d="path" fill="none" stroke="#237d69" stroke-width="2.5"/>
<g v-for="(p,i) in points" :key="p.date"><circle v-if="p.values[metric]!=null" :cx="x(i)" :cy="y(Number(p.values[metric]))" r="4" fill="#237d69"><title>{{p.date}}：{{format(p.values[metric])}}</title></circle><text v-if="i%Math.max(1,Math.ceil(points.length/8))===0||i===points.length-1" :x="x(i)" y="263" text-anchor="middle">{{p.date.slice(5)}}</text></g>
</svg></div>
<el-table :data="rows" border row-key="id" show-summary :summary-method="summary" @sort-change="sortChange" data-width-key="ProfitAnalysisPanel/sku" @header-dragend="(w:number,_:number,c:any)=>widths.resize('sku',w,c)">
<el-table-column label="商品 / SKU" fixed column-key="product" :width="widths.width('sku','product',300)"><template #default="{row}"><div class="profit-product"><img v-if="row.image" :src="row.image" loading="lazy"/><div><b>{{row.sku||'账户费用 / 未分配到 SKU'}}</b><p :title="row.name">{{row.sku?row.name:''}}</p><small>{{row.asin}} · {{names[row.marketplace]||row.marketplace}}</small><el-tooltip v-if="row.notes.length" :content="row.notes.join('；')"><small class="basis"> 计算说明 ⓘ</small></el-tooltip></div></div></template></el-table-column>
<el-table-column v-for="c in selected" :key="c.key" :column-key="c.key" :prop="c.key" :label="c.group+' · '+c.label" :width="widths.width('sku',c.key,180)" sortable="custom" align="right"><template #default="{row}"><span :class="{negative:Number(row.values[c.key])<0}">{{format(row.values[c.key],c.kind)}}</span></template></el-table-column>
<template #empty><el-empty description="所选期间暂无已同步财务数据"/></template>
</el-table><div class="profit-footer"><AppPagination v-model:current-page="page" v-model:page-size="pageSize" :total="sorted.length"/></div>
</template>
<el-dialog v-model="columnsOpen" title="利润分析 · 自定义列" width="1000px" @closed="endColumnDrag"><el-input v-model="columnSearch" placeholder="搜索指标或费用名称" clearable/><div class="profit-column-picker"><div><section v-for="g in groups" :key="g"><h4>{{g}}</h4><el-checkbox-group v-model="draft"><el-checkbox v-for="c in filtered(g)" :key="c.key" :value="c.key">{{c.label}}</el-checkbox></el-checkbox-group></section></div><aside @dragover="scrollColumns"><h4>已选 {{draft.length}} 列 <small>拖动调整顺序</small></h4><div v-for="(key,i) in draft" :key="key" class="profit-selected-column" :data-column="key" draggable="true" :class="{dragging:draggedColumn===key,'drop-before':dropTarget===key&&draggedColumn!==key&&!dropAfter,'drop-after':dropTarget===key&&draggedColumn!==key&&dropAfter}" @dragstart="startColumnDrag($event,key)" @dragover="overColumn($event,key)" @drop="dropColumn($event,key)" @dragend="endColumnDrag"><span class="profit-drag-handle" title="拖动调整顺序" aria-hidden="true">⠿</span><span>{{columns.find(c=>c.key===key)?.group}} · {{columns.find(c=>c.key===key)?.label}}</span><el-button link :disabled="i===0" @click="move(i,-1)">↑</el-button><el-button link :disabled="i===draft.length-1" @click="move(i,1)">↓</el-button><el-button link @click="draft=draft.filter(k=>k!==key)">×</el-button></div></aside></div><template #footer><el-button @click="draft=columns.filter(c=>c.default).map(c=>c.key)">恢复默认列</el-button><el-button @click="columnsOpen=false">取消</el-button><el-button type="primary" @click="saveColumns">保存</el-button></template></el-dialog>
</section></template>
<style scoped>
.profit-source-warning{margin-top:16px}.profit-analysis{padding:18px}.profit-filters{display:flex;gap:12px;align-items:center;flex-wrap:wrap}.profit-filters>.el-select{width:160px}.profit-filters :deep(.el-date-editor){max-width:310px}.profit-heading{display:flex;align-items:center;justify-content:space-between;margin-top:18px}.profit-heading h3{font-size:19px}.profit-heading h3 span,.basis{font-size:12px;color:#7d9288}.basis{cursor:help}.profit-cards{display:flex;gap:12px;overflow-x:auto;padding:6px 0 14px}.profit-cards button{min-width:178px;padding:18px;text-align:left;background:#fff;border:1px solid #dce5e0;border-radius:8px;color:#324a40;cursor:pointer}.profit-cards button.active{border:2px solid #217563;padding:17px;background:#f4faf7}.profit-cards span{display:block;font-size:13px;min-height:36px}.profit-cards strong{font-size:21px;white-space:nowrap}.profit-chart{margin:12px 0 24px}.profit-chart h4{margin:12px 0}.profit-chart svg{width:100%;max-height:290px;min-height:200px}.profit-chart text{font-size:12px;fill:#7f9189}.profit-product{display:flex;gap:12px;text-align:left;align-items:center}.profit-product img{height:58px;width:58px;object-fit:contain}.profit-product>div{min-width:0}.profit-product b{overflow-wrap:anywhere;color:#237563}.profit-product p{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:205px;margin:6px 0;font-size:12px}.profit-product small{font-size:11px;color:#7c9187}.profit-footer{display:flex;justify-content:space-between;align-items:center;font-size:12px;color:#83968c;padding-top:18px}.profit-column-picker{display:grid;grid-template-columns:1fr 330px;gap:24px;height:55vh;margin-top:16px}.profit-column-picker>div,.profit-column-picker aside{overflow:auto}.profit-column-picker h4{margin:12px 0}.profit-column-picker .el-checkbox-group{display:flex;flex-direction:column}.profit-column-picker aside>div{display:flex;align-items:center;gap:5px;border-bottom:1px solid #e8eee9;padding:8px 0}.profit-column-picker aside span{flex:1;font-size:12px}.profit-column-picker aside h4 small{font-weight:normal;font-size:12px;color:#7d9288;margin-left:8px}.profit-selected-column{cursor:grab;user-select:none;border-top:2px solid transparent}.profit-selected-column:active{cursor:grabbing}.profit-selected-column.dragging{opacity:.45}.profit-column-picker aside>.drop-before{border-top-color:#237d69}.profit-column-picker aside>.drop-after{border-bottom:2px solid #237d69}.profit-column-picker aside .profit-drag-handle{flex:0 0 16px;font-size:20px;color:#8a9b93}.profit-selected-column:hover{background:#f4faf7}.negative{color:#c65454}
</style>
