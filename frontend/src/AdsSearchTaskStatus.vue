<script setup lang="ts">
import {computed,ref,onMounted,onUnmounted,watch} from 'vue'
import {api,can,session} from './session'
import {searchJobs,restoreSearchJobs,checkSearchJobs,dismissSearchJob,searchJobSummary,recentSearchJobs,clearSearchJobHistory,unresolvedSearchJob} from './adsSearchJobs'
import {financeTasks,financeTaskError,checkFinanceTasks,clearFinanceTasks,clearFinanceTask,retryFinanceTask,resetFinanceTasks} from './financeTasks'
import {strategyJobs,strategyError,activeJob,applyingJob,checkStrategyJobs,clearStrategyJobs,resetStrategyJobs,retryStrategyJob} from './strategyJobs'
const bidDetails=ref(''),bidRows=ref<string[]>([]),bidError=ref('')
async function showMissing(id:string){
  const owner=session.value?.id
  bidDetails.value=bidDetails.value===id?'':id
  bidRows.value=[];bidError.value=''
  if(!bidDetails.value)return
  try{
    const result=await api('/advertising/strategy-apply-jobs/'+id+'/missing-bids')
    if(owner===session.value?.id&&bidDetails.value===id){
      bidRows.value=result.rows
      if(!result.rows.length)bidError.value='当前同步数据中未找到缺少独立竞价的投放'
    }
  }catch(e){if(bidDetails.value===id)bidError.value=(e as Error).message}
}
watch(()=>session.value?.id,()=>{bidDetails.value='';bidRows.value=[]})
const refreshTasks=()=>Promise.all([checkStrategyJobs(),checkSearchJobs(),checkFinanceTasks()])
async function clearTasks(){await clearStrategyJobs();await clearFinanceTasks();clearSearchJobHistory()}
const showAll=ref(false)
const orderedJobs=computed(()=>recentSearchJobs(searchJobs.value))
const visibleJobs=computed(()=>showAll.value?orderedJobs.value:orderedJobs.value.slice(0,10))
const canClear=computed(()=>strategyJobs.value.some(j=>!activeJob(j))||searchJobs.value.some(j=>!unresolvedSearchJob(j))||(can('finance.summary','operate')&&financeTasks.value.some(j=>['succeeded','failed'].includes(j.status))))
function operationTime(stamp?:string){return stamp&&Number.isFinite(Date.parse(stamp))?new Date(stamp).toLocaleString('zh-CN',{hour12:false}):'历史记录，时间未取得'}
const pending=computed(()=>strategyJobs.value.filter(activeJob).length+searchJobs.value.filter(j=>['queued','sending','unconfirmed'].includes(j.status)).length+financeTasks.value.filter(j=>['queued','running'].includes(j.status)).length)
const names:Record<string,string>={sending:'后台处理中',unconfirmed:'受理结果待核对',succeeded:'已完成',failed:'未全部完成',unknown:'结果待核对',queued:'排队中',ready:'待处理',exists:'已存在，跳过'}
const matches:Record<string,string>={EXACT:'精准',PHRASE:'词组',BROAD:'广泛',NEGATIVE_EXACT:'否定精准',NEGATIVE_PHRASE:'否定词组',ASIN:'否定商品'}
let timer:ReturnType<typeof setInterval>|undefined
watch(()=>session.value?.id,()=>{showAll.value=false;resetStrategyJobs();restoreSearchJobs();resetFinanceTasks();void refreshTasks()},{immediate:true})
onMounted(()=>{timer=setInterval(()=>void refreshTasks(),3000)})
onUnmounted(()=>clearInterval(timer))
</script>
<template><el-popover trigger="click" @show="showAll=false" placement="bottom-end" :width="520">
<template #reference><el-button class="keyword-task-button" text aria-label="查看后台任务">任务<span v-if="pending"> · {{pending}}</span></el-button></template>
<div class="keyword-task-head"><b>任务</b><div><el-button link @click="refreshTasks">刷新结果</el-button><el-button link :disabled="!canClear" @click="clearTasks" title="清空已结束任务提示，正在处理和待核对的任务保留">一键清空</el-button></div></div>
<p class="keyword-task-note">财务报表与广告任务集中显示。清空保留正在处理和待核对的任务，已结束财务报表及文件将被删除。</p>
<el-empty v-if="!strategyJobs.length&&!searchJobs.length&&!financeTasks.length" description="暂无任务" :image-size="55"/>
<el-alert v-if="financeTaskError" :title="financeTaskError" type="error" :closable="false"/>
<el-alert v-if="strategyError" :title="strategyError" type="error" :closable="false"/>
<div class="keyword-tasks">
<article v-for="job in strategyJobs" :key="'strategy-'+job.id">
  <div class="keyword-task-head">
    <strong>应用广告策略 · {{job.name}}</strong>
    <el-tag :type="job.status==='failed'?'danger':job.status==='partial'?'warning':job.status==='succeeded'?'success':'info'">{{({queued:'排队中',running:job.checked===job.total?'保存中':'核对中',succeeded:'已保存',partial:'部分成功',failed:'未保存'})[job.status]}}</el-tag>
  </div>
  <p class="keyword-task-time">{{operationTime(job.created_at)}} · {{job.status==='succeeded'?'已保存':'已核对'}} {{job.checked}} / {{job.total}} 个对象</p>
  <el-progress :percentage="activeJob(job)?Math.min(99,Math.floor(100*job.checked/job.total)):Math.floor(100*job.checked/job.total)" :status="job.status==='failed'?'exception':job.status==='partial'?'warning':job.status==='succeeded'?'success':undefined"/>
  <p v-if="job.error">{{job.error}}</p>
  <el-button v-if="job.bid_details" link type="primary" @click="showMissing(job.id)">{{bidDetails===job.id?'收起明细':job.failed_count?'查看异常对象（'+job.failed_count+'）':'查看无独立竞价的投放'}}</el-button>
  <div v-if="bidDetails===job.id" style="max-height:260px;overflow:auto;white-space:normal;overflow-wrap:anywhere">
    <p v-if="job.bid_snapshot">历史任务仅能按当前同步数据排查，结果可能与提交时不同。</p>
    <p v-if="!bidRows.length">{{bidError||'正在读取投放明细…'}}</p>
    <div v-for="(line,i) in bidRows" :key="i" style="padding:8px 0;border-bottom:1px solid #ddd;user-select:text">{{i+1}}. {{line}}</div>
  </div>
  <el-button v-if="job.status==='failed'||job.status==='partial'" link type="primary" :disabled="!!applyingJob(job.template_id)" @click="retryStrategyJob(job.id)">{{job.failed_count?'仅重试异常对象':'重新核对并应用'}}</el-button>
</article><article v-for="job in financeTasks" :key="'finance-'+job.id" class="finance-task"><div class="keyword-task-head"><strong>财务报表 · {{job.store}}</strong><el-tag>{{({queued:'排队中',running:'生成中',succeeded:'可下载',failed:'失败'} as Record<string,string>)[job.status]}}</el-tag></div><p>{{job.marketplace||'全部国家'}} · {{job.currency}} · {{job.start_date}} 至 {{job.end_date}}</p><p class="keyword-task-time">{{operationTime(job.created_at)}}</p><p v-if="job.error">{{job.error}}</p><a v-if="job.status==='succeeded'" :href="'/api/finance/summary/jobs/'+job.id+'/download'" class="task-download">下载财务报表</a><el-button v-if="job.status==='failed'&&can('finance.summary','operate')" link @click="retryFinanceTask(job.id)">重试</el-button><el-button v-if="['succeeded','failed'].includes(job.status)&&can('finance.summary','operate')" link @click="clearFinanceTask(job.id)">清空任务</el-button></article>
<article v-for="job in visibleJobs" :key="job.id"><div class="keyword-task-head"><strong>{{job.label}}</strong><el-tag :type="job.status==='succeeded'?'success':['queued','sending'].includes(job.status)?'info':'warning'">{{names[job.status]||job.status}}</el-tag></div><p class="keyword-task-time">操作时间：{{operationTime(job.created_at)}}</p><p>{{searchJobSummary(job)}}</p><p v-if="job.message">{{job.message}}</p><details><summary>查看逐项结果（{{job.items.length}}）</summary><div v-for="(item,i) in job.items" :key="i" class="keyword-task-item"><span>{{item.text}}<template v-if="job.type==='bulk'"> · {{item.currency}} {{item.before_value??'—'}} → {{item.after_value??'—'}}</template><template v-else-if="job.type!=='products'"> · {{matches[item.match]||item.match}}<template v-if="job.type!=='negative'"> · {{item.payload?.bid??'—'}}</template></template></span><span>{{names[item.status]||item.status}} {{item.message||''}}</span></div></details><el-button v-if="!['queued','sending','unconfirmed'].includes(job.status)" link @click="dismissSearchJob(job.id)">移除此提示</el-button></article></div>
<el-button v-if="orderedJobs.length>10" link @click="showAll=!showAll">{{showAll?'收起，仅显示最近 10 条':`查看全部（${orderedJobs.length}）`}}</el-button>
</el-popover></template>
<style scoped>.task-download{color:#217563;font-weight:600;text-decoration:none;margin-right:12px}.task-download:hover{text-decoration:underline}.keyword-task-button{color:#dce9e4!important;background:transparent!important;margin-right:10px}.keyword-task-button:hover,.keyword-task-button:focus{background:#395267!important;color:#fff!important}.keyword-task-head{display:flex;justify-content:space-between;gap:12px;align-items:center}.keyword-task-head strong{overflow-wrap:anywhere}.keyword-task-note,.keyword-task-time{font-size:12px;color:#81948b;line-height:1.5}.keyword-tasks{max-height:60vh;overflow:auto}.keyword-tasks article{border-top:1px solid #e5ede8;padding:14px 0}.keyword-tasks p{font-size:12px;line-height:1.5}.keyword-tasks summary{cursor:pointer;color:#217660}.keyword-task-item{display:flex;flex-direction:column;gap:4px;padding:8px 0;border-bottom:1px solid #edf1ee;overflow-wrap:anywhere}</style>
