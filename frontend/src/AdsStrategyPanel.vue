<script setup lang="ts">
import {orderedCountries} from './countryOrder'

import {displayUser} from './userNames'
import {ref,computed,onMounted,onUnmounted,watch,reactive,shallowRef} from 'vue'
import {ElMessage,ElMessageBox} from 'element-plus'
import {api,can,session} from './session'
import {queuedJob,applyingJob,strategyJobs,activeJob} from './strategyJobs'
import AdsStrategyLog from './AdsStrategyLog.vue'
import AdsScheduleClock from './AdsScheduleClock.vue'
import {countries as countryNames,strategyZone,strategyTimeName,normalizeStrategyTime,overnight,localDate,beijingClock,executionTime} from './adsStrategyTime'
import {useTableWidths} from './tableWidths'
const tableWidths=useTableWidths('AdsStrategyPanel')
const executionLog=ref<any>(null)
const props=defineProps<{profiles:any[],context?:any,store:string,country:string}>()
const names:Record<string,string>={state:'分时状态',state_budget:'分时状态-预算',budget:'分时预算',acos_budget:'ACOS 整点加预算',bid:'分时竞价',inventory:'库存规则'}
const states:Record<string,string>={baseline_changed:'基准已修改',waiting:'等待检查',idle:'已检查',pending:'待确认',sending:'提交中',succeeded:'已执行',failed:'失败',unknown:'待核对',conflict:'外部修改'}
const data=ref<any>({templates:[],bindings:[]}),busy=ref(false),dialog=ref(false),readOnly=ref(false),form=ref<any>({}),applying=ref<any>(null),applyStore=ref(''),applyGroup=ref(''),q=ref(''),choices=shallowRef<any[]>([]),selected=ref<any[]>([]),options=shallowRef<any>({campaigns:[],groups:[]}),details=ref<any>(null)
const conversionDay=ref('')
const sites=(t:any):string[]=>t?.config?.countries?.length?t.config.countries:t?.country?[t.country]:[]
const formSites=computed(()=>form.value.config?.countries as string[]||[])
const siteTimes=computed(()=>formSites.value.map(code=>{
  const zone=strategyZone(code,props.profiles)
  return {code,zone,name:strategyTimeName(code,zone)}
}))
const formTimeName=computed(()=>siteTimes.value.length===1?siteTimes.value[0].name:'各站点当地时间')
watch(()=>[formSites.value[0],dialog.value],()=>{if(dialog.value&&siteTimes.value.length)conversionDay.value=localDate(siteTimes.value[0].zone)})
const previewDay=(w:any)=>form.value.config?.mode==='calendar'&&w.dates?.length?w.dates[0]:conversionDay.value
function windowBeijing(w:any,zone:string){
  const day=previewDay(w)
  return day+' 开始的时段：北京时间 '+beijingClock(day,w.start,zone)+' 至 '+beijingClock(day,w.end,zone,overnight(w)?1:0)
}
const isHalfHour=(time:string)=>/^(?:[01]\d|2[0-3]):(?:00|30)$/.test(time)
function validateClocks(){
 if(form.value.kind==='inventory'&&form.value.config.inventory_frequency==='daily'&&!isHalfHour(form.value.config.inventory_time)){ElMessage.warning('每日定时请选择整点或半点执行时间');return false}
 for(const [i,w] of form.value.config.windows.entries()){
  const start=normalizeStrategyTime(w.start),end=normalizeStrategyTime(w.end,true)
  if(!start||!end){ElMessage.warning(`第 ${i+1} 个时段请输入有效时间，例如 08:00；结束时间可用 24:00`);return false}
  if(form.value.config.mode==='daily'&&(!isHalfHour(start)||(end!=='24:00'&&!isHalfHour(end)))){ElMessage.warning(`第 ${i+1} 个时段按天设置请选择整点或半点时间`);return false}
  if(start===end){ElMessage.warning(`第 ${i+1} 个时段起止时间不能相同；全天请选择 00:00 至 24:00`);return false}
  w.start=start;w.end=end
 }
 return true
}
const editable=computed(()=>!props.context&&can('advertising','operate'))
const countryCode=(code:string)=>code==='GB'?'UK':code
const stores=computed(()=>Array.from(new Set(props.profiles.filter(p=>sites(applying.value).includes(countryCode(p.country))).map(p=>p.account))))
const countries=computed(()=>Array.from(new Set(props.profiles.map(p=>p.country==='GB'?'UK':p.country))))
const profiles=computed(()=>props.profiles.filter(p=>p.account===applyStore.value&&sites(applying.value).includes(countryCode(p.country))))
const campaignQuery=ref(''),campaignFilter=ref('')
const normalizeCampaignSearch=(value:string)=>value.normalize('NFKC').toLowerCase().trim()
function matchesCampaign(name:string){
  const text=normalizeCampaignSearch(name)
  return normalizeCampaignSearch(campaignFilter.value).split(/\s+/).filter(Boolean).every(term=>text.includes(term))
}
const groups=computed(()=>{
  const ids=new Set(options.value.campaigns.filter((c:any)=>matchesCampaign(c.name||'')).map((c:any)=>c.profile_id+':'+c.id))
  return options.value.groups.filter((g:any)=>matchesSite(rowSite(g))&&ids.has(g.profile_id+':'+g.campaign_id))
})
const templateCountry=ref(''),applyCountries=ref<string[]>([])
const matchesSite=(code:string)=>!applyCountries.value.length||applyCountries.value.includes(countryCode(code))
const siteQuery=ref(''),bidSource=ref('')
const siteOptions=computed(()=>orderedCountries(sites(applying.value)).filter(code=>matchesCountry(code,siteQuery.value)))
function filterSites(value:string){siteQuery.value=value}
const budgetOp=ref('≥'),budgetAmount=ref<number|null>(null)
const comparisons:Record<string,(value:number,limit:number)=>boolean>={
  '>':(a,b)=>a>b,'≥':(a,b)=>a>=b,'=':(a,b)=>a===b,'≤':(a,b)=>a<=b,'<':(a,b)=>a<b
}
function matchesCountry(code:string,query:string){
  return matchesText([code,countryNames[code],code==='UK'?'GB':''].join(' '),query)
}
const profileIndex=computed(()=>new Map(props.profiles.map(p=>[p.id,p])))
function matchesApply(row:any){
  if(applying.value?.kind==='bid' && bidSource.value){
    const independent=row.current_bid!=null&&!row.bid_inherited
    if(independent!==(bidSource.value==='own'))return false
  }
  const country=rowSite(row)
  const limit=budgetAmount.value
  return matchesSite(country)&&(limit==null||
    (Number.isFinite(row.daily_budget)&&comparisons[budgetOp.value](row.daily_budget,limit)))
}
function moneyLabel(row:any,amount:number){
  if(!Number.isFinite(amount))return '—'
  return [amount.toFixed(2),profileIndex.value.get(row.profile_id)?.currency].filter(Boolean).join(' ')
}
const rowSite=(row:any)=>countryCode(profileIndex.value.get(row.profile_id)?.country||applying.value?.country)
const profileStore=(id:string)=>props.profiles.find(p=>p.id===id)?.account||'未知店铺'
const coverByProfile=shallowRef<Record<string,any>>({})
const coverFor=(row:any)=>coverByProfile.value[row.profile_id]?.[row.entity_id||row.id]
function daysLabel(days:number|null|undefined){
  if(days==null)return '无法估算'
  return (Math.floor(days*100+1e-9)/100)+' 天'
}
function coverTip(row:any){
  const products=coverFor(row)?.products
  if(!products?.length)return '暂无启用的投放商品或未取得库存数据'
  return ['按近 7 天销量加权。全部零销量且有库存时按 1000 天计，全部售罄为 0 天。',...products.map((p:any)=>
    [p.sku||p.asin||'未知商品','可售 '+(p.available??'—')+' 件','销量 '+(p.units??'—')+' 件',p.note||daysLabel(p.days)].join(' · ')
  )].join('\n')
}
const campaignNames=computed(()=>new Map(options.value.campaigns.map((c:any)=>[c.profile_id+':'+c.id,c.name])))
const appliedBindings=computed(()=>data.value.bindings.filter((b:any)=>b.template_id===applying.value?.id&&b.active).map((b:any)=>({...b,store:profileStore(b.profile_id),campaign_name:campaignNames.value.get(b.profile_id+':'+b.campaign_id)||(b.kind==='campaign'?b.name:b.campaign_id)})))
const added=ref<any[]>([]),removed=ref<any[]>([]),rightSelected=ref<any[]>([]),rightQuery=ref(''),rightFilter=ref('')
const entityKey=(r:any)=>r.profile_id+':'+r.kind+':'+(r.entity_id||r.id)
const groupKey=(r:any)=>r.profile_id+':'+(r.adgroup_id||r.id)
const applyLimit=3000
const changeCount=computed(()=>added.value.length+removed.value.length)
const hasChanges=computed(()=>changeCount.value>0&&changeCount.value<=applyLimit)
const removedIds=computed(()=>new Set(removed.value.map(r=>r.id)))
const rightRows=computed(()=>[
  ...appliedBindings.value.filter((b:any)=>!removedIds.value.has(b.id)).map((b:any)=>({...b,pending:false})),
  ...added.value.map(r=>({...r,pending:true}))
])
const rightKeys=computed(()=>new Set(rightRows.value.map(entityKey)))
const matchesText=(text:string,query:string)=>normalizeCampaignSearch(query).split(/\s+/).filter(Boolean).every(term=>normalizeCampaignSearch(text).includes(term))
const filteredRight=computed(()=>rightRows.value.filter(r=>matchesApply(r)&&matchesText([r.name,r.store,r.campaign_name,r.asin,r.sku,r.entity_id||r.id].join(' '),rightFilter.value)))
const availableRows=computed(()=>{
  const pool=[...choices.value,...removed.value.filter(r=>profiles.value.some(p=>p.id===r.profile_id)).map(r=>({...r,id:r.entity_id}))]
  const unique=new Map(pool.map(r=>[entityKey(r),r]))
  return [...unique.values()].filter(r=>!rightKeys.value.has(entityKey(r)))
})
const filtered=computed(()=>{
  return availableRows.value.filter(r=>matchesApply(r)&&matchesCampaign(r.campaign_name||(r.kind==='campaign'?r.name:''))&&matchesText([r.name,r.asin,r.sku,r.campaign_name,r.entity_id||r.id].join(' '),q.value)&&(!applyGroup.value||groupKey(r)===applyGroup.value))
})
function pagedSelection(source:{readonly value:any[]},selection:{value:any[]}){
  const page=ref(1),size=ref(50),table=ref<any>()
  const rows=computed(()=>source.value.slice((page.value-1)*size.value,page.value*size.value))
  const keys=computed(()=>new Set(selection.value.map(entityKey)))
  const count=computed(()=>rows.value.filter(row=>keys.value.has(entityKey(row))).length)
  function toggle(items:any[],checked:boolean){
    const next=new Map(selection.value.map(row=>[entityKey(row),row]))
    for(const row of items){
      if(checked)next.set(entityKey(row),row)
      else next.delete(entityKey(row))
    }
    selection.value=[...next.values()]
  }
  function reset(){page.value=1;selection.value=[];table.value?.setScrollTop(0)}
  watch(size,()=>{page.value=1})
  watch(()=>source.value.length,n=>{page.value=Math.min(page.value,Math.max(1,Math.ceil(n/size.value)))})
  watch([page,size],()=>table.value?.setScrollTop(0),{flush:'post'})
  return reactive({page,size,table,rows,keys,count,toggle,reset})
}
const leftPage=pagedSelection(filtered,selected),rightPage=pagedSelection(filteredRight,rightSelected)
const remaining=computed(()=>Math.max(0,applyLimit-changeCount.value))
function clearSelection(){leftPage.reset();rightPage.reset()}
function resetDraft(){added.value=[];removed.value=[];rightQuery.value='';rightFilter.value='';clearSelection()}
function addSelected(){
  const visible=new Set(filtered.value.map(entityKey))
  const keys=new Set(rightKeys.value)
  const restored=new Set<string>()
  const additions=[]
  const originals=new Set(removed.value.map(entityKey))
  for(const row of selected.value){
    const key=entityKey(row)
    if(!visible.has(key)||keys.has(key))continue
    keys.add(key)
    if(originals.has(key))restored.add(key)
    else additions.push({...row})
  }
  removed.value=removed.value.filter(r=>!restored.has(entityKey(r)))
  added.value.push(...additions)
  clearSelection()
}
function removeSelected(rows:any[]){
  const wanted=new Set(rows.map(entityKey))
  rows=filteredRight.value.filter(row=>wanted.has(entityKey(row)))
  const pending=new Set(rows.filter(r=>r.pending).map(entityKey))
  added.value=added.value.filter(r=>!pending.has(entityKey(r)))
  removed.value.push(...rows.filter(r=>!r.pending&&!removedIds.value.has(r.id)).map(r=>({...r})))
  clearSelection()
}
function queryRight(){rightFilter.value=rightQuery.value;rightPage.reset()}
function closeApply(){if(busy.value)return;choiceRequest++;resetDraft();applying.value=null}
watch(applyCountries,()=>{applyGroup.value=''})
watch([applyCountries,budgetOp,budgetAmount,bidSource],clearSelection)
watch([q,applyGroup,campaignFilter],leftPage.reset)
let choiceRequest=0,choicesLoadedAt=0
async function storeChanged(){
  choiceRequest++;choices.value=[];clearSelection();applyGroup.value='';campaignQuery.value='';campaignFilter.value='';q.value='';options.value={campaigns:[],groups:[]}
  await loadChoices()
}
async function queryChoices(){
  if(!profiles.value.length||busy.value)return
  leftPage.reset()
  campaignFilter.value=campaignQuery.value
  // The endpoint returns every candidate for the store regardless of search text.
  if(Date.now()-choicesLoadedAt>60000)await loadChoices()
  if(!groups.value.some((g:any)=>groupKey(g)===applyGroup.value))applyGroup.value=''
}
const templateSearch=ref('')
const createdTime=(value:string|null)=>value?new Date(value).toLocaleString('zh-CN',{hour12:false}):'—'
const relevant=computed(()=>data.value.templates.filter((t:any)=>sites(t).some(c=>matchesCountry(c,templateCountry.value))&&t.name.toLowerCase().includes(templateSearch.value.trim().toLowerCase())))
const bindings=(t:any)=>data.value.bindings.filter((b:any)=>b.template_id===t.id&&(b.active||!b.runtime.rolled_back))
const weekdayNames=['周一','周二','周三','周四','周五','周六','周日']
let timer:ReturnType<typeof setTimeout>|undefined,disposed=false
async function mutate(path:string,method:string,body?:any){const r=await fetch('/api/advertising'+path,{method,headers:{'Content-Type':'application/json','X-ERP-Client':'web'},body:body===undefined?undefined:JSON.stringify(body)});const d=await r.json();if(!r.ok)throw new Error(typeof d.detail==='string'?d.detail:Array.isArray(d.detail)?d.detail.map((v:any)=>v.msg).join('；'):'操作失败');return d}
async function load(){try{const p=new URLSearchParams();if(props.context){p.set('profile_id',props.context.profileId);if(props.context.campaign)p.set('campaign_id',props.context.campaign.id);if(props.context.group)p.set('adgroup_id',props.context.group.id)}data.value=await api('/advertising/strategies?'+p)}catch(e){ElMessage.error((e as Error).message)}}
async function polling(){await load();if(!disposed)timer=setTimeout(polling,15000)}
function newWindow(){return {start:'08:00',end:'23:00',weekdays:[0,1,2,3,4,5,6],dates:[],state:'ENABLED',budget_operator:'lt',budget_amount:null,percent:0,minimum:null,maximum:null}}
function create(kind:string){readOnly.value=false;form.value={name:'',country:'',kind,enabled:true,config:{countries:[],start:null,end:null,mode:'daily',windows:kind==='inventory'?[]:[newWindow()],baseline:'original',acos_limit:20,budget_step_mode:"fixed",budget_percent:null,budget_step:1,min_stock_days:null,fixed:null,rollback:'original',rollback_value:null,rollback_state:'PAUSED',inventory_fields:['available','receiving','inbound'],threshold:10,restore_threshold:10,inventory_frequency:'hourly',inventory_time:'08:00',execution:'auto'}};dialog.value=true}
function edit(t:any,view=false){form.value=JSON.parse(JSON.stringify(t));form.value.config.budget_step_mode??="fixed";form.value.config.countries=[...sites(t)];readOnly.value=view;dialog.value=true}
function copyTemplate(t:any){
  if(!editable.value||busy.value)return
  const used=new Set(data.value.templates.map((row:any)=>row.name))
  for(let n=1;;n++){
    const suffix=n===1?'（副本）':'（副本'+n+'）'
    const name=t.name.slice(0,120-suffix.length).replace(/[\uD800-\uDBFF]$/,'')+suffix
    if(used.has(name))continue
    edit({name,kind:t.kind,country:t.country,enabled:t.enabled,config:t.config,copying:true})
    return
  }
}
async function save(){if(busy.value||readOnly.value||!editable.value)return;if(!formSites.value.length){ElMessage.warning('请选择适用站点');return}if(!form.value.name.trim()){ElMessage.warning('请输入模板名称');return}if(!validateClocks())return;if(form.value.kind==='acos_budget'){
 const cfg=form.value.config
 if(cfg.budget_step_mode==='percent'&&!cfg.budget_percent){ElMessage.warning('请填写原预算百分比');return}
 if(cfg.budget_step_mode==='percent')cfg.budget_step??=1
 if(cfg.budget_step_mode==='fixed'&&!cfg.budget_step){ElMessage.warning('请填写增加金额');return}
}if(form.value.kind==='state_budget'&&form.value.config.windows.some((w:any)=>w.budget_amount==null)){ElMessage.warning('请为每个时间段填写预算条件金额');return}busy.value=true;try{const {name,kind,enabled,config}=form.value;const country=formSites.value[0];await mutate('/strategies'+(form.value.id?'/'+form.value.id:''),form.value.id?'PUT':'POST',{name,country,kind,enabled,config});dialog.value=false;await load();ElMessage.success('模板已保存')}catch(e){ElMessage.error((e as Error).message)}finally{busy.value=false}}
async function toggle(t:any){try{await mutate('/strategies/'+t.id,'PUT',{name:t.name,country:t.country,kind:t.kind,enabled:!t.enabled,config:t.config});await load()}catch(e){ElMessage.error((e as Error).message)}}
async function remove(t:any){try{await ElMessageBox.confirm('删除模板后，已应用对象按模板回调设置处理。','删除策略');await mutate('/strategies/'+t.id,'DELETE');await load()}catch(e){if(e instanceof Error)ElMessage.error(e.message)}}
async function startApply(t:any){
  resetDraft();coverByProfile.value={};busy.value=true;applying.value=t
  applyCountries.value=[];bidSource.value='';siteQuery.value='';budgetAmount.value=null;budgetOp.value='≥'
  applyStore.value=stores.value.includes(props.store)?props.store:stores.value[0]||''
  await load();await storeChanged()
}
async function loadChoices(){
  const request=++choiceRequest
  busy.value=true;choicesLoadedAt=0;leftPage.reset();choices.value=[]
  try{
    const results=await Promise.all(profiles.value.map(async p=>{
      const [r,o]=await Promise.all([
        api('/advertising/strategy-options?'+new URLSearchParams({profile_id:p.id,template_id:applying.value.id})),
        ['bid','inventory'].includes(applying.value.kind)?api('/advertising/create/options?profile_id='+p.id):Promise.resolve({campaigns:[],groups:[]})
      ])
      const decorate=(rows:any[])=>rows.map(row=>({...row,profile_id:p.id,store:p.account}))
      return {profile:p.id,cover:r.stock_cover,rows:decorate(r.rows),campaigns:decorate(o.campaigns),groups:decorate(o.groups)}
    }))
    if(request===choiceRequest){
      coverByProfile.value={...coverByProfile.value,...Object.fromEntries(results.map(r=>[r.profile,r.cover]))}
      choicesLoadedAt=Date.now();choices.value=results.flatMap(r=>r.rows);options.value={campaigns:results.flatMap(r=>r.campaigns),groups:results.flatMap(r=>r.groups)}}
  }catch(e){if(request===choiceRequest)ElMessage.error((e as Error).message)}
  finally{if(request===choiceRequest)busy.value=false}
}
async function apply(){
  if(!hasChanges.value||busy.value)return
  busy.value=true
  try{
    const ids=new Set([...added.value,...removed.value].map(r=>r.profile_id))
    const changes=[...ids].map(profile_id=>({profile_id,entities:added.value.filter(r=>r.profile_id===profile_id).map(r=>({kind:r.kind,id:r.id})),remove_binding_ids:removed.value.filter(r=>r.profile_id===profile_id).map(r=>r.id)}))
    const owner=session.value?.id
    const job=await api('/advertising/strategies/'+applying.value.id+'/apply-job',{profiles:changes})
    if(session.value?.id!==owner)return
    queuedJob(job)
    busy.value=false
    closeApply()
  }catch(e){ElMessage.error((e as Error).message)}finally{busy.value=false}
}
async function editBaseline(row:any){
 const budget=row.field==='dailyBudget',label=budget?'基准预算':'基准竞价'
 const expected=budget?row.base_budget:row.base_bid,minimum=budget?1:0.02
 try{
  const {value}=await ElMessageBox.prompt(
   `${row.name} · ${moneyLabel(row,expected)}。保存后，下次检查将按新基准计算当前时段目标。`,
   '修改'+label,{inputValue:String(expected),confirmButtonText:'保存',cancelButtonText:'取消',
    inputValidator:v=>/^\d+(\.\d{1,2})?$/.test(v.trim())&&Number(v)>=minimum&&Number(v)<=10000||`请输入 ${minimum} 至 10000 之间的金额，最多两位小数`})
  if(Number(value)===expected)return
  await api('/advertising/strategy-bindings/'+row.id+'/baseline',{expected,value:Number(value)})
  ElMessage.success(label+'已更新')
  await load()
 }catch(e){if(e!=='cancel'&&e!=='close')ElMessage.error((e as Error).message)}
}
async function unbind(b:any){try{await ElMessageBox.confirm('取消后按模板回调设置处理此对象。','取消应用');await mutate('/strategy-bindings/'+b.id,'DELETE');await load()}catch(e){if(e instanceof Error)ElMessage.error(e.message)}}
async function approve(b:any){try{await api('/advertising/strategy-bindings/'+b.id+'/approve',{});await load();ElMessage.success('已确认本次调整')}catch(e){ElMessage.error((e as Error).message)}}
watch(()=>strategyJobs.value.filter(activeJob).map(j=>j.id),(next,prev)=>{
  if(prev.some(id=>!next.includes(id)))void load()
})
onMounted(polling);onUnmounted(()=>{disposed=true;if(timer)clearTimeout(timer)});watch(()=>props.context,load)
</script>
<template><section class="panel strategy-panel"><div class="heading"><h3>{{context?'已应用广告策略':'广告策略模板'}}</h3><el-input v-model="templateCountry" clearable placeholder="搜索国家 / 站点" aria-label="搜索模板国家" style="width:165px"/><el-input v-model="templateSearch" clearable placeholder="搜索模板名称" aria-label="搜索模板名称" style="width:240px"/><TableReset table-key="AdsStrategyPanel/templates"/><el-button @click="load">刷新</el-button><el-dropdown v-if="editable" @command="create"><el-button type="primary">添加策略 ▾</el-button><template #dropdown><el-dropdown-menu><el-dropdown-item v-for="(name,key) in names" :key="key" :command="key">{{name}}</el-dropdown-item></el-dropdown-menu></template></el-dropdown></div>
<el-table class="ads-list-table" :data="relevant" border data-width-key="AdsStrategyPanel/templates" @header-dragend="(width:number,_old:number,column:any)=>tableWidths.resize('templates',width,column)" @header-contextmenu="(column:any,event:MouseEvent)=>tableWidths.resetColumn('templates',column,event)"><el-table-column column-key="name" label="模板名称" :width="tableWidths.width('templates','name',220)"><template #default="{row}"><el-button link type="primary" @click="edit(row,true)">{{row.name}}</el-button></template></el-table-column><el-table-column column-key="kind" label="类型" :width="tableWidths.width('templates','kind',130)"><template #default="{row}">{{names[row.kind]}}</template></el-table-column><el-table-column column-key="country" label="站点" :width="tableWidths.width('templates','country',125)"><template #default="{row}">{{sites(row).join(' / ')}}</template></el-table-column><el-table-column column-key="enabled" label="状态" :width="tableWidths.width('templates','enabled',100)"><template #default="{row}"><el-tag :type="row.enabled?'success':'info'">{{row.enabled?'启用':'暂停'}}</el-tag></template></el-table-column><el-table-column column-key="bindings" label="应用对象" :width="tableWidths.width('templates','bindings',110)"><template #default="{row}"><el-button link @click="details=row">{{bindings(row).length}} 个</el-button></template></el-table-column><el-table-column column-key="owner" prop="owner" label="创建人" :width="tableWidths.width('templates','owner',130)"><template #default="{row}">{{displayUser(row.owner)||'—'}}</template></el-table-column><el-table-column column-key="created_at" label="创建时间" :width="tableWidths.width('templates','created_at',190)"><template #default="{row}"><span :title="row.created_at?'':'历史模板未记录创建时间'">{{createdTime(row.created_at)}}</span></template></el-table-column><el-table-column column-key="actions" label="操作" :width="tableWidths.width('templates','actions',404)"><template #default="{row}"><el-button link @click="edit(row,true)">查看</el-button><el-button v-if="can('advertising.logs')" link type="primary" @click="executionLog=row">执行日志</el-button><template v-if="editable"><el-button link type="primary" @click="edit(row)">修改</el-button><el-button link type="primary" @click="copyTemplate(row)">复制</el-button><el-button link type="primary" :disabled="!!applyingJob(row.id)" @click="startApply(row)">{{applyingJob(row.id)?'后台处理中':'应用'}}</el-button><el-button link @click="toggle(row)">{{row.enabled?'暂停':'启用'}}</el-button><el-button link type="danger" @click="remove(row)">删除</el-button></template></template></el-table-column></el-table>
<el-dialog v-model="dialog" :title="(readOnly?'查看':form.id?'编辑':form.copying?'复制':'新增')+names[form.kind]+'模板'" width="min(1000px,95vw)" :close-on-click-modal="false"><el-form v-if="form.config" class="strategy-form" label-width="120px" :disabled="readOnly||busy"><p v-if="form.copying" class="muted">保存后将创建独立模板，不会复制已应用的广告对象或执行记录。</p><el-form-item label="模板名称"><el-input v-model="form.name" maxlength="120"/></el-form-item><div class="two"><el-form-item label="适用站点"><el-select v-model="form.config.countries" multiple filterable placeholder="请选择适用站点" aria-label="适用站点"><el-option v-for="c in orderedCountries(countries)" :key="c" :value="c" :label="c"/></el-select></el-form-item><el-form-item label="模板状态"><el-switch v-model="form.enabled" active-text="启用" inactive-text="暂停"/></el-form-item></div><div class="two"><el-form-item label="生效日期"><el-date-picker v-model="form.config.start" value-format="YYYY-MM-DD" placeholder="不限"/></el-form-item><el-form-item label="结束日期"><el-date-picker v-model="form.config.end" value-format="YYYY-MM-DD" placeholder="不限"/></el-form-item></div>
<template v-if="form.kind!=='inventory'"><el-form-item v-if="['bid','budget'].includes(form.kind)" :label="form.kind==='budget'?'基准预算':'基准竞价'"><el-radio-group v-model="form.config.baseline"><el-radio value="original">应用时的值</el-radio><el-radio value="fixed">固定值</el-radio></el-radio-group><el-input-number v-if="form.config.baseline==='fixed'" v-model="form.config.fixed" :min="form.kind==='budget'?1:0.02" :precision="2"/><small>仅用于新应用，已有对象请在应用记录中修改基准。</small></el-form-item><el-form-item v-if="form.kind==='acos_budget'" label="整点检查">
  <div class="window-controls">
    <span>活动日预算已耗尽且近 7 日 ACOS 低于</span>
    <el-input-number v-model="form.config.acos_limit" aria-label="ACOS 阈值" :min="0.01" :max="10000" :precision="2" :controls="false" style="width:95px"/>
    <span>% 时，日预算增加</span>
    <el-select v-model="form.config.budget_step_mode" aria-label="加预算方式" style="width:160px">
      <el-option value="fixed" label="固定金额"/><el-option value="percent" label="原预算百分比"/>
    </el-select>
    <template v-if="form.config.budget_step_mode==='percent'">
      <el-input-number v-model="form.config.budget_percent" aria-label="原预算百分比" :min="0.01" :max="10000" :precision="2" :controls="false" style="width:95px"/> %
    </template>
    <template v-else>
    <el-input-number v-model="form.config.budget_step"  aria-label="每次增加金额" :min="0.01" :max="10000" :precision="2" :controls="false" style="width:95px"/>
    <span>按账户币种</span></template>
  </div>
</el-form-item>
<el-form-item v-if="form.kind==='acos_budget'" label="预计可售天数">
  <el-select v-model="form.config.min_stock_days" aria-label="预计可售天数" clearable placeholder="不限" style="width:165px" :value-on-clear="null">
    <el-option v-for="n in [7,14,30]" :key="n" :value="n" :label="'不小于 '+n+' 天'"/>
  </el-select>
  <div class="apply-note">按启用商品的近 7 个完整自然日销量加权。每次加预算前，按最新同步的 FBA 可售库存重算。零销量商品不计权重。全部零销量且有库存时按 1000 天计，全部售罄为 0 天。设置门槛后，数据不全或库存超过 24 小时未同步时跳过加额，不影响还原。</div>
</el-form-item>
<el-form-item label="分时设置"><el-radio-group v-model="form.config.mode"><el-radio value="daily">按天</el-radio><el-radio value="weekly">按周</el-radio><el-radio value="calendar">日历模式</el-radio></el-radio-group><span class="muted">按{{formTimeName}}执行，自动适应夏令时{{form.config.mode==='daily'?'；按天可选整点或半点':''}}</span></el-form-item><el-form-item label="北京时间换算"><el-date-picker v-model="conversionDay" value-format="YYYY-MM-DD" :clearable="false" aria-label="换算参考日期"/><span class="muted">仅作时间换算参考；夏令时变化后自动按站点时间执行。日历模式按所选日期的首日预览。</span></el-form-item><el-form-item label="时间段" class="schedule-field"><div class="schedule-list"><div v-for="(w,i) in form.config.windows" :key="i" class="window"><el-select v-if="form.config.mode==='weekly'" v-model="w.weekdays" multiple placeholder="星期" style="width:200px"><el-option v-for="(n,d) in weekdayNames" :key="d" :value="d" :label="n"/></el-select><el-date-picker v-if="form.config.mode==='calendar'" v-model="w.dates" type="dates" value-format="YYYY-MM-DD" placeholder="选择日期"/><div class="window-controls"><AdsScheduleClock v-model="w.start" :half-hourly="form.config.mode==='daily'" label="开始时间"/>至<span v-if="overnight(w)" class="next-day">次日</span><AdsScheduleClock v-model="w.end" end :half-hourly="form.config.mode==='daily'" label="结束时间"/><el-select v-if="['state','state_budget'].includes(form.kind)" v-model="w.state" style="width:78px"><el-option label="启用" value="ENABLED"/><el-option label="暂停" value="PAUSED"/></el-select><template v-else-if="form.kind!=='acos_budget'"><span>调整</span><el-input-number v-model="w.percent" :min="-99" :max="900" :precision="1" style="width:120px"/>%<el-tooltip content="正数提高，负数降低，始终相对基准值计算"><span class="muted">ⓘ</span></el-tooltip><el-input-number v-model="w.minimum" :min="0.01" :precision="2" placeholder="下限" style="width:125px"/><el-input-number v-model="w.maximum" :min="0.01" :precision="2" placeholder="上限" style="width:125px"/></template><template v-if="form.kind==='state_budget'"><span>仅当每日预算</span><el-select v-model="w.budget_operator" aria-label="预算比较方式" style="width:116px"><el-option label="小于 ＜" value="lt"/><el-option label="小于等于 ≤" value="le"/><el-option v-if="w.budget_operator==='eq'" label="等于 ＝" value="eq"/><el-option label="大于等于 ≥" value="ge"/><el-option label="大于 ＞" value="gt"/></el-select><el-input-number v-model="w.budget_amount" aria-label="预算条件金额" :min="0" :max="1000000" :precision="2" placeholder="金额" controls-position="right" style="width:124px"/><span class="muted">按广告账户币种</span></template><el-button link type="danger" @click="form.config.windows.splice(i,1)">移除</el-button></div><div class="beijing-preview" v-for="site in siteTimes" :key="site.code">{{site.code}} · {{windowBeijing(w,site.zone)}}</div></div><el-button @click="form.config.windows.push(newWindow())">＋ 添加时间段</el-button><p v-if="form.kind==='acos_budget'" class="muted">
按站点当地时间，在时段开始和之后每个整点检查。ACOS 按不含今天的前 7 个完整自然日总花费 ÷ 总广告销售额计算。仅当亚马逊确认该活动的日预算已耗尽且 ACOS 低于 {{form.config.acos_limit}}% 时，在最新日预算上增加{{form.config.budget_step_mode==='percent'?'本时段首次加额前预算的 '+form.config.budget_percent+'%（不复利，四舍五入到分）':form.config.budget_step+' 个账户货币单位'}}。每次达标可累加，数据不全或总销售额为零时跳过。结束时间不加预算，跨天时段按开始日归属。
</p><p v-else class="muted">{{form.kind==='state_budget'?'按当前设置的每日预算判断；时段和预算条件同时满足才执行启用/暂停。条件不满足或时段外均保持现状，不修改预算金额。':form.kind==='state'?'例如 08:00 至 23:00 启用：每天 08:00 开启，23:00 暂停；未设置的时段暂停。':'未设置的时段恢复基准值。'}}{{form.kind==='budget'?'分时预算作用于广告活动。':form.kind==='bid'?'分时竞价调整关键词、自动投放和商品投放的竞价。':''}}结束时间早于开始时间表示次日结束；按周或日历模式归属开始日，最后生效日的跨天时段执行至次日结束。</p></div></el-form-item></template>
<template v-else><el-form-item label="库存口径"><el-checkbox-group v-model="form.config.inventory_fields"><el-checkbox value="available">FBA可售</el-checkbox><el-checkbox value="receiving">接收中</el-checkbox><el-checkbox value="inbound">入库中</el-checkbox></el-checkbox-group></el-form-item><el-form-item label="暂停条件">库存小于 <el-input-number v-model="form.config.threshold" :min="0" :precision="0"/> 时暂停广告商品</el-form-item><el-form-item label="恢复条件">库存达到 <el-input-number v-model="form.config.restore_threshold" :min="form.config.threshold" :precision="0"/> 时启用广告商品</el-form-item><el-form-item label="执行时间"><el-radio-group v-model="form.config.inventory_frequency"><el-radio value="hourly">商品库存发生变化时（每小时检查）</el-radio><el-radio value="daily">每日定时</el-radio></el-radio-group><template v-if="form.config.inventory_frequency==='daily'"><AdsScheduleClock v-model="form.config.inventory_time" half-hourly label="执行时间"/><span v-for="site in siteTimes" :key="site.code" class="muted">{{site.code}} · {{site.name}}，按 {{conversionDay}} 换算，北京时间 {{beijingClock(conversionDay,form.config.inventory_time,site.zone)}}</span></template></el-form-item><el-form-item label="执行方式"><el-radio-group v-model="form.config.execution"><el-radio value="auto">自动执行</el-radio><el-radio value="manual">人工确认后执行</el-radio></el-radio-group></el-form-item></template>
<el-form-item v-if="form.kind==='acos_budget'" label="预算还原">
  时段结束、暂停或取消应用时，从最新日预算扣回本时段实际累计加额，最低保留 1。中途手动修改预算不重置累计加额。
</el-form-item><el-form-item v-else label="失效回调"><el-select v-model="form.config.rollback" style="width:220px"><el-option label="恢复应用前的值" value="original"/><el-option label="固定值" value="fixed"/><el-option v-if="['budget','bid'].includes(form.kind)" label="基准值乘以" value="multiple"/><el-option label="不回调" value="none"/></el-select><template v-if="['fixed','multiple'].includes(form.config.rollback)"><el-select v-if="['state','state_budget','inventory'].includes(form.kind)" v-model="form.config.rollback_state" style="width:120px"><el-option label="暂停" value="PAUSED"/><el-option label="启用" value="ENABLED"/></el-select><el-input-number v-else v-model="form.config.rollback_value" :precision="2" :min="0.01"/></template></el-form-item><el-form-item v-if="form.kind!=='acos_budget'" class="rollback-note"><p class="muted">到期、暂停模板、取消应用或删除模板时执行回调。应用对象在“应用”中选择。</p></el-form-item></el-form><template #footer><el-button @click="dialog=false">关闭</el-button><el-button v-if="!readOnly" type="primary" :loading="busy" @click="save">保存</el-button></template></el-dialog>
<el-dialog :model-value="!!applying" title="应用策略" width="min(1480px,96vw)" @close="closeApply" :close-on-click-modal="false" :close-on-press-escape="!busy" :show-close="!busy">
<template v-if="applying">
<p>{{applying.name}} · {{sites(applying).join(' / ')}} · {{names[applying.kind]}}</p>
<div class="apply-filters">
<el-select v-model="applyStore" placeholder="店铺" :disabled="busy" @change="storeChanged"><el-option v-for="s in stores" :key="s" :value="s" :label="s"/></el-select>
<el-select v-model="applyCountries" multiple collapse-tags collapse-tags-tooltip :reserve-keyword="false" filterable clearable :filter-method="filterSites" @visible-change="filterSites('')" :placeholder="sites(applying).length===1?sites(applying)[0]+' · '+(countryNames[sites(applying)[0]]||'站点'):'全部国家'" aria-label="搜索应用国家" style="width:215px">
<el-option v-for="code in siteOptions" :key="code" :value="code" :label="[code,countryNames[code]].filter(Boolean).join(' · ')"/>
</el-select>
<el-select v-if="applying.kind==='bid'" v-model="bidSource" aria-label="竞价来源" clearable placeholder="全部竞价" style="width:155px">
  <el-option value="own" label="仅独立竞价"/><el-option value="missing" label="无独立竞价"/>
</el-select>
<div class="budget-filter">
<span>广告活动日预算</span>
<el-select v-model="budgetOp" aria-label="预算比较符" style="width:80px"><el-option v-for="op in Object.keys(comparisons)" :key="op" :label="op" :value="op"/></el-select>
<el-input-number v-model="budgetAmount" :controls="false" :min="0" :precision="2" placeholder="不限金额" aria-label="筛选预算金额" style="width:130px"/>
<el-button link type="primary" @click="budgetAmount=null;applyCountries=[];bidSource='';siteQuery=''">清空筛选</el-button>
</div>
</div>
<div v-if="sites(applying).length>1" class="apply-note">预算按各站点账户币种比较，不换算汇率。筛选仅影响显示，确认时保存所有站点的待处理变更。</div>
<p v-if="applying.kind==='bid'" class="apply-note">无独立竞价时取广告组默认价作为原始值。调价只写入选中的投放，恢复原始金额后可能不再跟随广告组默认价。</p>
<div class="apply-panes">
<section class="apply-pane available-pane" aria-label="待应用对象">
<h4>查询并添加 <span>{{filtered.length}} 个待选对象</span></h4>
<div class="apply-search">
  <el-input v-model="campaignQuery" placeholder="广告活动关键词" aria-label="广告活动关键词" clearable :disabled="!profiles.length||busy" @keyup.enter="queryChoices"/>
  <template v-if="['bid','inventory'].includes(applying.kind)">
    <el-select v-model="applyGroup" clearable filterable placeholder="全部广告组" :disabled="!profiles.length||busy">
      <el-option v-for="g in groups" :key="groupKey(g)" :value="groupKey(g)" :label="rowSite(g)+' · '+g.name"/>
    </el-select>
    <el-input v-model="q" placeholder="名称 / ASIN / SKU / 投放ID" clearable @keyup.enter="queryChoices"/>
  </template>
  <el-button type="primary" :disabled="!profiles.length" :loading="busy" @click="queryChoices">查询</el-button>
</div>
<el-table :ref="(el:any)=>{leftPage.table=el}" :row-key="entityKey" :data="leftPage.rows" height="360" v-loading="busy" empty-text="暂无待应用对象，请调整查询条件">
<el-table-column width="45">
  <template #header><el-checkbox aria-label="全选本页" :disabled="busy||!leftPage.rows.length"
    :model-value="!!leftPage.count&&leftPage.count===leftPage.rows.length" :indeterminate="leftPage.count>0&&leftPage.count<leftPage.rows.length"
    @change="(v:unknown)=>leftPage.toggle(leftPage.rows,v===true)"/></template>
  <template #default="{row}"><el-checkbox :aria-label="row.name" :disabled="busy" :model-value="leftPage.keys.has(entityKey(row))"
    @change="(v:unknown)=>leftPage.toggle([row],v===true)"/></template>
</el-table-column>
<el-table-column label="对象"><template #default="{row}"><small class="site-code">{{rowSite(row)}}</small> {{row.name}}<small class="muted"> {{row.asin}} {{row.sku}}</small></template></el-table-column>
<el-table-column v-if="['bid','inventory'].includes(applying.kind)" prop="campaign_name" label="广告活动"/>
<el-table-column v-if="applying.kind==='bid'" label="当前竞价" width="108" align="right">
  <template #default="{row}">{{moneyLabel(row,row.current_bid)}}<div v-if="row.bid_inherited||row.current_bid==null" class="muted">{{row.bid_inherited?'广告组默认':'竞价待核对'}}</div></template>
</el-table-column>
<el-table-column v-else label="每日预算" width="112" align="right" show-overflow-tooltip><template #default="{row}">{{moneyLabel(row,row.daily_budget)}}</template></el-table-column>
<el-table-column v-if="applying.kind==='acos_budget'" label="预计可售天数" width="125" align="right">
  <template #default="{row}">
    <el-tooltip placement="top" :show-after="150">
      <template #content><div style="white-space:pre-line;max-height:280px;overflow:auto;max-width:480px">{{coverTip(row)}}</div></template>
      <span :class="{'stock-low':applying.config.min_stock_days && (coverFor(row)?.days??-1)<applying.config.min_stock_days}">{{daysLabel(coverFor(row)?.days)}}</span>
    </el-tooltip>
  </template>
</el-table-column>
</el-table>
<el-pagination v-if="filtered.length>25" v-model:current-page="leftPage.page" v-model:page-size="leftPage.size"
  size="small" :page-sizes="[25,50,100]" :pager-count="5" layout="sizes,prev,pager,next" :total="filtered.length"/>
<div class="pane-actions"><span class="apply-note">已选择 {{selected.length}} 个对象</span>
  <el-button link type="primary" :disabled="busy||!filtered.length" @click="selected=filtered.slice()">全选筛选结果（{{filtered.length}}）</el-button>
  <el-button v-if="remaining&&filtered.length>remaining" link type="primary" :disabled="busy" @click="selected=filtered.slice(0,remaining)">选前 {{remaining}} 个</el-button>
  <el-button v-if="selected.length" link :disabled="busy" @click="selected=[]">取消选择</el-button>
  <el-button type="primary" :disabled="!selected.length||busy" @click="addSelected">添加到右侧 →</el-button></div>
</section>
<section class="apply-pane applied-pane" aria-label="已应用对象">
<h4>应用对象 <span>{{filteredRight.length}} / {{rightRows.length}} 个对象</span></h4>
<div class="apply-search"><el-input v-model="rightQuery" :placeholder="['state','state_budget','budget','acos_budget'].includes(applying.kind)?'查询已添加的广告活动':'查询右侧：名称 / 广告活动 / ASIN / SKU'" aria-label="右侧对象关键词" clearable :disabled="busy" @keyup.enter="queryRight"/><el-button :disabled="busy" @click="queryRight">查询</el-button></div>
<p class="apply-note">新增和移除暂未生效，点击“确认应用”后保存核对通过的对象，异常明细见右上角「任务」。</p>
<el-table :ref="(el:any)=>{rightPage.table=el}" :row-key="entityKey" :data="rightPage.rows" height="360" empty-text="暂无应用对象">
<el-table-column width="45">
  <template #header><el-checkbox aria-label="全选本页" :disabled="busy||!rightPage.rows.length"
    :model-value="!!rightPage.count&&rightPage.count===rightPage.rows.length" :indeterminate="rightPage.count>0&&rightPage.count<rightPage.rows.length"
    @change="(v:unknown)=>rightPage.toggle(rightPage.rows,v===true)"/></template>
  <template #default="{row}"><el-checkbox :aria-label="row.name" :disabled="busy" :model-value="rightPage.keys.has(entityKey(row))"
    @change="(v:unknown)=>rightPage.toggle([row],v===true)"/></template>
</el-table-column>
<el-table-column :label="['state','state_budget','budget','acos_budget'].includes(applying.kind)?'广告活动':'对象'"><template #default="{row}">{{row.name}}<div class="muted">{{row.store}} · {{rowSite(row)}}</div></template></el-table-column>
<el-table-column v-if="['bid','inventory'].includes(applying.kind)" prop="campaign_name" label="广告活动"/>
<el-table-column v-if="applying.kind==='bid'" label="当前竞价" width="108" align="right">
  <template #default="{row}">{{moneyLabel(row,row.current_bid)}}<div v-if="row.bid_inherited||row.current_bid==null" class="muted">{{row.bid_inherited?'广告组默认':'竞价待核对'}}</div></template>
</el-table-column>
<el-table-column v-else label="每日预算" width="112" align="right" show-overflow-tooltip><template #default="{row}">{{moneyLabel(row,row.daily_budget)}}</template></el-table-column>
<el-table-column v-if="applying.kind==='acos_budget'" label="预计可售天数" width="125" align="right">
  <template #default="{row}">
    <el-tooltip placement="top" :show-after="150">
      <template #content><div style="white-space:pre-line;max-height:280px;overflow:auto;max-width:480px">{{coverTip(row)}}</div></template>
      <span :class="{'stock-low':applying.config.min_stock_days && (coverFor(row)?.days??-1)<applying.config.min_stock_days}">{{daysLabel(coverFor(row)?.days)}}</span>
    </el-tooltip>
  </template>
</el-table-column>
<el-table-column label="应用状态" width="90"><template #default="{row}"><el-tag :type="row.pending?'warning':'success'">{{row.pending?'待添加':'已应用'}}</el-tag></template></el-table-column>
<el-table-column label="操作" width="75"><template #default="{row}"><el-button link type="danger" :disabled="busy" @click="removeSelected([row])">移除</el-button></template></el-table-column>
</el-table>
<el-pagination v-if="filteredRight.length>25" v-model:current-page="rightPage.page" v-model:page-size="rightPage.size"
  size="small" :page-sizes="[25,50,100]" :pager-count="5" layout="sizes,prev,pager,next" :total="filteredRight.length"/>
<div class="pane-actions"><span class="apply-note">已选择 {{rightSelected.length}} 个对象</span>
  <el-button link type="primary" :disabled="busy||!filteredRight.length" @click="rightSelected=filteredRight.slice()">全选筛选结果（{{filteredRight.length}}）</el-button>
  <el-button v-if="remaining&&filteredRight.length>remaining" link type="primary" :disabled="busy" @click="rightSelected=filteredRight.slice(0,remaining)">选前 {{remaining}} 个</el-button>
  <el-button v-if="rightSelected.length" link :disabled="busy" @click="rightSelected=[]">取消选择</el-button>
  <el-button type="danger" plain :disabled="!rightSelected.length||busy" @click="removeSelected(rightSelected)">批量移除</el-button></div>
</section>
</div>
</template>
<template #footer><span class="apply-note pending-note">待新增 {{added.length}} 个，待移除 {{removed.length}} 个。<strong v-if="changeCount>applyLimit" style="color:var(--el-color-danger)">单次最多 {{applyLimit}} 个，请减少 {{changeCount-applyLimit}} 个变更。</strong><template v-else>单次最多 {{applyLimit}} 个，移除后按模板回调设置处理。</template></span><el-button :disabled="busy" @click="closeApply">取消</el-button><el-button type="primary" :disabled="!hasChanges" :loading="busy" @click="apply">确认应用</el-button></template>
</el-dialog>
<el-dialog :model-value="!!details" :title="details?.name+' · 应用记录'"  :width="['budget','bid','acos_budget'].includes(details?.kind)?'min(1380px,96vw)':'min(1100px,95vw)'" @close="details=null">
<p v-if="['budget','bid'].includes(details?.kind)" class="apply-note">目标按站点当地时间计算。广告页调价仅影响当前时段，下一时段仍按这里的基准执行。当前策略值为上次策略记录，可能与实际值不同。</p>
<el-table v-if="details" :data="bindings(details)"><el-table-column prop="name" label="对象" min-width="190"/><el-table-column label="状态" width="100"><template #default="{row}">{{states[row.runtime.status]||row.runtime.status}}</template></el-table-column>
<el-table-column v-if="['budget','bid'].includes(details.kind)" :label="details.kind==='budget'?'基准预算':'基准竞价'" width="164" align="right">
  <template #default="{row}">
    {{moneyLabel(row,row.base_budget??row.base_bid)}}
    <el-button v-if="row.active&&can('advertising','operate')" link type="primary"
     :disabled="['unknown','sending'].includes(row.runtime.status)||!Number.isFinite(row.base_budget??row.base_bid)"
     @click="editBaseline(row)">修改</el-button>
  </template>
</el-table-column>
<el-table-column v-if="details.kind==='acos_budget'" label="近 7 日 ACOS" width="130" align="right">
  <template #default="{row}">{{row.runtime.acos_value==null?'—':row.runtime.acos_value.toFixed(2)+'%'}}</template>
</el-table-column>
<el-table-column v-if="details.kind==='acos_budget' && details.config.min_stock_days" label="上次检查可售天数" width="155" align="right">
  <template #default="{row}">{{row.runtime.stock_days==null?'—':daysLabel(row.runtime.stock_days)}}</template>
</el-table-column>
<el-table-column v-if="details.kind==='acos_budget'" label="待扣回加额" width="125" align="right">
  <template #default="{row}">{{moneyLabel(row,row.runtime.acos_added||0)}}</template>
</el-table-column>
<el-table-column label="当前策略值" width="125" :align="['budget','bid','acos_budget'].includes(details.kind)?'right':'left'">
  <template #default="{row}">{{['budget','bid','acos_budget'].includes(details.kind)?moneyLabel(row,row.runtime.last_value):row.runtime.last_value}}</template>
</el-table-column>
<el-table-column v-if="details.kind==='bid'" label="目标竞价" width="125" align="right"><template #default="{row}">{{moneyLabel(row,row.target_bid)}}</template></el-table-column>
<el-table-column v-if="details.kind==='budget'" label="目标预算"  width="160" align="right">
  <template #default="{row}">
    <strong v-if="row.target_budget!=null">{{moneyLabel(row,row.target_budget)}}</strong>
    <span v-else-if="!row.budget_note">—</span>
    <div v-if="row.budget_note" class="muted">{{row.budget_note}}</div>
  </template>
</el-table-column>
<el-table-column label="执行结果" min-width="250"><template #default="{row}">{{row.runtime.message||'等待执行'}}</template></el-table-column><el-table-column label="最近检查（北京时间）" width="190"><template #default="{row}">{{executionTime(row.updated_at,'Asia/Shanghai')}}</template></el-table-column><el-table-column v-if="can('advertising','operate')" label="操作" width="150"><template #default="{row}"><el-button v-if="row.runtime.status==='pending'" link type="primary" @click="approve(row)">确认调整</el-button><el-button v-if="row.active" link @click="unbind(row)">取消应用</el-button></template></el-table-column></el-table></el-dialog>
<AdsStrategyLog v-if="executionLog" :template="executionLog" :context="context" @close="executionLog=null"/>
</section></template>
<style scoped>.strategy-panel{padding:18px 22px;box-sizing:border-box}.heading{flex-wrap:wrap}.heading{display:flex;gap:12px;align-items:center;margin-bottom:15px}.heading h3{margin-right:auto}.two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);column-gap:24px}.window{display:flex;align-items:center;gap:8px 5px;flex-wrap:wrap;margin-bottom:12px;padding:12px;background:#f6f9f7}.site-code{font-weight:600;color:var(--el-color-primary)}.budget-filter{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.apply-filters{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:12px 0}.apply-filters .el-select{width:220px}.apply-panes{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:18px}.apply-pane{min-width:0;border:1px solid #dfe8e3;border-radius:8px;padding:16px}.apply-pane h4{display:flex;justify-content:space-between;gap:12px;margin:0 0 14px;font-size:16px}.apply-pane h4 span{font-size:13px;font-weight:normal;color:#64786e}.apply-search{display:flex;gap:10px;margin-bottom:10px}
.apply-search>.el-input,.apply-search>.el-select{flex:1 1 0;min-width:0;width:0}
.available-pane .apply-search>.el-select{flex-grow:1.2}
.apply-search>.el-button{flex:none}
@media(max-width:1150px){.apply-panes{grid-template-columns:minmax(0,1fr)}}
@media(max-width:600px){.available-pane .apply-search{display:grid;grid-template-columns:1fr 1fr}.available-pane .apply-search>*{width:100%}}
.stock-low{color:var(--el-color-danger)}.apply-pane .el-pagination{margin-top:10px;justify-content:center;overflow-x:auto}.pane-actions .el-button{margin-left:0}.pane-actions{display:flex;flex-wrap:wrap;justify-content:space-between;gap:10px;align-items:center;margin-top:12px}.pending-note{margin-right:16px}.apply-note{font-size:13px;color:#64786e;line-height:1.6}.applied-pane{background:#f8fbf9}.muted{color:#84968d;font-size:12px;margin-left:8px}.strategy-panel :deep(.el-form-item__content){gap:10px}.strategy-form{max-height:70vh;overflow-y:auto;padding:4px 8px 0 0}.strategy-form :deep(.el-form-item){margin-bottom:20px}.strategy-form :deep(.el-form-item__label){padding-right:16px}.strategy-form :deep(.two .el-form-item__content){min-width:0}.strategy-form :deep(.two .el-select),.strategy-form :deep(.two .el-date-editor){width:100%;min-width:0}.schedule-list{width:100%;min-width:0}.schedule-list .window{margin-bottom:12px;padding:12px;border:1px solid #e4ede8;border-radius:6px}.schedule-list .muted,.rollback-note .muted{margin:8px 0 0;line-height:1.6}.strategy-form :deep(.schedule-field>.el-form-item__content){display:block}.strategy-form :deep(.el-radio-group){gap:4px 18px}.strategy-form :deep(.el-radio){margin-right:0}.strategy-form .rollback-note{margin-top:-12px;margin-bottom:0}@media(max-width:700px){.two{grid-template-columns:minmax(0,1fr)}.strategy-form :deep(.el-form-item__label){width:92px!important}.strategy-form :deep(.rollback-note .el-form-item__content){margin-left:92px!important}} </style>

<style scoped>
.window-controls{display:flex;align-items:center;flex-wrap:wrap;gap:6px 5px;max-width:100%}
.window-controls :deep(.el-select__wrapper){padding-inline:8px;gap:4px}
.schedule-list .window-controls .muted{margin:0}
.next-day{color:#247763;font-weight:600}.beijing-preview{flex-basis:100%;font-size:12px;line-height:1.7;color:#677e73}</style>
