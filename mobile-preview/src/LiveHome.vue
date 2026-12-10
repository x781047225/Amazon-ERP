<script setup>
import HourlySalesTrend from './HourlySalesTrend.vue'
import CustomSelect from './CustomSelect.vue'
import {ref,reactive,computed,onBeforeUnmount} from 'vue'
import {sectionObserver} from './sectionObserver.js'
import {resource as createResource,query,dateParams,money,num,pct} from './live.js'
import {mobileApi} from './mobileApi.js'
import DateFilter from './DateFilter.vue'
import DataTrend from './DataTrend.vue'
import AdMetrics from './AdMetrics.vue'
import Icon from './Icon.vue'
// Share identical reads only within this mounted user's home. Never retain data
// across logouts; the parent keeps this home mounted while switching tabs.
const requests=new Map(),controllers=new Set()
function resource(path){return createResource(path,{fetcher:(url,body)=>{
 if(requests.has(url))return requests.get(url)
 const controller=new AbortController();controllers.add(controller)
 const promise=mobileApi(url,body,{signal:controller.signal}).finally(()=>{requests.delete(url);controllers.delete(controller)})
 requests.set(url,promise);return promise
}})}
onBeforeUnmount(()=>controllers.forEach(c=>c.abort()))
const props=defineProps({scope:Object,user:Object});defineEmits(['ads','statistics','country-sales','ranking'])
const profitRange=ref({mode:'近7天'}),profitType=ref('订单利润'),trendRange=ref({mode:'近7天'}),metric=ref('销量'),adsRange=ref({mode:'近7天'}),bestSellerRange=ref({mode:'近30天'}),bestSellerMetric=ref('销量'),inventoryMode=ref('数量')
const valid=computed(()=>props.scope.stores.length&&props.scope.markets.length)
const url=(path,params={})=>valid.value?'/mobile/'+path+'?'+query({...props.scope,...params}):null
const ready=reactive({})
const sections=sectionObserver(key=>{ready[key]=true})
const vVisibleSection={mounted:(el,binding)=>sections.observe(el,binding.value),beforeUnmount:el=>sections.unobserve(el)}
onBeforeUnmount(()=>sections.disconnect())
const sectionUrl=(key,...args)=>ready[key]?url(...args):null
const sales=resource(()=>url('sales',{include_ranking:false,period:'today'})),yesterday=resource(()=>url('sales',{include_ranking:false,period:'yesterday'}))
const hourly=computed(()=>trendRange.value.mode==='今日')
const trend=resource(()=>sectionUrl('trend','sales',{...dateParams(trendRange.value),include_ranking:false,include_hourly:hourly.value})),previous=resource(()=>sectionUrl('trend','sales',{include_ranking:false,...dateParams(trendRange.value),comparison:'previous',include_hourly:hourly.value})),year=resource(()=>sectionUrl('trend','sales',{include_ranking:false,...dateParams(trendRange.value),comparison:'year'}))
const adParams=()=>({...dateParams(adsRange.value),period:dateParams(adsRange.value).period==='today'?'yesterday':dateParams(adsRange.value).period})
const ads=resource(()=>sectionUrl('ads','advertising-summary',adParams())),adsPrevious=resource(()=>sectionUrl('ads','advertising-summary',{...adParams(),comparison:'previous'}))
const adSales=resource(()=>sectionUrl('ads','sales',{...adParams(),include_ranking:false})),adSalesPrevious=resource(()=>sectionUrl('ads','sales',{include_ranking:false,...adParams(),comparison:'previous'}))
const profit=resource(()=>sectionUrl('profit','financials',dateParams(profitRange.value))),profitPrevious=resource(()=>profit.data.value?sectionUrl('profit','financials',{...dateParams(profitRange.value),comparison:'previous'}):null)
const inventory=resource(()=>sectionUrl('inventory','inventory'))
const best=resource(()=>sectionUrl('best','sales',{...dateParams(bestSellerRange.value),ranking_limit:10,ranking_metric:({'销量':'units','订单量':'orders','销售额':'sales'})[bestSellerMetric.value]}))
const symbol=computed(()=>({GBP:'£',EUR:'€',CNY:'¥'})[props.scope.currency]||props.scope.currency)
const day=ref(new Date()),month=computed(()=>day.value.toLocaleString('en-GB',{month:'short'}).toUpperCase())
const greeting=computed(()=>day.value.getHours()<12?'早上好':day.value.getHours()<18?'下午好':'晚上好')
const val=(r,key)=>r.data.value?.[key]
const n=v=>v==null?null:Number(v)
const ratio=(a,b)=>a!=null&&b?Number(a)/Number(b)*100:null
const adValues=(r,total)=>{const a=r.data.value?.summary;return [n(a?.cost),n(a?.sales),n(a?.orders),n(a?.acos),total.data.value?.partial?null:ratio(a?.cost,val(total,'sales')),ratio(a?.orders,a?.clicks)]}
const adCards=computed(()=>{const values=adValues(ads,adSales),before=adValues(adsPrevious,adSalesPrevious);return ['广告花费','广告销售额','广告订单','ACOS','TACOS','CVR'].map((label,i)=>({label,value:values[i],previous:before[i],type:i<2?'money':i>2?'rate':null}))})
const profitField=computed(()=>profitType.value==='订单利润'?'estimated_profit':'settlement_profit')
const profitValues=r=>{const p=r.data.value?.summary||{},v=n(p[profitField.value]),income=n(p.sales);return [v,ratio(v,income),income,income!=null&&v!=null?income-v:null]}
const profitCards=computed(()=>{const values=profitValues(profit),before=profitValues(profitPrevious);return [profitType.value,'利润率','收入','支出'].map((label,i)=>({label,value:values[i],previous:before[i],type:i===1?'rate':'money',description:Number(val(profit,'summary')?.unknown_estimates)>0&&profitType.value==='订单利润'?'部分订单费用未齐，利润为已知部分估算':undefined}))})
const rankField=computed(()=>({'销量':'units','订单量':'orders','销售额':'sales'})[bestSellerMetric.value])
const ranking=computed(()=>[...(best.data.value?.ranking||[])].sort((a,b)=>(b[rankField.value]==null?-Infinity:Number(b[rankField.value]))-(a[rankField.value]==null?-Infinity:Number(a[rankField.value]))).slice(0,10))
const trendValue=r=>metric.value==='销量'?num(val(r,'units')):money(val(r,'sales'),props.scope.currency)
const change=r=>{const key=metric.value==='销量'?'units':'sales',a=val(trend,key),b=val(r,key);return a!=null&&b&&!(metric.value==='销售额'&&(val(trend,'partial')||val(r,'partial')))?((Number(a)-Number(b))/Math.abs(Number(b))*100):null}
const resources=[sales,yesterday,trend,previous,year,ads,adsPrevious,adSales,adSalesPrevious,profit,profitPrevious,inventory,best]
const refreshing=ref(false),refreshBusy=computed(()=>refreshing.value||resources.some(r=>r.busy.value))
async function refresh(){
 if(refreshBusy.value)return
 refreshing.value=true
 day.value=new Date()
 try{await Promise.all(resources.map(r=>r.reload({preserve:true})));return resources.every(r=>!r.error.value)}finally{refreshing.value=false}
}
defineExpose({refresh,busy:refreshBusy})
const stockValue=(r,k)=>inventoryMode.value==='数量'?num(r?.[k]):money(r?.[k+'_value'],props.scope.currency)
</script>
<template><p v-if="!valid" class="empty">请选择店铺和国家</p><template v-else>
<div class="greeting"><div><p>{{greeting}}，{{user.username}} <button class="home-refresh-button" :disabled="refreshBusy" @click="refresh" aria-label="刷新首页"><Icon name="refresh" :size="12"/>{{refreshing?'刷新中':'刷新'}}</button></p><h1>今天的生意怎么样？</h1></div><span class="date-block">{{month}}<b>{{String(day.getDate()).padStart(2,'0')}}</b></span></div>
<div class="hero-card"><div class="row"><span>今日销售额</span><span>{{scope.currency}}</span></div><div class="hero-sales-line"><div class="hero-number" data-testid="today-sales">{{money(val(sales,'sales'),scope.currency)}}</div><span class="hero-yesterday">昨 {{money(val(yesterday,'sales'),scope.currency)}}</span></div><div class="hero-sub">站点当地日期<span v-if="val(sales,'estimated_orders')"> · 含售价估算</span><span v-if="val(sales,'partial')"> · 部分订单金额待补齐</span><span v-if="sales.busy.value"> · 加载中</span></div><div class="hero-bottom"><button @click="$emit('statistics')"><small>销量 / 件</small><div class="hero-value-line"><b>{{num(val(sales,'units'))}} <Icon name="chevron" :size="14"/></b><span class="hero-yesterday">昨 {{num(val(yesterday,'units'))}}</span></div></button><div><small>订单数 / 单</small><div class="hero-value-line"><b>{{num(val(sales,'orders'))}}</b><span class="hero-yesterday">昨 {{num(val(yesterday,'orders'))}}</span></div></div></div></div>
<p v-if="sales.error.value" class="live-error">{{sales.error.value}} <button @click="sales.reload">重试</button></p>
<section class="card chart-card" data-testid="sales-trend" v-visible-section="'trend'"><div class="section-heading module-heading"><h3>销售趋势</h3><div class="small-segment"><button v-for="v in ['销量','销售额']" :class="{active:metric===v}" @click="metric=v">{{v}}</button></div><DateFilter months v-model="trendRange" label="销售趋势"/></div><div class="chart-summary"><b>{{trendValue(trend)}}</b><span>{{trendRange.mode}}{{metric}}</span></div><HourlySalesTrend v-if="hourly" :today="val(trend,'hourly')||[]" :yesterday="val(previous,'hourly')||[]" :field="metric==='销量'?'units':'sales'" :unit="metric==='销量'?'件':symbol" :busy="trend.busy.value||previous.busy.value"/><DataTrend v-else :local-aligned="!!val(trend,'trend_local_aligned')" :busy="!ready.trend||trend.busy.value" :points="val(trend,'trend')||[]" :field="metric==='销量'?'units':'sales'" :unit="metric==='销量'?'件':symbol"/><div class="sales-trend-totals"><div><small>{{trendRange.mode}}{{metric}}</small><b>{{trendValue(trend)}}</b><span>合计</span></div><div v-for="[label,r] in [[hourly?'昨日全天':'环比',previous],['同比',year]]"><small>{{label}}</small><b>{{trendValue(r)}}</b><strong :class="change(r)>0?'increase':'decrease'">{{(hourly&&r===previous)||change(r)==null?'—':pct(change(r))}}</strong></div></div><p v-if="trend.error.value||(hourly&&previous.error.value)" class="live-error">{{trend.error.value||previous.error.value}}</p></section>
<section class="card" data-testid="home-ad-overview" v-visible-section="'ads'"><div class="section-heading module-heading"><h3>广告概况</h3><Icon name="ads" :size="18"/><DateFilter months v-model="adsRange" :allow-today="false" label="广告概况"/></div><DataTrend :busy="!ready.ads||ads.busy.value" :points="val(ads,'trend')||[]" field="cost" :unit="symbol" secondary="acos"/><AdMetrics :items="adCards" :currency="symbol" :range="adsRange"/><p v-if="ads.error.value" class="live-error">{{ads.error.value}}</p><button class="wide-link" @click="$emit('ads')">查看广告仪表盘<Icon name="chevron" :size="15"/></button></section>
<section class="card" data-testid="profit" v-visible-section="'profit'"><div class="section-heading module-heading"><h3>利润统计</h3><div class="small-segment profit-segment" role="group" aria-label="利润类型"><button v-for="type in ['订单利润','结算利润']" :class="{active:profitType===type}" :aria-pressed="profitType===type" @click="profitType=type">{{type}}</button></div><DateFilter months v-model="profitRange" label="利润统计"/></div><DataTrend :busy="!ready.profit||profit.busy.value" :points="val(profit,'trend')||[]" :field="profitField" :unit="symbol"/><AdMetrics :items="profitCards" :currency="symbol" :range="profitRange"/><p v-if="profit.busy.value" class="footnote">正在汇总订单及结算记录…</p><p v-else-if="Number(val(profit,'summary')?.unknown_estimates)>0&&profitType==='订单利润'" class="footnote">部分订单费用未齐，利润显示已知部分估算</p><p v-if="profit.error.value" class="live-error">{{profit.error.value}} <button @click="profit.reload">重试</button></p></section>
<section class="card home-inventory" data-testid="home-inventory" v-visible-section="'inventory'"><div class="section-heading"><h3>库存统计</h3><div class="small-segment" role="group" aria-label="库存统计维度"><button v-for="mode in ['数量','货值']" :class="{active:inventoryMode===mode}" :aria-pressed="inventoryMode===mode" @click="inventoryMode=mode">{{mode}}</button></div></div><div class="home-inventory-summary"><div v-for="[key,label] in [['stock','在库'],['transit','在途']]"><small>{{label}}</small><b>{{stockValue(val(inventory,'totals'),key)}}</b></div></div><div class="inventory-table-scroll"><table class="home-inventory-table" aria-label="FBA和本地仓库存统计"><thead><tr><th>{{inventoryMode==='数量'?'':scope.currency}}</th><th v-for="w in val(inventory,'warehouses')" :key="w.name">{{w.name}}</th></tr></thead><tbody><tr v-for="[key,label] in [['stock','在库'],['transit','在途'],['total','合计']]" :class="{'inventory-total':key==='total'}"><th scope="row">{{label}}</th><td v-for="w in val(inventory,'warehouses')" :key="w.name">{{stockValue(w,key)}}</td></tr></tbody></table></div><p v-if="inventoryMode==='货值'" class="footnote">货值按已关联采购成本计算，未关联按 0 计入</p><p v-if="val(inventory,'local_available')===false" class="footnote">本地仓尚未配置或未获授权，合计仅含 FBA</p><p v-if="inventory.error.value" class="live-error">{{inventory.error.value}}</p></section>
<section class="card best-sellers" data-testid="best-sellers" v-visible-section="'best'"><div class="section-heading module-heading"><h3><button class="ranking-open" aria-label="打开畅销榜" @click="$emit('ranking',{range:{...bestSellerRange},metric:bestSellerMetric})">畅销榜<Icon name="chevron" :size="15"/></button></h3><CustomSelect compact v-model="bestSellerMetric" aria-label="畅销排行指标" class="ranking-metric"><option v-for="m in ['销量','订单量','销售额']">{{m}}</option></CustomSelect><DateFilter months v-model="bestSellerRange" label="畅销榜"/></div><div class="ranking-caption"><span>ASIN</span><span>前10名 · {{bestSellerMetric}}降序</span></div><div class="ranking"><button v-for="(p,i) in ranking" :key="p.asin" @click="$emit('country-sales',{product:p,scope:{...scope,stores:[...scope.stores],markets:[...scope.markets]},range:{...bestSellerRange}})"><span class="rank">{{String(i+1).padStart(2,'0')}}</span><img loading="lazy" decoding="async" v-if="p.image_url" :src="p.image_url" alt=""/><Icon v-else name="box" :size="40"/><div><h4>{{p.asin}}</h4><small>{{p.title}}</small><small>{{p.stores.join(' / ')}} · {{p.markets.join(' / ')}}</small></div><b>{{rankField==='sales'?money(p.sales,scope.currency):num(p[rankField])}}<small>{{bestSellerMetric}}</small></b></button></div><p v-if="!ranking.length" class="empty">{{(!ready.best||best.busy.value)?'正在加载…':best.error.value?'':'没有匹配的商品'}}</p><p v-if="best.error.value" class="live-error">{{best.error.value}} <button @click="best.reload">重试</button></p></section>
</template></template>
