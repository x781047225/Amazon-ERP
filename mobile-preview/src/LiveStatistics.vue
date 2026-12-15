<script setup>
import {listResume,useListPosition} from './useListPosition.js'
import {listThumbnail} from './mobileApi.js'
import CountryFlag from './CountryFlag.vue'
import {ref,watch,computed,nextTick,onBeforeUnmount,onMounted} from 'vue'
import LiveStatsDetail from './LiveStatsDetail.vue'
import Icon from './Icon.vue'
import {useInfiniteRows} from './useInfiniteRows.js'
import {resource,query,dateParams,num,countries} from './live.js'
const props=defineProps({active:Boolean,scope:Object,user:Object,range:Object,initialDetail:Object,searchOpen:Boolean,scrollContainer:Object});const emit=defineEmits(['ads','product','close-search','detail-change','resume-statistics'])
const range=computed(()=>props.range),searchInput=ref(null),q=ref(''),search=ref(''),page=ref(1),detail=ref(props.initialDetail?.asin&&props.initialDetail?.marketplace?props.initialDetail:null),swipe=ref(0)
let savedScroll=0,entry=null,goingBack=false
function close(){detail.value=null;entry=null;goingBack=false;swipe.value=0;emit('detail-change',false);nextTick(()=>{if(props.active&&props.scrollContainer)props.scrollContainer.scrollTop=savedScroll})}
function popped(){if(props.active&&detail.value&&history.state?.mobileAsin!==entry)close()}
onMounted(()=>{window.addEventListener('popstate',popped);if(detail.value)emit('detail-change',true)})
watch(detail,row=>emit('resume-statistics',row?{asin:row.asin,marketplace:row.marketplace}:null))
watch(()=>props.active,v=>{if(!v&&entry&&history.state?.mobileAsin===entry){const s={...history.state};delete s.mobileAsin;history.replaceState(s,'')}})
function back(){if(!detail.value||goingBack)return;if(history.state?.mobileAsin===entry){goingBack=true;history.back()}else close()}

const resume=listResume('statistics',props.user.id)
const {data,busy,error,reload,settled}=resource(()=>props.scope.stores.length&&props.scope.markets.length?'/mobile/statistics?'+query({...props.scope,...dateParams(range.value),q:q.value,page:page.value,page_size:resume.pageSize.value}):null,{preserveOnChange:true})
const list={data,busy,error,page,filterKey:computed(()=>JSON.stringify([props.scope,range.value,q.value])),active:computed(()=>props.active&&!detail.value),root:computed(()=>props.scrollContainer)}
const {rows,sentinel,hasMore}=useInfiniteRows({...list,key:r=>r.asin+'|'+r.marketplace})
const {restoring,refresh:refreshList}=useListPosition({...list,hasMore,rows,resume})
watch(()=>[props.scope,range.value,q.value],(_, [previous])=>{if(detail.value&&previous.markets.length)back()},{deep:true})
watch(()=>props.searchOpen,async v=>{if(v){await nextTick();searchInput.value?.focus()}else{search.value='';q.value=''}})
let searchTimer
watch(search,v=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>q.value=v.trim(),300)})
onBeforeUnmount(()=>{clearTimeout(searchTimer);window.removeEventListener('popstate',popped);if(entry&&history.state?.mobileAsin===entry){const s={...history.state};delete s.mobileAsin;history.replaceState(s,'')}emit('detail-change',false)})
function open(row){savedScroll=props.scrollContainer?.scrollTop||0;detail.value=row;entry=crypto.randomUUID();history.pushState({...history.state,mobileAsin:entry},'');emit('detail-change',true);nextTick(()=>{if(props.active&&props.scrollContainer)props.scrollContainer.scrollTop=0})}
function touchCancel(){swipe.value=0}
const canGoBack=computed(()=>!!detail.value)
const refresh=()=>refreshList({reload,settled})
defineExpose({back,canGoBack,refresh,busy})
</script>
<template><span v-if="swipe" class="edge-back-hint" aria-hidden="true" :style="{opacity:Math.min(1,swipe/72)}">‹</span><div v-show="!detail" :class="{'list-restoring':restoring}" :aria-busy="restoring||busy"><div v-if="searchOpen" class="searchbox stats-search"><span class="search-input-slot"><input ref="searchInput" v-model="search" aria-label="统计搜索" placeholder="搜索 ASIN、商品名称" @keydown.esc="$emit('close-search')"/></span></div><p v-if="error" class="live-error">{{error}} <button @click="reload">重试</button></p><p v-if="!restoring&&busy&&!rows.length" class="live-empty">正在加载统计…</p><p v-else-if="!restoring&&data&&!error&&!rows.length" class="live-empty">暂无符合条件的订单商品</p><section v-if="rows.length" class="card stats-ranking"><div v-for="(r,i) in rows" :key="r.asin+r.marketplace" data-list-row class="stats-row"><button class="stats-row-main" @click="open(r)" :aria-label="(countries[r.marketplace]||r.marketplace)+' · '+r.asin+' 查看详情'"><div class="rank-art"><img v-if="r.image_url" :src="listThumbnail(r.image_url)" loading="lazy" decoding="async" alt=""/><Icon v-else name="box" :size="40"/><span>{{i+1}}</span></div><div class="stats-info"><h3>{{r.asin}}</h3><p><CountryFlag :country="r.marketplace"/>{{countries[r.marketplace]||r.marketplace}} · {{r.stores.join('、')}}</p><div class="stats-inventory"><small>FBA可售 {{num(r.fba_stock)}}</small><small>FBA在途 {{num(r.fba_inbound)}}</small></div></div><div class="stats-numbers"><b>{{num(r.units)}}</b><small v-if="range.mode==='今日'">昨 {{num(r.yesterday_units)}}</small></div></button></div></section><div ref="sentinel" class="infinite-sentinel" role="status">{{busy&&rows.length?'正在加载更多…':rows.length&&!hasMore?'已显示全部':''}}</div></div><LiveStatsDetail v-if="detail" :row="detail" :scope="scope" :user="user" :initial-range="range" @ads="$emit('ads',$event)" @product="$emit('product',$event)"/></template>
