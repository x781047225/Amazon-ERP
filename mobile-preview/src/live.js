import {ref,watch,onBeforeUnmount,nextTick} from 'vue'
import {mobileApi} from './mobileApi.js'
export const countries={UK:'英国',GB:'英国',DE:'德国',FR:'法国',IT:'意大利',ES:'西班牙',NL:'荷兰',BE:'比利时',PL:'波兰',SE:'瑞典',IE:'爱尔兰',AE:'阿联酋',SA:'沙特'}
export const num=v=>v==null?'—':Number(v).toLocaleString('en-GB',{maximumFractionDigits:2})
export const money=(v,c='GBP')=>v==null?'—':new Intl.NumberFormat('en-GB',{style:'currency',currency:c||'GBP'}).format(Number(v))
export const pct=v=>v==null?'—':Number(v).toFixed(2)+'%'
export const query=o=>new URLSearchParams(Object.entries(o).filter(([,v])=>v!==undefined&&v!==null).map(([k,v])=>[k,Array.isArray(v)?v.join(','):v])).toString()
export const dateParams=r=>({period:({'今日':'today','昨日':'yesterday','近7天':'7','近30天':'30','本月':'month','上月':'last_month','自定义':'custom'})[r.mode]||'7',...(r.mode==='自定义'?{start:r.start,end:r.end}:{})})
export const can=(u,key,action='view')=>u.is_admin||(u.permissions||[]).includes(key+'.'+action)&&(!key.includes('.')||(u.permissions||[]).includes(key.split('.')[0]+'.view'))
export const status=s=>({ENABLED:'已开启',PAUSED:'已暂停',ARCHIVED:'已归档',ready:'待执行',exists:'已存在',skipped:'已跳过',queued:'排队中',sending:'执行中',submitting:'提交中',accepted:'已受理',verified:'已核验',succeeded:'执行成功',success:'成功',failed:'失败',rejected:'已拒绝',unknown:'结果待确认',partial:'部分成功',preview:'待提交',saved:'已保存',superseded:'已被后续修改替代'})[s]||s
export function resource(path,{fetcher=mobileApi,preserveOnChange=false}={}){
 const data=ref(null),busy=ref(false),error=ref('');let revision=0,controller,pending=Promise.resolve()
 async function load(options={}){const id=++revision;controller?.abort();controller=new AbortController();error.value='';if(!options?.preserve)data.value=null;const url=path();if(!url){busy.value=false;return}busy.value=true;try{const v=await fetcher(url,undefined,{signal:controller.signal});if(id===revision)data.value=v}catch(e){if(id===revision)error.value=e.message}finally{if(id===revision)busy.value=false}}
 function reload(options={}){pending=load(options);return pending}
 watch(path,()=>reload({preserve:preserveOnChange}),{immediate:true});onBeforeUnmount(()=>{revision++;controller?.abort()});return {data,busy,error,reload,settled:()=>pending}
}
export function adDates(range,zone='Europe/London'){
 const today=new Intl.DateTimeFormat('en-CA',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());const parts=new Intl.DateTimeFormat('en-CA',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());const p=Object.fromEntries(parts.map(x=>[x.type,x.value]));let end=new Date(`${p.year}-${p.month}-${p.day}T12:00:00Z`)
 if(range.mode==='自定义')return {start:range.start,end:range.end}
 if(range.mode!=='今日')end.setUTCDate(end.getUTCDate()-1)
 const start=new Date(end);start.setUTCDate(start.getUTCDate()-(range.mode==='近30天'?29:range.mode==='近7天'?6:0));return {start:start.toISOString().slice(0,10),end:end.toISOString().slice(0,10)}
}

// Preserve filters, discard old pages only when fresh page 1 arrives.
export async function refreshFirstPage(page,{reload,settled,error}){
 const first=page.value===1;page.value=1;await nextTick();
 if(first)await reload({preserve:true});else await settled();
 return !error.value
}
