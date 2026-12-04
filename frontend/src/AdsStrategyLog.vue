<script setup lang="ts">
import {ref,onMounted,onUnmounted} from 'vue'
import {Refresh} from '@element-plus/icons-vue'
import {api} from './session'
import {executionTime,strategyTimeName} from './adsStrategyTime'
const props=defineProps<{template:any,context?:any}>(),emit=defineEmits<{close:[]}>()
const rows=ref<any[]>([]),page=ref(1),total=ref(0),busy=ref(false),error=ref(''),status=ref('')
const statuses:Record<string,string>={sending:'提交中／待核对',succeeded:'成功',failed:'失败',unknown:'结果待核对'}
const actions:Record<string,string>={apply:'策略调整',rollback:'失效回调',check:'执行检查',reconcile:'结果核对'}
const fields:Record<string,string>={state:'开关状态',bid:'竞价',dailyBudget:'每日预算'}
const kinds:Record<string,string>={campaign:'广告活动',keyword:'关键词',target:'商品投放',ad:'广告商品'}
let generation=0
function time(log:any){return executionTime(log.created_at,log.timezone||'UTC')}
function value(v:any){if(v==null)return '—';return ({ENABLED:'启用',PAUSED:'暂停',ARCHIVED:'归档'} as Record<string,string>)[String(v)]||String(v)}
async function load(){
 const id=++generation;busy.value=true;error.value='';rows.value=[]
 try{
  const query=new URLSearchParams({page:String(page.value),page_size:'20',status:status.value})
  if(props.context){query.set('profile_id',props.context.profileId);if(props.context.campaign)query.set('campaign_id',props.context.campaign.id);if(props.context.group)query.set('adgroup_id',props.context.group.id)}
  const result=await api('/advertising/strategies/'+props.template.id+'/logs?'+query)
  if(id===generation){rows.value=result.rows;total.value=result.total}
 }catch(e){if(id===generation){error.value=(e as Error).message;total.value=0}}
 finally{if(id===generation)busy.value=false}
}
function filterChanged(){page.value=1;void load()}
onMounted(load);onUnmounted(()=>{generation++})
</script>
<template><el-dialog :model-value="true" :title="'执行日志 · '+template.name" width="min(1250px,96vw)" @close="emit('close')">
<p class="log-note">执行时间同时显示站点当地时间和北京时间；当地时间按执行日期自动换算夏令时。记录实际调整、回调、结果核对及执行异常；无变化的定时检查不重复记录。</p>
<div class="log-toolbar"><el-select v-model="status" aria-label="执行结果筛选" placeholder="全部结果" clearable @change="filterChanged"><el-option label="全部结果" value=""/><el-option v-for="(label,key) in statuses" :key="key" :label="label" :value="key"/></el-select><el-button :icon="Refresh" :loading="busy" @click="load">刷新</el-button></div>
<el-alert v-if="error" :title="error" type="error" :closable="false"/>
<el-table class="ads-list-table" :data="rows" v-loading="busy" border max-height="520" empty-text="暂无执行日志">
<el-table-column label="执行时间（站点当地）" width="190"><template #default="{row}">{{time(row)}}<small>{{strategyTimeName(row.country,row.timezone)}}</small></template></el-table-column><el-table-column label="北京时间" width="190"><template #default="{row}">{{executionTime(row.created_at,'Asia/Shanghai')}}</template></el-table-column>
<el-table-column label="店铺 / 站点" width="130"><template #default="{row}">{{row.store}} / {{row.country}}</template></el-table-column>
<el-table-column label="执行对象" min-width="180"><template #default="{row}">{{row.name}}<small>{{kinds[row.kind]||row.kind}}</small></template></el-table-column>
<el-table-column label="操作" width="100"><template #default="{row}">{{actions[row.action]||row.action}}</template></el-table-column>
<el-table-column label="调整内容" min-width="160"><template #default="{row}"><div v-for="(v,k) in row.changes" :key="k">{{fields[k]||k}}：{{value(row.before[k])}} → {{value(v)}}</div><span v-if="!Object.keys(row.changes).length">未提交调整</span></template></el-table-column>
<el-table-column label="执行结果" width="125"><template #default="{row}"><el-tag :type="row.status==='succeeded'?'success':row.status==='failed'?'danger':'warning'">{{statuses[row.status]||row.status}}</el-tag></template></el-table-column>
<el-table-column label="结果说明" min-width="230"><template #default="{row}">{{row.error||(row.status==='succeeded'?'调整成功':row.status==='sending'?'已提交，等待结果':'请核对执行结果')}}</template></el-table-column>
</el-table>
<template #footer><div class="log-footer"><el-pagination v-model:current-page="page" :page-size="20" :total="total" layout="total,prev,pager,next" @current-change="load"/><el-button @click="emit('close')">关闭</el-button></div></template>
</el-dialog></template>
<style scoped>.log-note{color:#7f9187;font-size:13px;line-height:1.7}.log-toolbar{display:flex;gap:12px;margin:14px 0}.log-toolbar .el-select{width:180px}.log-footer{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}small{display:block;color:#8b9a91;font-size:12px;margin-top:4px}</style>
