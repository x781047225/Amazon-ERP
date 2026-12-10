<script setup>
import {ref,computed,watch} from 'vue'
import {resource,refreshFirstPage,query,num,countries,can} from './live.js'
import Icon from './Icon.vue'
import {priceJobRevision} from './operationFeedback.js'
import {priceIsPending} from './pricePresentation.js'
import PriceAdjustmentValue from './PriceAdjustmentValue.vue'
import LivePriceEditor from './LivePriceEditor.vue'
const props=defineProps({scope:Object,user:Object,detailId:Number,searchQuery:String});const emit=defineEmits(['update:detailId','ads','back'])
const q=computed(()=>props.searchQuery||''),page=ref(1),editing=ref(null),editingField=ref('price')
watch(()=>[props.scope,q.value],()=>page.value=1,{deep:true})
const {data:list,error:listError,busy:loading,reload,settled}=resource(()=>!props.detailId&&props.scope.stores.length&&props.scope.markets.length?'/mobile/products?'+query({...props.scope,q:q.value,page:page.value}):null)
const {data:detail,error:detailError,busy:detailBusy,reload:reloadDetail}=resource(()=>props.detailId?`/listings/${props.detailId}`:null)
const rows=computed(()=>props.detailId?(detail.value?[detail.value]:[]):list.value?.rows||[])
const logPage=ref(1)
const {data:logs,error:logError,reload:reloadLogs}=resource(()=>props.detailId?`/listings/${props.detailId}/logs?`+query({page:logPage.value,page_size:10}):null)
watch(priceJobRevision,()=>{reload({preserve:true});reloadDetail({preserve:true});reloadLogs({preserve:true})})
function edit(row,mode){editingField.value=mode==='promotion'?'sale_price':'price';editing.value=row}
const canGoBack=computed(()=>!!props.detailId)
function back(){emit('back')}
const refresh=()=>refreshFirstPage(page,{reload,settled,error:listError})
defineExpose({back,canGoBack,refresh,busy:loading})
</script>
<template><button v-if="detailId" class="live-back" @click="back">‹ 商品列表</button><p v-if="listError||detailError" class="live-error">{{listError||detailError}} <button @click="detailId?reloadDetail():reload()">重试</button></p><p v-if="loading||detailBusy" class="live-empty">正在加载商品…</p><p v-else-if="!rows.length" class="live-empty">没有符合条件的商品</p>
<article class="card listing-card live-product" v-for="r in rows" :key="r.id"><div class="product-row full live-product-head"><img v-if="r.image_url" :src="r.image_url" alt="" loading="lazy"/><span v-else class="live-image-empty"><Icon name="box"/></span><div><h3>{{r.title||r.sku}}</h3><small>{{r.asin}} <span class="badge">{{r.fnsku?'FBA':'商品'}}</span></small><small>{{r.store}} · {{countries[r.marketplace]||r.marketplace}} · {{r.sku}}</small></div></div><div class="dual-price"><button :disabled="!can(user,'listing','operate')||!r.pricing?.editable||priceIsPending(r)" @click="edit(r,'price')"><small>售价 <Icon name="edit" :size="13"/></small><PriceAdjustmentValue :listing="r" field="price"/></button><button :disabled="!can(user,'listing','operate')||!r.pricing?.editable||priceIsPending(r)" @click="edit(r,'promotion')"><small>促销价 <Icon name="edit" :size="13"/></small><PriceAdjustmentValue :listing="r" field="sale_price"/></button></div><p v-if="r.pricing?.sale_start" class="live-muted">促销期 {{new Date(r.pricing.sale_start).toLocaleString('zh-CN')}} — {{new Date(r.pricing.sale_end).toLocaleString('zh-CN')}}</p><div class="three-stats product-sales-stock"><div><small>今日销量</small><b>{{num(r.sales?.values?.today?.units)}}</b></div><div><small>昨日销量</small><b>{{num(r.sales?.values?.yesterday?.units)}}</b></div><div><small>FBA可售</small><b>{{num(r.inventory?.available)}}</b></div><div><small>FBA在途</small><b>{{num(r.inventory?.shipped)}}</b></div></div>
<template v-if="detailId"><button v-if="can(user,'advertising')" class="live-link" @click="$emit('ads',r)">查看此商品广告 ›</button><h3>库存详情</h3><div class="live-inventory" v-for="[label,key] in [['FBA可售','available'],['待调仓','transfer'],['入库中','receiving'],['标发在途','shipped']]" :key="key"><span>{{label}}</span><b>{{num(r.inventory?.[key])}}</b></div><div class="live-three live-tint"><div v-for="d in ['15','30','60']" :key="d"><small>{{d}}天内到达</small><b>{{num(r.arrivals?.values?.[d])}}</b></div></div><div class="live-inventory"><span>本地可用</span><b>{{num(r.local_inventory?.available)}}</b></div><p class="live-muted">库存更新于 {{r.inventory?.synced_at?new Date(r.inventory.synced_at).toLocaleString('zh-CN'):'尚未同步'}}</p><p v-if="r.inventory?.error" class="live-error">{{r.inventory.error}}</p></template></article>
<div v-if="!detailId&&list?.total>20" class="live-pagination"><button :disabled="page===1" @click="page--">上一页</button><span>{{page}} / {{Math.ceil(list.total/20)}}</span><button :disabled="page*20>=list.total" @click="page++">下一页</button></div>
<section v-if="detailId" class="live-card"><div class="live-row"><h3>商品修改记录</h3><button @click="reloadLogs">刷新</button></div><p v-if="logError" class="live-error">{{logError}}</p><p v-if="logs&&!logs.rows.length" class="live-muted">暂无记录</p><div v-for="r in logs?.rows" :key="r.id" class="live-log"><b>{{r.action}} · {{status(r.status)}}</b><p>{{r.actor}} · {{r.source==='mobile'?'移动端':r.source==='web'?'网页端':r.source}}</p><small>{{new Date(r.created_at).toLocaleString('zh-CN')}}</small><p>{{r.message}}</p><details v-if="r.changes?.length"><summary>修改明细</summary><div v-for="(c,i) in r.changes" :key="i">{{c.field}}：{{c.before}} → {{c.after}}</div></details></div><div v-if="logs?.total>10" class="live-pagination"><button :disabled="logPage===1" @click="logPage--">上一页</button><button :disabled="logPage*10>=logs.total" @click="logPage++">下一页</button></div></section>
<LivePriceEditor v-if="editing" :listing="editing" :initial-field="editingField" @close="editing=null" @changed="reload();reloadDetail();reloadLogs()"/></template>
