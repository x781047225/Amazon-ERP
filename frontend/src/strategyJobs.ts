import {ref} from 'vue'
import {ElMessage} from 'element-plus'
import {api,can,session} from './session'

type Job={id:string,template_id:string,name:string,checked:number,total:number,status:'queued'|'running'|'succeeded'|'partial'|'failed',error?:string,failed_count?:number,bid_details?:boolean,bid_snapshot?:boolean,created_at:string}
const url='/advertising/strategy-apply-jobs'
export const strategyJobs=ref<Job[]>([])
export const strategyError=ref('')
export const activeJob=(job:Job)=>job.status==='queued'||job.status==='running'
export const applyingJob=(id:string)=>strategyJobs.value.find(j=>j.template_id===id&&activeJob(j))
let sequence=0,checking=false
export function resetStrategyJobs(){
  sequence++
  strategyJobs.value=[]
  strategyError.value=''
}
export function queuedJob(job:Job){
  sequence++
  strategyJobs.value=[job,...strategyJobs.value.filter(j=>j.id!==job.id)]
  ElMessage.success('已提交后台，可在右上角「任务」查看进度')
}
export async function checkStrategyJobs(){
  if(!can('advertising','operate'))return resetStrategyJobs()
  if(checking)return
  checking=true
  const id=++sequence
  try{
    const {rows}=await api(url)
    if(id!==sequence)return
    const pending=new Set(strategyJobs.value.filter(activeJob).map(j=>j.id))
    strategyJobs.value=rows
    strategyError.value=''
    for(const job of strategyJobs.value){
      if(!pending.has(job.id)||activeJob(job))continue
      if(job.status==='succeeded')ElMessage.success(job.name+' · 已保存 '+job.total+' 个策略变更')
      else if(job.status==='partial')ElMessage.warning(job.name+' · '+job.error+'，请到任务查看明细')
      else ElMessage.error(job.name+' · 未保存，请到任务查看原因')
    }
  }catch(e){if(id===sequence)strategyError.value='策略任务刷新失败，'+(e as Error).message}
  finally{checking=false}
}
export async function retryStrategyJob(id:string){
  const owner=session.value?.id
  try{
    const job=await api(url+'/'+id+'/retry',{})
    if(session.value?.id===owner)queuedJob(job)
  }catch(e){ElMessage.error((e as Error).message)}
}
export async function clearStrategyJobs(){
  const ids=strategyJobs.value.filter(j=>!activeJob(j)).map(j=>j.id)
  if(!ids.length)return
  try{await api(url+'/clear',{ids});await checkStrategyJobs()}
  catch(e){ElMessage.error((e as Error).message)}
}
