<script setup>
import {orderedCountries} from '../../frontend/src/countryOrder.ts'

import {reportFailure} from './operationFeedback.js'
import CampaignBudget from './CampaignBudget.vue'
import {useCampaignCurrent} from './useCampaignCurrent.js'
import AdAdjustmentValue from './AdAdjustmentValue.vue'
import {createAdAdjustments} from './adAdjustments.js'
import {useInfiniteRows} from './useInfiniteRows.js'
import {handoffAdEdit,submitAdBid} from './adSubmission.js'
import {refreshAdCurrent} from './adRefresh.js'
import {deliverySource,extraDeliveryLabels} from './adDelivery.js'
import MobileSheet from './MobileSheet.vue'
import AdValueEditor from './AdValueEditor.vue'
import NumericKeypad from './NumericKeypad.vue'
import {validAdAmount} from './numericEntry.js'
import CustomSelect from './CustomSelect.vue'
import {placementChange} from './placementChange.js'
import {ref,reactive,computed,watch,nextTick,onBeforeUnmount} from 'vue'
import {mobileApi} from './mobileApi.js'
import {resource,refreshFirstPage,query,adDates,dateParams,money,num,countries,can,status} from './live.js'
import DateFilter from './DateFilter.vue'
import LiveChart from './LiveChart.vue'
import LiveMetrics from './LiveMetrics.vue'
import Icon from './Icon.vue'
import MultiFilter from './MultiFilter.vue'
import AdMetrics from './AdMetrics.vue'
const props=defineProps({user:Object,context:Object,scrollContainer:Object,active:{type:Boolean,default:true},initialView:Object,availableMarkets:{type:Array,default:()=>[]}});const emit=defineEmits(['clear-context','product','header','resume-ads'])
const resume=props.user.stores.includes(props.initialView?.store)?props.initialView:null
const store=ref(resume?.store||props.context?.store||props.user.default_store||props.user.current_store||props.user.stores[0]||'')
const country=ref(resume?.country||props.context?.country||'')
const profileId=ref(''),range=ref(resume?.range||{mode:'近7天'}),state=ref(resume?.state||'NOT_ARCHIVED')
const q=ref(props.context?.asin||''),search=ref(q.value),searchType=ref(props.context?.asin?'asin':'name')
const mode=ref(resume?.mode||props.context?.mode||(props.context?.asin?'campaigns':'dashboard'))
const campaign=ref(resume?.campaign||null),group=ref(resume?.group||null)
const tab=ref(resume?.tab||(group.value?'target':'adgroup')),page=ref(1)

watch(()=>props.context,v=>{if(!v)return;navigationFrames.length=0;navigationRevision++;campaign.value=null;group.value=null;page.value=1;if(v.store)store.value=v.store;if(v.country)country.value=v.country;q.value=v.asin||'';search.value=q.value;searchOpen.value=false;searchType.value=v.asin?'asin':'name';mode.value=v.mode||(v.asin?'campaigns':'dashboard')})
const searchOpen=ref(false),searchInput=ref(null)
async function toggleSearch(){searchOpen.value=!searchOpen.value;if(searchOpen.value){await nextTick();searchInput.value?.focus({preventScroll:true})}}
const {data:profileData,error:profileError,reload:reloadProfiles}=resource(()=>'/advertising/profiles')
const profiles=computed(()=>(profileData.value?.profiles||[]).filter(p=>p.account===store.value))
const profile=computed(()=>profiles.value.find(p=>p.id===profileId.value))
const countryOptions=computed(()=>orderedCountries([...new Set(profiles.value.map(p=>p.country).filter(Boolean))]))
watch([profiles,country],()=>{if(!profileData.value)return;if(country.value==='GB'&&countryOptions.value.includes('UK'))country.value='UK';if(country.value==='UK'&&countryOptions.value.includes('GB'))country.value='GB';if(!countryOptions.value.includes(country.value))country.value=countryOptions.value[0]||'';profileId.value=profiles.value.find(p=>p.country===country.value)?.id||''},{immediate:true})
watch([store,country],()=>{navigationFrames.length=0;navigationRevision++;campaign.value=null;group.value=null;page.value=1})
const level=computed(()=>group.value?tab.value:campaign.value?tab.value:'campaign')
const permissionKey=l=>({target:'advertising.target',ad:'advertising.ad',search:'advertising.search',negative:'advertising.negative'})[l]||'advertising'
const tabs=computed(()=> (group.value?[['target','投放'],['ad','广告'],['search','搜索词'],['negative','否定投放']]:[['adgroup','广告组'],['placement','广告位'],['negative','否定投放']]).filter(([key])=>can(props.user,permissionKey(key))))
const filters=computed(()=>({profile_id:profileId.value,...adDates(range.value,profile.value?.timezone),state:campaign.value?'':state.value,campaign_id:campaign.value?.id||'',adgroup_id:group.value?.id||'',q:campaign.value?'':q.value,search_type:campaign.value?'all':searchType.value}))
watch([range,state,q,profileId],()=>page.value=1,{deep:true,flush:'sync'})
const workspacePath=(extra)=>campaign.value?'/advertising/workspace?'+query({...filters.value,...extra}):'/advertising/workspace-overview?'+query({...filters.value,profile_id:undefined,include_tacos:false,store:store.value,country:country.value==='GB'?'UK':country.value,...extra})
const {data,busy,error,reload,settled}=resource(()=>profileId.value&&(campaign.value||mode.value==='campaigns')?workspacePath({level:level.value,page:page.value,page_size:20}):null,{preserveOnChange:true,fetcher:async(path,body,options)=>{
 const params=new URL(path,window.location.origin).searchParams
 const result=await mobileApi(path,body,options)
 return {...result,page:Number(params.get('page')),page_size:Number(params.get('page_size'))}
}})
const {data:chartRaw,error:chartError,reload:reloadChart}=resource(()=>profileId.value&&campaign.value?workspacePath({level:group.value?'adgroup':'campaign',page:1,page_size:1}):null,{preserveOnChange:true})
const chart=computed(()=>chartRaw.value?.summaries?{...chartRaw.value,summary:chartRaw.value.summaries[currency.value],trend:chartRaw.value.trends[currency.value]||[]}:chartRaw.value)
const dashboardStores=ref([store.value]),dashboardMarkets=ref([]),dashboardTouched=ref(false),dashboardCurrency=ref('GBP')
const dashboardCountries=computed(()=>[...new Set((profileData.value?.profiles||[]).filter(p=>dashboardStores.value.includes(p.account)).map(p=>p.country==='GB'?'UK':p.country).filter(c=>props.availableMarkets.includes(c)))])
const selectedDashboardMarkets=computed(()=>dashboardTouched.value?dashboardMarkets.value:dashboardCountries.value)
const currency=computed(()=>!campaign.value&&mode.value==='dashboard'?dashboardCurrency.value:profile.value?.currency||'GBP')
const dashPath=(path,comparison='current')=>!campaign.value&&mode.value==='dashboard'&&dashboardStores.value.length&&selectedDashboardMarkets.value.length?'/mobile/'+path+'?'+query({...(path==='sales'?{include_ranking:false}:{}),stores:dashboardStores.value,markets:selectedDashboardMarkets.value,currency:dashboardCurrency.value,...dateParams(range.value),comparison}):null
const dashboard=resource(()=>dashPath('advertising-summary')),dashboardPrevious=resource(()=>dashPath('advertising-summary','previous')),dashboardSales=resource(()=>dashPath('sales')),dashboardSalesPrevious=resource(()=>dashPath('sales','previous'))
const number=v=>v==null?null:Number(v),ratio=(a,b)=>a!=null&&b?Number(a)/Number(b)*100:null
function dashValues(a,sales){const m=a.data.value?.summary||{};return [number(m.cost),number(m.sales),number(m.orders),number(m.acos),sales.data.value?.partial?null:ratio(m.cost,sales.data.value?.sales),ratio(m.orders,m.clicks)]}
const dashboardMetrics=computed(()=>{const a=dashValues(dashboard,dashboardSales),b=dashValues(dashboardPrevious,dashboardSalesPrevious);return ['广告花费','广告销售额','广告订单','ACOS','TACOS','CVR'].map((label,i)=>({label,value:a[i],previous:b[i],type:i<2?'money':i>2?'rate':null}))})
watch([campaign,group],()=>emit('header',{title:group.value?'广告组':campaign.value?'广告活动':'广告',detail:!!campaign.value}),{immediate:true})
const swipe=ref(0)
function touchCancel(){swipe.value=0}
const canGoBack=computed(()=>!!campaign.value)
const refreshBusy=ref(false)
const isBusy=computed(()=>busy.value||refreshBusy.value||dashboard.busy.value)
async function refresh(){
 if(refreshBusy.value)return false
 refreshBusy.value=true
 try{
  if(!campaign.value&&mode.value==='dashboard'){
   const resources=[dashboard,dashboardPrevious,dashboardSales,dashboardSalesPrevious]
   await Promise.all(resources.map(r=>r.reload({preserve:true})))
   return resources.every(r=>!r.error.value)
  }
  if(!profileId.value)return false
  actionError.value=''
  const scope={level:['ad','target','negative'].includes(level.value)?level.value:'campaign',campaign_id:campaign.value?.id||'',adgroup_id:group.value?.id||''}
  const currentOk=await currentCards.refresh(true)
  if(campaign.value)await refreshAdCurrent({api:mobileApi,profileId:profileId.value,scope})
  if(!currentOk&&!campaign.value)return false
  const ok=await refreshFirstPage(page,{reload,settled,error})
  if(campaign.value)await reloadChart({preserve:true})
  return ok&&!chartError.value
 }catch(e){actionError.value=e.message;return false}
 finally{refreshBusy.value=false}
}
defineExpose({back,canGoBack,refresh,busy:isBusy})
const tabPanel=ref(null),panelMinHeight=ref(0)
watch([campaign,group],()=>panelMinHeight.value=0)
async function switchTab(value){
 if(value===tab.value)return
 const scroller=props.scrollContainer,top=scroller?.scrollTop||0
 // Reserve the visible panel extent while its request replaces the rows.
 // A short/loading panel must not clamp the parent scroll position.
 if(scroller&&tabPanel.value){const r=tabPanel.value.getBoundingClientRect(),c=scroller.getBoundingClientRect();panelMinHeight.value=Math.max(0,c.bottom-r.top)}
 tab.value=value;page.value=1
 await nextTick()
 if(scroller)scroller.scrollTop=top
}
const navigationFrames=[]
let navigationRevision=0
async function restoreScroll(top){
 const revision=++navigationRevision
 await nextTick()
 if(revision===navigationRevision&&props.scrollContainer)props.scrollContainer.scrollTop=top
}
function open(row){
 navigationFrames.push({
  list:captureRows(),dateRange:range.value,tab:tab.value,chart:chartRaw.value,
  scroll:props.scrollContainer?.scrollTop||0,
 })
 chartRaw.value=null
 profileId.value=row.profile_id||profileId.value
 if(row.kind==='campaign'){
  campaign.value=row
  tab.value='adgroup'
 }else{
  group.value=row
  tab.value=tabs.value[0]?.[0]||'target'
 }
 page.value=1
 void restoreScroll(0)
}
function back(){
 const frame=navigationFrames.pop()
 if(group.value)group.value=null
 else campaign.value=null
 tab.value=frame?.tab||'adgroup'
 if(!frame)chartRaw.value=null
 if(frame){
  range.value=frame.dateRange
  chartRaw.value=frame.chart
  restoreRows(frame.list)
 }
 void restoreScroll(frame?.scroll||0)
}
const viewEntity=row=>row&&({id:row.id,name:row.name,state:row.state,targeting_type:row.targeting_type})
watch([store,country,range,state,mode,campaign,group,tab],()=>{
 emit('resume-ads',{
  store:store.value,country:country.value,range:range.value,state:state.value,mode:mode.value,
  campaign:viewEntity(campaign.value),group:viewEntity(group.value),tab:tab.value,
 })
})
function clearAsin(){q.value='';search.value='';searchType.value='name';emit('clear-context')}
const keypadOpen=ref(true)
const modal=ref(null),form=ref({}),sending=ref(false),actionError=ref(''),job=ref(null),suggestionBusy=ref(false),suggestionError=ref(''),suggestions=ref({}),options=ref(null),requestId=ref(''),previewId=ref('')
const {rows:loadedRows,sentinel,hasMore,capture:captureRows,restore:restoreRows}=useInfiniteRows({
 data,busy,error,page,filterKey:computed(()=>workspacePath({level:level.value})),
 active:computed(()=>props.active&&(!!campaign.value||mode.value==='campaigns')&&!modal.value&&!refreshBusy.value),
 root:computed(()=>props.scrollContainer),key:r=>r.key||[r.profile_id,r.kind,r.id].join('|')
})
const currentCards=useCampaignCurrent({api:mobileApi,profileId,campaign,loadedRows,root:computed(()=>props.scrollContainer),timezone:computed(()=>profile.value?.timezone),active:computed(()=>props.active&&(!!campaign.value||mode.value==='campaigns'))})
const rows=currentCards.rows
const failedAdImages=reactive(new Set())
const adjustments=createAdAdjustments(reactive(new Map()))
watch(data,value=>adjustments.reconcile(value?.rows,profileId.value))
const actionProfile=computed(()=>modal.value?.row.profile_id||profileId.value)
const matches={EXACT:'精准',PHRASE:'词组',BROAD:'广泛',NEGATIVE_EXACT:'否定精准',NEGATIVE_PHRASE:'否定词组',NEGATIVE_PRODUCT:'否定商品',ASIN:'否定商品',CLOSE:'紧密匹配',LOOSE:'宽泛匹配',SUBSTITUTES:'同类商品',COMPLEMENTS:'关联商品'}
const matchOptions=computed(()=>modal.value?.type==='negative'?(/^B[A-Z0-9]{9}$/i.test(form.value.text||'')?['ASIN']:['NEGATIVE_EXACT','NEGATIVE_PHRASE']):['EXACT','PHRASE','BROAD'])
const destinations=computed(()=>{const manual=new Map((options.value?.campaigns||[]).filter(c=>c.targeting==='MANUAL').map(c=>[c.id,c.name]));return(options.value?.groups||[]).filter(g=>manual.has(g.campaign_id)).map(g=>({...g,label:manual.get(g.campaign_id)+' / '+g.name}))})
let timer,searchTimer,epoch=0,suggestEpoch=0
watch(search,v=>{clearTimeout(searchTimer);searchTimer=setTimeout(()=>{q.value=v.trim();searchType.value=/^[A-Z0-9]{10}$/i.test(q.value)?'asin':'name'},300)})
onBeforeUnmount(()=>{disposed=true;for(const t of backgroundJobs.values())clearTimeout(t);clearTimeout(searchTimer);epoch++;suggestEpoch++;clearTimeout(timer)})
function resetModal(type,row){keypadOpen.value=true;epoch++;clearTimeout(timer);modal.value={type,row,original:adjustments.value(row,type,profileId.value)};form.value={state:row.state,value:'',text:row.name,matches:type==='negative'?(/^B[A-Z0-9]{9}$/i.test(row.name)?['ASIN']:['NEGATIVE_EXACT']):['EXACT'],group:group.value?.id||row.adgroup_id,bids:{EXACT:row.default_bid??'',PHRASE:row.default_bid??'',BROAD:row.default_bid??''}};actionError.value='';suggestionError.value='';suggestions.value={};job.value=null;options.value=null;requestId.value=crypto.randomUUID();previewId.value=''}
function edit(row,type){if(adjustments.blocked(row,type,profileId.value))return;resetModal(type,row)}
async function searchAction(row,type){resetModal(type,row);const current=epoch;if(type==='keyword'){sending.value=true;try{const v=await mobileApi('/advertising/create/options?'+query({profile_id:actionProfile.value}));if(current!==epoch)return;options.value=v;if(!destinations.value.some(g=>g.id===form.value.group))form.value.group=destinations.value[0]?.id||'';const g=destinations.value.find(g=>g.id===form.value.group);if(g)for(const key of ['EXACT','PHRASE','BROAD'])form.value.bids[key]=g.default_bid??''}catch(e){if(current===epoch)actionError.value=e.message}finally{sending.value=false}await loadSuggestions()}}
async function loadSuggestions(){if(modal.value?.type!=='keyword'||!form.value.group||!form.value.matches.length||!form.value.text?.trim())return;const current=++suggestEpoch;const modalEpoch=epoch;suggestionBusy.value=true;suggestionError.value='';suggestions.value={};try{const d=await mobileApi('/advertising/search-actions/suggestions',{profile_id:actionProfile.value,adgroup_id:form.value.group,mode:'keyword',items:form.value.matches.map(match=>({text:form.value.text.trim(),match}))});if(current===suggestEpoch&&modalEpoch===epoch)suggestions.value=Object.fromEntries(d.items.map(i=>[i.match,i.suggestion]))}catch(e){if(current===suggestEpoch&&modalEpoch===epoch)suggestionError.value=e.message}finally{if(current===suggestEpoch)suggestionBusy.value=false}}
function changeMatch(code,only=false){if(only)form.value.matches=[code];else if(form.value.matches.includes(code))form.value.matches=form.value.matches.filter(x=>x!==code);else form.value.matches.push(code);loadSuggestions()}
async function poll(path,token){try{const result=await mobileApi(path);if(token!==epoch)return;job.value=result;if(['sending','queued','submitting'].includes(result.status))timer=setTimeout(()=>poll(path,token),3000);else{reload();reloadChart()}}catch(e){if(token===epoch)actionError.value=e.message}}
const backgroundJobs=new Map()
let disposed=false
async function trackBackground(path,label,key,jobId){
 try{
  const result=await mobileApi(path);if(disposed)return
  const change=adjustments.settle(key,jobId,result)
  if(change?.state==='pending'){backgroundJobs.set(path,setTimeout(()=>trackBackground(path,label,key,jobId),3000));return}
  backgroundJobs.delete(path);reload({preserve:true});reloadChart({preserve:true});currentCards.refresh(true)
  if(change?.state==='failed')reportFailure(label+'：'+(change.message||'广告调整失败'))
 }catch(e){if(!disposed){
  adjustments.settle(key,jobId,{status:'unknown',message:e.message})
  backgroundJobs.set(path,setTimeout(()=>trackBackground(path,label,key,jobId),15000))
 }}
}
async function submit(){if(sending.value||job.value)return;actionError.value='';const m=modal.value,f=form.value;if(['keyword','negative'].includes(m.type)&&!f.matches.length){actionError.value='至少选择一种匹配方式';return}if(m.type==='keyword'&&(!f.group||f.matches.some(k=>!(Number(f.bids[k])>0)))){actionError.value='请选择广告组并填写每种匹配方式的竞价';return}if(['bid','budget'].includes(m.type)&&!validAdAmount(f.value)){actionError.value='请输入大于 0 的金额';return}if(m.type==='placement'){try{placementChange(m.row,f.value)}catch(e){actionError.value=e.message;return}}sending.value=true;try{let path;if(['keyword','negative'].includes(m.type)){const body={request_id:requestId.value,profile_id:actionProfile.value,adgroup_id:f.group,mode:m.type,items:f.matches.map(match=>({text:f.text.trim(),match,...(m.type==='keyword'?{bid:Number(f.bids[match])}:{})}))};job.value=await mobileApi('/advertising/search-actions/submit',body);path='/advertising/search-actions/status/'+job.value.id}else if(m.type==='bid'){job.value=await submitAdBid(mobileApi,{requestId:requestId.value,profile:actionProfile.value,row:m.row,value:f.value});path='/advertising/edit/bulk-status/'+job.value.id}else{const changes=m.type==='placement'?placementChange(m.row,f.value):m.type==='state'?{state:f.state}:m.type==='budget'?{dailyBudget:Number(f.value)}:{bid:Number(f.value)};if(!previewId.value){const p=await mobileApi('/advertising/edit/preview',{profile_id:actionProfile.value,kind:m.row.kind,entity_id:m.row.id,changes});previewId.value=p.id}job.value=await mobileApi('/advertising/edit/bulk-submit',{request_id:requestId.value,ids:[previewId.value],acknowledge_archive:false});path='/advertising/edit/bulk-status/'+job.value.id}if(!handoffAdEdit(m.type,job.value,{close:()=>{modal.value=null;epoch++;},track:accepted=>{const key=adjustments.start(m.row,m.type,actionProfile.value,m.original,f.value,accepted);trackBackground(path,m.row.name,key,accepted.id)}}))poll(path,epoch)}catch(e){job.value=null;actionError.value=e.message}finally{sending.value=false}}
function close(){if(sending.value)return;epoch++;suggestEpoch++;clearTimeout(timer);modal.value=null}
async function viewProduct(r){actionError.value='';try{const d=await mobileApi('/mobile/products?'+query({stores:[store.value],markets:[country.value==='GB'?'UK':country.value],asin:r.asin}));const item=d.rows.find(x=>x.sku===r.sku)||d.rows[0];if(item)emit('product',item.id);else actionError.value='该 ASIN 尚未同步到商品库'}catch(e){actionError.value=e.message}}
function editable(r){return r.state!=='ARCHIVED'&&can(props.user,permissionKey(r.kind==='keyword'?'target':r.kind==='negative_keyword'||r.kind==='negative_target'?'negative':r.kind),'operate')}
function tags(r){return [...(r.existing_matches||[]).map(x=>({text:'已投'+matches[x],negative:false})),...(r.negative_matches||[]).map(x=>({text:({NEGATIVE_EXACT:'已否精准',NEGATIVE_PHRASE:'已否词组',NEGATIVE_PRODUCT:'已否商品'})[x]||x,negative:true}))]}
</script>
<template><span v-if="swipe" class="edge-back-hint" aria-hidden="true">‹</span><Teleport defer to="#mobile-ads-switch"><div v-if="!campaign" class="ads-switch"><button :class="{active:mode==='dashboard'}" @click="mode='dashboard'">仪表盘</button><button :class="{active:mode==='campaigns'}" @click="mode='campaigns'">广告活动</button></div></Teleport>
<Teleport defer to="#mobile-ads-filters"><div v-if="!campaign&&mode==='dashboard'" class="scope-selects multi-scope ads-dashboard-filters"><MultiFilter v-model="dashboardStores" :options="user.stores.map(s=>({value:s,label:s}))" label="广告店铺" all-label="所有店铺"/><MultiFilter :model-value="selectedDashboardMarkets" @update:model-value="v=>{dashboardMarkets=v;dashboardTouched=true}" :options="orderedCountries(dashboardCountries).map(c=>({value:c,label:countries[c]||c}))" label="广告国家" all-label="所有国家"/><CustomSelect v-model="dashboardCurrency" aria-label="广告仪表盘币种"><option>GBP</option><option>EUR</option><option>CNY</option></CustomSelect><DateFilter v-model="range" :allow-today="false" label="广告"/></div><div v-else class="scope-selects live-ad-filters"><CustomSelect v-model="store" :disabled="!!campaign" aria-label="广告店铺"><option v-for="s in user.stores" :key="s">{{s}}</option></CustomSelect><CustomSelect v-model="country" :disabled="!!campaign" aria-label="广告国家"><option v-for="c in countryOptions" :value="c" :key="c">{{countries[c]||c}}</option></CustomSelect><CustomSelect :value="campaign?(group?.state||campaign.state):state" @change="state=$event.target.value" :disabled="!!campaign" aria-label="广告状态筛选"><option value="NOT_ARCHIVED">已归档除外</option><option value="ENABLED">已开启</option><option value="PAUSED">已暂停</option><option value="ARCHIVED">已归档</option><option value="">全部状态</option></CustomSelect><DateFilter v-model="range" :allow-today="false" label="广告"/><button v-if="!campaign" class="ad-search-toggle" :class="{filtered:q}" aria-label="展开广告搜索" :aria-expanded="searchOpen" @click="toggleSearch"><Icon name="search" :size="18"/></button></div></Teleport>
<p v-if="profileError" class="live-error">{{profileError}} <button @click="reloadProfiles">重试</button></p>
<section v-if="!campaign&&mode==='dashboard'" class="card" data-testid="ad-dashboard-effect"><div class="section-heading"><h3>广告效果</h3><span class="badge neutral">SP</span></div><p v-if="dashboard.busy.value" class="live-muted">正在加载…</p><LiveChart :points="dashboard.data.value?.trend||[]" :currency="currency"/><AdMetrics :items="dashboardMetrics" :currency="{GBP:'£',EUR:'€',CNY:'¥'}[currency]" :range="range"/><p v-if="dashboard.error.value" class="live-error">{{dashboard.error.value}} <button @click="dashboard.reload();dashboardPrevious.reload();dashboardSales.reload();dashboardSalesPrevious.reload()">重试</button></p></section>
<p v-if="profileData&&!profileId" class="live-empty">所选店铺暂无授权广告账户</p><template v-if="profileId"><p v-if="searchType==='asin'&&q&&campaign" class="live-asin">ASIN：{{q}} <button v-if="!campaign" @click="clearAsin" aria-label="清除ASIN筛选">×</button></p><form v-if="!campaign&&mode==='campaigns'&&searchOpen" class="searchbox activity-search" @submit.prevent="q=search.trim();searchType=/^[A-Z0-9]{10}$/i.test(q)?'asin':'name'"><span v-if="searchType==='asin'&&q" class="live-search-kind">ASIN</span><Icon v-else name="search" :size="18"/><span class="search-input-slot"><input ref="searchInput" v-model="search" placeholder="搜索广告活动、ASIN" aria-label="搜索广告活动"/></span><button v-if="search" type="button" @click="clearAsin" aria-label="清除搜索">×</button></form>
<div v-if="campaign" class="detail-title campaign-detail-title live-detail-title"><span class="badge">SP · {{campaign.targeting_type==='AUTO'?'自动投放':'手动投放'}}</span><h2 :title="group?campaign.name+'-'+group.name:campaign.name">{{group?campaign.name+'-'+group.name:campaign.name}}</h2></div><section v-if="campaign" class="card campaign-chart-summary"><p v-if="chartError" class="live-error">{{chartError}} <button @click="reloadChart">重试</button></p><LiveChart :points="chart?.trend||[]" :currency="currency"/><LiveMetrics :metrics="chart?.summary" :currency="currency" :ready="!!chart?.metrics_ready" summary/><p class="live-muted">{{chart?.coverage?.complete?'日报已齐':'日报未齐，当前为已同步部分'}} · {{chart?.report_at?'更新于 '+new Date(chart.report_at).toLocaleString('zh-CN'):'尚未同步日报'}}</p></section>
<div v-if="campaign" class="segment"><button v-for="t in tabs" :key="t[0]" :class="{active:tab===t[0]}" @click="switchTab(t[0])">{{t[1]}}</button></div><div v-if="campaign||mode==='campaigns'" ref="tabPanel" class="live-ad-tab-panel" :style="{minHeight:panelMinHeight+'px',overflowAnchor:'none'}"><p v-if="error" class="live-error">{{error}} <button @click="reload">重试</button></p><p v-if="actionError&&!modal" class="live-error">{{actionError}}</p><p v-if="busy&&!rows.length" class="live-empty">正在加载广告…</p><p v-else-if="!busy&&!rows.length&&!error" class="live-empty">{{level==='negative'?'暂无否定投放':'暂无符合条件的数据'}}</p>
<p v-if="rows.length" class="campaign-current-note" role="status">{{currentCards.busy.value?'正在更新状态与预算，暂显示上次结果':currentCards.error.value||(currentCards.checkedAt.value?'状态更新于 '+new Date(currentCards.checkedAt.value).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'}):'状态为上次读取结果')}}</p><article v-for="r in rows" :key="r.key||r.id" class="card live-ad-card"><div class="live-ad-head"><template v-if="level==='ad'"><img v-if="r.image&&!failedAdImages.has(r.image)" :src="r.image" alt="" loading="lazy" decoding="async" @error="failedAdImages.add(r.image)"/><span v-else class="live-ad-image-placeholder" role="img" aria-label="暂无商品图片"><Icon name="box" :size="20"/></span></template><div class="live-ad-name"><button v-if="['campaign','adgroup'].includes(level)" :title="r.name" @click="open(r)"><h3>{{r.name}}</h3><Icon name="chevron" :size="17"/></button><h3 v-else>{{level==='ad'?r.product_name||r.asin||r.sku:r.name}}</h3><span v-if="level==='campaign'" class="badge">SP · {{r.targeting_type==='AUTO'?'自动':'手动'}}</span><span v-if="['target','negative'].includes(level)&&matches[r.match_type]" class="badge">{{matches[r.match_type]}}</span><small v-if="level==='ad'" class="live-ad-product-meta"><span v-if="r.sku">{{r.sku}} · </span><span class="live-ad-stock">FBA 可售 {{num(r.available)}}</span></small></div><div v-if="level==='search'" class="live-search-actions"><button :disabled="!can(user,'advertising.search','operate')&&!can(user,'advertising.target','operate')" @click="searchAction(r,'keyword')">添加</button><button :disabled="!can(user,'advertising.search','operate')&&!can(user,'advertising.negative','operate')" @click="searchAction(r,'negative')">否定</button></div><span v-else-if="level==='placement'" class="live-muted">活动{{status(r.state)}}</span><button v-else-if="r.state" :class="['live-state','state-'+r.state.toLowerCase()]" :disabled="!editable(r)" @click="edit(r,'state')">{{status(r.state)}} <Icon v-if="editable(r)" name="down" :size="12"/></button></div>
<div v-if="extraDeliveryLabels(r,level).length" class="mobile-delivery" :title="deliverySource(r)"><span v-for="item in extraDeliveryLabels(r,level)" :key="item.label" :class="['delivery-'+item.tone]">{{item.label}}</span><small v-if="deliverySource(r)">{{deliverySource(r)}}</small></div><div v-if="level==='search'&&tags(r).length" class="live-tags live-search-tags"><span v-for="t in tags(r)" :key="t.text" :class="['badge',{red:t.negative}]">{{t.text}}</span></div><p v-if="level==='adgroup'" class="live-muted">{{num(r.target_count)}} 个投放项</p><CampaignBudget v-if="level==='campaign'" :row="r" :change="adjustments.get(r,'budget',profileId)" :currency="currency" :disabled="!editable(r)||adjustments.blocked(r,'budget',profileId)" @edit="edit(r,'budget')"/><div v-if="level==='target'" class="live-bid"><span class="live-bid-value"><span>竞价</span><AdAdjustmentValue :value="r.bid" :change="adjustments.get(r,'bid',profileId)" :currency="currency"/></span><button :disabled="!editable(r)||adjustments.blocked(r,'bid',profileId)" @click="edit(r,'bid')">调整竞价 <Icon name="edit" :size="14"/></button></div><button v-if="level==='placement'" class="campaign-budget live-budget" :disabled="!editable(r)||adjustments.blocked(r,'placement',profileId)" :aria-label="'调整'+r.name+'竞价'" @click="edit(r,'placement')"><span>竞价调整</span><AdAdjustmentValue :value="r.adjustment" :change="adjustments.get(r,'placement',profileId)" percent/><Icon name="edit" :size="16"/></button><LiveMetrics v-if="level!=='negative'" :metrics="r.metrics" :currency="currency" :ready="!!data.metrics_ready"/><button v-if="level==='ad'&&can(user,'listing')" class="live-link" @click="viewProduct(r)">查看商品详情 ›</button></article><div ref="sentinel" class="infinite-sentinel" role="status">{{busy&&rows.length?'正在加载更多…':!error&&rows.length&&!hasMore?'已显示全部':''}}<button v-if="error&&rows.length" @click="reload({preserve:true})">加载失败，点击重试</button></div><p v-if="data?.report_at" class="live-muted live-center">日报更新于 {{new Date(data.report_at).toLocaleString('zh-CN')}}</p></div></template>
<MobileSheet v-if="modal" label="修改广告" @close="close"><div class="live-row"><h2>{{({state:'修改状态',budget:'调整每日预算',bid:'调整竞价',placement:'调整广告位竞价',keyword:'添加关键词',negative:'添加否定关键词'})[modal.type]}}</h2><button :disabled="sending" @click="close" aria-label="关闭">×</button></div><p class="live-muted">{{modal.row.name}}</p><form @submit.prevent="submit"><div class="mobile-edit-body"><fieldset v-if="!job" :disabled="sending||!!previewId"><label v-if="modal.type==='state'">状态<CustomSelect v-model="form.state"><option value="ENABLED">已开启</option><option value="PAUSED">已暂停</option></CustomSelect></label><template v-else-if="['bid','budget','placement'].includes(modal.type)"><AdValueEditor v-model="form.value" :original="modal.original" :currency="currency" :type="modal.type" :editing="keypadOpen" @edit="keypadOpen=true" @done="keypadOpen=false"/><p v-if="modal.type==='placement'" class="live-muted">可填写 0–900%。仅调整此广告位的加价比例。</p><p v-if="modal.type==='bid'&&modal.row.suggestion" class="live-muted">建议竞价 {{money(modal.row.suggestion.mid,currency)}}（{{money(modal.row.suggestion.low,currency)}}–{{money(modal.row.suggestion.high,currency)}}）</p></template><template v-else><label v-if="modal.type==='keyword'">添加到广告活动 / 广告组<CustomSelect v-model="form.group" @change="loadSuggestions"><option v-for="g in destinations" :key="g.id" :value="g.id">{{g.label}}</option></CustomSelect></label><p v-if="modal.type==='keyword'&&!destinations.length&&!sending" class="live-error">暂无可用的手动投放广告组</p><label>关键词<input v-model="form.text" required @change="loadSuggestions"/></label><label>匹配方式（可多选）</label><div class="live-match" v-for="k in matchOptions" :key="k"><label><input type="checkbox" :checked="form.matches.includes(k)" @change="changeMatch(k)"/>{{matches[k]}}</label><button type="button" class="select-only" @click="changeMatch(k,true)">仅选</button></div><template v-if="modal.type==='keyword'"><div class="live-row live-section"><span>竞价 {{currency}}</span><button type="button" :disabled="suggestionBusy" @click="loadSuggestions">{{suggestionBusy?'加载建议…':'刷新建议竞价'}}</button></div><p v-if="suggestionError" class="live-error">{{suggestionError}}</p><label v-for="k in form.matches" :key="k">{{matches[k]}}<input v-model="form.bids[k]" type="number" min="0.01" step="0.01" required/><small v-if="suggestions[k]">建议 {{money(suggestions[k].mid,currency)}}（{{money(suggestions[k].low,currency)}}–{{money(suggestions[k].high,currency)}}） <button type="button" @click="form.bids[k]=suggestions[k].mid">采用</button></small><small v-else>{{suggestionBusy?'加载中':'暂无建议竞价，可手动填写'}}</small></label></template></template><p class="live-muted">提交到亚马逊后，结果将记录为移动端操作。</p></fieldset><div v-else class="live-result"><b>{{status(job.status)}}</b><p>{{job.message}}</p><div v-for="(item,i) in job.items" :key="i">{{item.text}} · {{status(item.status)}}<p>{{item.message}}</p></div><small>任务 {{job.id}}</small></div><p v-if="actionError" class="live-error">{{actionError}}</p></div><footer class="mobile-edit-footer"><NumericKeypad v-if="!job&&keypadOpen&&['bid','budget','placement'].includes(modal.type)" v-model="form.value" :integer="modal.type==='placement'" :disabled="sending||!!previewId" @done="keypadOpen=false"/><button v-if="!job" type="submit" class="mobile-primary" :disabled="sending">{{sending?'处理中…':'提交'}}</button><button v-else type="button" class="mobile-primary" @click="close">关闭</button></footer></form></MobileSheet></template>
