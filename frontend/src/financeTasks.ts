import {ref} from 'vue'
import {ElNotification,ElMessage} from 'element-plus'
import {api,can,session} from './session'
export const financeTasks=ref<any[]>([])
export const financeTaskError=ref('')
let checking=false,owner:number|undefined,revision=0,initialized=false
const notified=new Set<string>()
export function resetFinanceTasks(){owner=session.value?.id;revision++;financeTasks.value=[];financeTaskError.value='';notified.clear();initialized=false}
export async function checkFinanceTasks(){
 if(owner!==session.value?.id)resetFinanceTasks()
 if(checking||!session.value||!can('finance.summary'))return
 checking=true;const user=owner,version=revision
 try{
  const rows=await api('/finance/summary/jobs');if(owner!==user||version!==revision)return
  for(const row of rows){if(['succeeded','failed'].includes(row.status)&&!notified.has(row.id)){
   notified.add(row.id)
   if(initialized)ElNotification({title:row.status==='succeeded'?'财务报表已生成，可以下载':'财务报表生成失败',message:`${row.store} · ${row.start_date} 至 ${row.end_date}，请在右上角“任务”${row.status==='succeeded'?'下载文件':'查看原因并重试'}。`,type:row.status==='succeeded'?'success':'warning',duration:6000})
  }}
  financeTasks.value=rows;financeTaskError.value='';initialized=true
 }catch(e){if(owner===user&&version===revision)financeTaskError.value=(e as Error).message}finally{checking=false}
}
export async function createFinanceTask(body:any){
 await api('/finance/summary/jobs',body);await checkFinanceTasks()
 ElMessage.success('已加入任务，生成完成后可下载财务报表')
}
export async function clearFinanceTask(id:string){
 try{await api(`/finance/summary/jobs/${id}/clear`,{});revision++;financeTasks.value=financeTasks.value.filter(j=>j.id!==id)}catch(e){ElMessage.error((e as Error).message)}
}
export async function clearFinanceTasks(){if(!can('finance.summary','operate'))return;for(const j of [...financeTasks.value].filter(j=>['succeeded','failed'].includes(j.status)))await clearFinanceTask(j.id)}
export async function retryFinanceTask(id:string){try{await api(`/finance/summary/jobs/${id}/retry`,{});notified.delete(id);await checkFinanceTasks()}catch(e){ElMessage.error((e as Error).message)}}
