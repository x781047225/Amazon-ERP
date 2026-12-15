<script setup>
import {orderedCountries} from '../../frontend/src/countryOrder.ts'

import {resumeView,saveView} from './mobileResume.js'
import {operationFailure,dismissFailure} from './operationFeedback.js'
const isDevelopment=import.meta.env.DEV
import CustomSelect from './CustomSelect.vue'
import {ref,computed,watch,nextTick,onBeforeUnmount} from 'vue'
import Icon from './Icon.vue'
import MultiFilter from './MultiFilter.vue'
import LiveHome from './LiveHome.vue'
import LiveProfile from './LiveProfile.vue'
import LiveCountrySales from './LiveCountrySales.vue'
import DateFilter from './DateFilter.vue'
import {pullGesture} from './pullGesture.js'
import {edgeBackGesture} from './edgeBackGesture.js'
import {resolveBackAction,canStartBackGesture} from './mobileBack.js'
import LiveProducts from './LiveProducts.vue'
import LiveStatistics from './LiveStatistics.vue'
import LiveAds from './LiveAds.vue'
import LiveOrders from './LiveOrders.vue'
import LiveRanking from './LiveRanking.vue'
import {resource,can,countries,query,status} from './live.js'
const props=defineProps({user:Object,authError:String,authBusy:Boolean});defineEmits(['logout'])
const nav=[['home','首页','home'],['statistics','统计','orders'],['orders','订单','orders'],['products','商品','listing'],['ads','广告','advertising'],['user','我的',null]]
const permissionByTab={ranking:'home',countrySales:'home',...Object.fromEntries(nav.map(([key,,permission])=>[key,permission]))}
const canOpen=key=>Object.hasOwn(permissionByTab,key)&&(!permissionByTab[key]||can(props.user,permissionByTab[key]))
const saved=resumeView(props.user.id,sessionStorage,localStorage)
const requestedTab=saved?.tab==='countrySales'?'ranking':saved?.tab
const savedTab=canOpen(requestedTab)?requestedTab:null
const tab=ref(savedTab||nav.find(([key])=>canOpen(key))?.[0]||'user')
const currency=ref(['GBP','EUR','CNY'].includes(saved?.currency)?saved.currency:'GBP')
const adContext=ref(savedTab==='ads'?saved?.adContext||null:null)
const productId=ref(savedTab==='products'&&Number.isSafeInteger(saved?.productId)&&saved.productId>0?saved.productId:null)
const adResume=ref(savedTab==='ads'?saved?.ads||null:null)
const orderResume=ref(savedTab==='orders'?saved?.order||null:null)
const statisticsResume=ref(savedTab==='statistics'?saved?.statistics||null:null)
const {data:options,error:optionError,reload:reloadOptions}=resource(()=>'/mobile/options')
const defaultStores=[props.user.default_store,props.user.current_store,...props.user.stores].find(s=>props.user.stores.includes(s))
const scopes=ref(Object.fromEntries(['home','statistics','products'].map(k=>[k,{stores:k==='statistics'?[...props.user.stores]:defaultStores?[defaultStores]:[],markets:[],touched:false}])))
const currentScope=computed(()=>scopes.value[tab.value]||scopes.value.home)
const stores=computed({get:()=>currentScope.value.stores,set:v=>currentScope.value.stores=v}),markets=computed({get:()=>currentScope.value.markets,set:v=>currentScope.value.markets=v})
const selectedMarkets=computed(()=>markets.value.length?markets.value:options.value?.markets||[])
// An explicit cleared selection must remain empty, rather than silently selecting all.
const marketTouched=computed({get:()=>currentScope.value.touched,set:v=>currentScope.value.touched=v})
const scope=computed(()=>({stores:stores.value,markets:marketTouched.value?markets.value:selectedMarkets.value,currency:currency.value}))
const storeOptions=computed(()=>props.user.stores.map(s=>({value:s,label:s})))
const marketOptions=computed(()=>orderedCountries(options.value?.markets).map(s=>({value:s,label:countries[s]||s})))
const visited=ref(new Set([tab.value])),scrollPositions={}
const persistentScope=k=>computed(()=>({stores:scopes.value[k].stores,markets:scopes.value[k].touched?scopes.value[k].markets:options.value?.markets||[],currency:currency.value}))
const statisticsScope=persistentScope('statistics'),productsScope=persistentScope('products')
function restoreScoped(context){
 if(!context?.scope)return null
 return {...context,scope:{...context.scope,stores:context.scope.stores.filter(store=>props.user.stores.includes(store))}}
}
const rankingContext=ref(savedTab==='ranking'?restoreScoped(saved?.ranking||saved?.countrySales):null)
function openRanking(context){rankingContext.value={...context,scope:{...homeScope.value,stores:[...homeScope.value.stores],markets:[...homeScope.value.markets]}};navigate('ranking')}
const ordersView=ref(null),ordersDetail=ref(false)
const home=ref(null),content=ref(null),homeVisited=ref(tab.value==='home'),homeScroll=ref(0),countrySales=ref(null)
const homeScope=computed(()=>({stores:scopes.value.home.stores,markets:scopes.value.home.touched?scopes.value.home.markets:options.value?.markets||[],currency:currency.value}))
const statsView=ref(null),statsDetail=ref(false)
const statsRange=ref({mode:'今日'}),statsSearchOpen=ref(false),productSearch=ref(''),productQuery=ref('')
let productSearchTimer
onBeforeUnmount(()=>clearTimeout(productSearchTimer))
watch(productSearch,v=>{clearTimeout(productSearchTimer);productSearchTimer=setTimeout(()=>productQuery.value=v.trim(),300)})
let suppressBackClickUntil=0
const backEdge=edgeBackGesture(),backSwipe=ref(0),productsView=ref(null),navigationTrail=ref([])
function navigate(next){if(next===tab.value)return;navigationTrail.value.push({from:tab.value,to:next,scroll:content.value?.scrollTop||0});scrollPositions[next]=0;tab.value=next}
function selectTab(next){navigationTrail.value=[];tab.value=next}
function returnToOrigin(){const previous=navigationTrail.value.pop();if(!previous)return;if(tab.value==='products')productId.value=null;scrollPositions[previous.from]=previous.scroll;tab.value=previous.from}
const backAction=computed(()=>resolveBackAction({tab:tab.value,views:{statistics:statsView.value,orders:ordersView.value,ads:adsView.value,user:profileView.value,products:productsView.value},origin:navigationTrail.value.at(-1),returnToOrigin,home:()=>{tab.value='home'}}))
function goBack(){backAction.value?.()}
function openNotifications(){if(tab.value==='user')profileView.value?.go('notifications');else{userView.value='notifications';navigate('user')}}
function openDashboard(){adContext.value={mode:'dashboard'};navigate('ads')}
const refreshView=computed(()=>({home:home.value,statistics:!statsDetail.value&&statsView.value,orders:!ordersDetail.value&&ordersView.value,products:!productId.value&&productsView.value,ads:adsView.value})[tab.value])
const pull=ref(0),pullRefreshing=ref(false),pullMessage=ref(''),gesture=pullGesture()
function touchStart(e){
 const left=e.currentTarget.closest('.phone')?.getBoundingClientRect().left||0
 const overlay=[...document.querySelectorAll('[role=dialog],[role=listbox]')].some(el=>el.getClientRects().length)
 backEdge.start(e.touches[0]?.clientX,e.touches[0]?.clientY,left,canStartBackGesture({canBack:!!backAction.value,single:e.touches.length===1,overlay,blocked:!!e.target.closest('button,a,input,select,textarea,[contenteditable=true],.asin-table-scroll,.inventory-table-scroll,.live-chart,.hourly-sales,[role=slider]')}))
 gesture.start(e.touches[0]?.clientX,e.touches[0]?.clientY,!!refreshView.value&&content.value?.scrollTop<=0&&!refreshView.value.busy&&!overlay&&!pullRefreshing.value&&e.touches.length===1&&!!e.target.closest('.app-content')&&!e.target.closest('input,select,textarea,[contenteditable=true],.asin-table-scroll'))
}
function touchMove(e){backSwipe.value=backEdge.move(e.touches[0]?.clientX,e.touches[0]?.clientY,e.touches.length===1);if(backSwipe.value&&e.cancelable)e.preventDefault();pull.value=gesture.move(e.touches[0]?.clientX,e.touches[0]?.clientY,e.touches.length===1&&content.value?.scrollTop<=0);if(pull.value&&e.cancelable)e.preventDefault()}
function guardBackClick(e){if(performance.now()<suppressBackClickUntil){e.preventDefault();e.stopPropagation()}}
async function touchEnd(e){const end=e.changedTouches?.[0];const shouldBack=backEdge.end(end?.clientX,end?.clientY);backSwipe.value=0;if(shouldBack){suppressBackClickUntil=performance.now()+400;gesture.cancel();pull.value=0;goBack();return}const ready=gesture.end();pull.value=0;if(!ready)return;pullRefreshing.value=true;pullMessage.value='';try{const ok=await refreshView.value?.refresh();pullMessage.value=ok?'刷新完成':'部分数据刷新失败，请重试'}catch{pullMessage.value='部分数据刷新失败，请重试'}finally{pullRefreshing.value=false}}
function touchCancel(){backSwipe.value=backEdge.cancel();pull.value=gesture.cancel()}
watch(tab,(next,old)=>{scrollPositions[old]=content.value?.scrollTop||0;visited.value.add(next);if(next==='home')homeVisited.value=true;pullMessage.value='';touchCancel();nextTick(()=>requestAnimationFrame(()=>{if(tab.value===next&&content.value)content.value.scrollTop=scrollPositions[next]||0}))},{flush:'sync'})
function openCountrySales(context){countrySales.value=context;navigate('countrySales')}
const adsHeader=ref({title:'广告',detail:false}),adsView=ref(null)
const userView=ref(savedTab==='user'&&['tasks','notifications','todos','permissions','about'].includes(saved?.userView)?saved.userView:''),profileView=ref(null)
function openAds(row){adContext.value={asin:row.asin,store:row.store||row.stores?.[0],country:row.marketplace};navigate('ads')}
function openProduct(id){productId.value=id;navigate('products')}
function backProduct(){if(navigationTrail.value.at(-1)?.to==='products')returnToOrigin();else productId.value=null}
const names={home:'经营概览',statistics:'统计',products:'商品',orders:'订单',ads:'广告',user:'我的',countrySales:'销量详情',ranking:'畅销榜'}

watch([tab,currency,productId,adContext,adResume,orderResume,statisticsResume,userView,rankingContext,countrySales],()=>{
 saveView(props.user.id,{
  tab:tab.value,currency:currency.value,productId:productId.value,
  adContext:adContext.value,ads:adResume.value,order:orderResume.value,statistics:statisticsResume.value,userView:userView.value,
  ranking:rankingContext.value,countrySales:countrySales.value&&{
   scope:countrySales.value.scope,range:countrySales.value.range,
  },
 },sessionStorage,localStorage)
},{flush:'post'})

</script>
<template><div class="live-shell studio business-studio"><aside class="intro"><div class="brand"><span class="brand-symbol">RICH</span> RICH ERP</div><div class="intro-content"><span class="eyebrow">MOBILE WORKSPACE</span><h1>经营有数，<br>调整随行。</h1><p>{{isDevelopment?'移动端开发环境 · 真实业务数据':'销售、库存与广告随时掌握'}}</p></div></aside><div class="phone-wrap"><main class="live-app phone" @click.capture="guardBackClick" @touchstart.passive="touchStart" @touchmove="touchMove" @touchend="touchEnd" @touchcancel="touchCancel"><div class="device-bar"><b>{{new Date().toLocaleTimeString('en-GB',{hour:'2-digit',minute:'2-digit'})}}</b><span class="island"></span><span class="device-signal">▮▮▮ ◒ ▰</span></div><div class="mobile-status-spacer" aria-hidden="true"></div><header class="app-header"><div class="header-line" :class="{'ads-active':tab==='ads'&&!adsHeader.detail}"><button v-if="backAction" class="icon-button" @click="goBack" aria-label="返回上一级"><Icon name="back"/></button><div v-else class="mini-logo">RICH</div><h2>{{tab==='ads'?adsHeader.title:tab==='statistics'&&statsDetail?'ASIN详情':tab==='orders'&&ordersDetail?'订单详情':names[tab]}}</h2><div v-show="tab==='ads'&&!adsHeader.detail" id="mobile-ads-switch"></div><button class="icon-button notification" @click="openNotifications" aria-label="通知"><Icon name="bell"/></button><div v-if="operationFailure" class="operation-failure" role="alert"><span>{{operationFailure}}</span><button @click="dismissFailure" aria-label="关闭失败提示">×</button></div></div>
<div v-if="['home','products'].includes(tab)&&!productId" class="scope-selects multi-scope" :class="{'product-filters':tab==='products','home-filters':tab==='home'}"><MultiFilter v-model="stores" :options="storeOptions" label="店铺" all-label="所有店铺"/><MultiFilter :model-value="marketTouched?markets:selectedMarkets" @update:model-value="v=>{markets=v;marketTouched=true}" :options="marketOptions" label="国家" all-label="所有国家"/><CustomSelect v-if="tab==='home'" class="scope-currency" v-model="currency" aria-label="展示币种"><option value="GBP">£ GBP</option><option value="EUR">€ EUR</option><option value="CNY">¥ CNY</option></CustomSelect><div v-if="tab==='products'" class="searchbox compact-search"><Icon name="search" :size="15"/><span class="search-input-slot"><input v-model="productSearch" aria-label="搜索商品" placeholder="搜索商品"/></span></div></div>
<div v-if="tab==='statistics'&&!statsDetail" class="stats-filter"><MultiFilter v-model="stores" :options="storeOptions" label="店铺" all-label="所有店铺"/><MultiFilter :model-value="marketTouched?markets:selectedMarkets" @update:model-value="v=>{markets=v;marketTouched=true}" :options="marketOptions" label="国家" all-label="所有国家"/><DateFilter v-model="statsRange" label="统计"/><button class="icon-button stats-search-toggle" aria-label="搜索统计" :aria-expanded="statsSearchOpen" @click="statsSearchOpen=!statsSearchOpen"><Icon :name="statsSearchOpen?'close':'search'" :size="19"/></button></div><div v-show="tab==='orders'" id="mobile-order-filters"></div><div v-show="tab==='ads'" id="mobile-ads-filters"></div>
</header><div ref="content" class="live-content app-content"><span v-if="backSwipe" class="edge-back-hint" aria-hidden="true" :style="{opacity:Math.min(1,backSwipe/48)}">‹</span><p v-if="authError" role="alert" class="live-error">{{authError}}</p>
<div v-if="optionError&&tab!=='user'" class="live-error">{{optionError}} <button @click="reloadOptions">重试</button></div>
<div v-if="pull||pullRefreshing" class="pull-refresh-status" role="status" :style="{height:(pullRefreshing?42:pull)+'px'}">{{pullRefreshing?'正在刷新…':pull>=64?'松开刷新':'下拉刷新'}}</div><p v-if="pullMessage" class="pull-refresh-result" role="status">{{pullMessage}}</p><div v-if="homeVisited" v-show="tab==='home'" data-testid="cached-home"><LiveHome ref="home" :scope="homeScope" :user="user" @statistics="navigate('statistics')" @country-sales="openCountrySales" @ranking="openRanking" @ads="openDashboard"/></div>
<div v-if="visited.has('ranking')" v-show="tab==='ranking'"><LiveRanking :user="user" :markets="options?.markets||[]" :context="rankingContext" :active="tab==='ranking'" :scroll-container="content"/></div>
<LiveCountrySales v-if="tab==='countrySales'" :context="countrySales" @back="goBack"/>
<div v-if="visited.has('statistics')" v-show="tab==='statistics'"><LiveStatistics :initial-detail="statisticsResume" @resume-statistics="statisticsResume=$event" :active="tab==='statistics'" ref="statsView" :scroll-container="content" @detail-change="statsDetail=$event" :scope="statisticsScope" :user="user" :range="statsRange" :search-open="statsSearchOpen" @close-search="statsSearchOpen=false" @ads="openAds" @product="openProduct"/></div>
<div v-if="visited.has('orders')" v-show="tab==='orders'"><LiveOrders :initial-order="orderResume" @resume-order="orderResume=$event" ref="ordersView" :currency="currency" :user="user" :markets="options?.markets||[]" :active="tab==='orders'" :scroll-container="content" @detail-change="ordersDetail=$event"/></div>
<div v-if="visited.has('products')" v-show="tab==='products'"><LiveProducts ref="productsView" @back="backProduct" :search-query="productQuery" :scope="productsScope" :user="user" v-model:detail-id="productId" @ads="openAds"/></div>
<div v-if="visited.has('ads')" v-show="tab==='ads'"><LiveAds :initial-view="adResume" @resume-ads="adResume=$event" :active="tab==='ads'" :scroll-container="content" ref="adsView" @header="adsHeader=$event" :user="user" :context="adContext" :available-markets="options?.markets||[]" @clear-context="adContext=null" @product="openProduct"/></div>
<div v-if="visited.has('user')" v-show="tab==='user'"><LiveProfile @back="goBack" :scroll-container="content" ref="profileView" :user="user" :auth-busy="authBusy" v-model:view="userView" @logout="$emit('logout')"/></div>
</div><nav class="tabbar" aria-label="主要导航"><button v-for="n in nav" :key="n[0]" :class="{active:tab===n[0]||(tab==='ranking'&&n[0]==='home')}" :disabled="n[2]&&!can(user,n[2])" @click="selectTab(n[0])"><span><Icon :name="n[0]==='statistics'?'arrow':n[0]==='products'?'box':n[0]" :size="22"/></span>{{n[1]}}</button></nav><div class="home-indicator"></div></main></div><aside v-if="isDevelopment" class="business-guide"><span class="eyebrow">开发环境</span><p>界面以确认的 Demo 为准</p><a href="http://127.0.0.1:5175/mobile/" target="_blank">打开独立 Demo ↗</a></aside></div></template>
