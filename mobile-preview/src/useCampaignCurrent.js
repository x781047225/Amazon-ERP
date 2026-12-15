import {computed,ref,watch,onBeforeUnmount} from 'vue'
import {mergeCampaignCurrent,campaignWindow} from './campaignCurrent.js'
export function useCampaignCurrent({api,profileId,campaign,loadedRows,active,root,timezone}){
 const snapshots=ref(new Map()),busy=ref(false),error=ref(''),checkedAt=ref(null)
 const firstVisible=ref(0)
 const campaigns=computed(()=>[...new Set(loadedRows.value.filter(r=>r.kind==='campaign').map(r=>r.id))])
 const ids=computed(()=>campaign.value?[campaign.value.id]:campaignWindow(campaigns.value,firstVisible.value))
 watch([root,active,campaigns,campaign],([el,enabled,items,detail],_,cleanup)=>{
  if(!enabled||!el||detail||items.length<=50){firstVisible.value=0;return}
  const cards=el.querySelectorAll('.live-ad-card')
  const visible=new Set()
  const observer=new IntersectionObserver(entries=>{
   for(const entry of entries){
    if(entry.isIntersecting)visible.add(entry.target)
    else visible.delete(entry.target)
   }
   const index=Array.from(cards).findIndex(card=>visible.has(card))
   if(index>=0)firstVisible.value=index
  },{root:el})
  cards.forEach(card=>observer.observe(card))
  cleanup(()=>observer.disconnect())
 },{flush:'post'})
 const clock=ref(Date.now())
 const today=computed(()=>new Intl.DateTimeFormat('sv-SE',{timeZone:timezone.value||'Europe/London'}).format(clock.value))
 const scope=computed(()=>JSON.stringify([profileId.value,ids.value,active.value]))
 let revision=0,timer,controller,disposed=false
 const rows=computed(()=>loadedRows.value.map(r=>{
  const merged=mergeCampaignCurrent(r,snapshots.value.get((r.profile_id||profileId.value)+'|'+(r.kind==='campaign'?r.id:r.campaign_id)))
  if(r.kind!=='campaign')return merged
  if(merged.spend_date&&merged.spend_date!==today.value)return {...merged,today_spend:null,spend_updated_at:null,spend_status:'missing'}
  return merged
 }))
 async function refresh(force=false){
  clock.value=Date.now()
  const rev=++revision;clearTimeout(timer);controller?.abort();controller=new AbortController()
  if(!active.value||!profileId.value||!ids.value.length){busy.value=false;return false}
  if(document.hidden){busy.value=false;return false}
  const pid=profileId.value;busy.value=true;error.value=''
  try{
   const result=await api('/advertising/campaign-current',{profile_id:pid,campaign_ids:ids.value,force},{signal:controller.signal})
   if(rev!==revision||disposed)return false
   for(const row of result.rows||[])snapshots.value.set(pid+'|'+row.id,row)
   checkedAt.value=result.checked_at
   error.value=result.status==='failed'?result.message||'当前状态暂未更新，显示上次读取结果':''
   timer=setTimeout(()=>refresh(),result.status==='running'?2000:60000)
   return result.status==='succeeded'
  }catch(e){if(rev===revision&&!disposed){error.value='当前状态暂未更新，显示上次读取结果';timer=setTimeout(()=>refresh(),30000)}return false}
  finally{if(rev===revision)busy.value=false}
 }
 watch(scope,()=>{error.value='';checkedAt.value=null;refresh()},{immediate:true})
 function visible(){if(!document.hidden)refresh();else{revision++;controller?.abort();clearTimeout(timer);busy.value=false}}
 document.addEventListener('visibilitychange',visible)
 onBeforeUnmount(()=>{disposed=true;revision++;controller?.abort();clearTimeout(timer);document.removeEventListener('visibilitychange',visible)})
 return {rows,busy,error,checkedAt,refresh}
}
