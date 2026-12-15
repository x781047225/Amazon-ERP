import {ref,computed,watch,onBeforeUnmount,nextTick} from 'vue'

// Only remember a position for this tab, account and exact filter selection.
// Keep order data, search strings and image URLs out of session storage.
export function listResume(name,userId){
 const key='erp-list:'+userId+':'+name
 let saved
 try{saved=JSON.parse(sessionStorage.getItem(key))}catch{}
 if(!Number.isFinite(saved?.top)||saved.top<=0||!(Date.now()-saved.at<30*60*1000))saved=null
 // Fetch the previously loaded prefix together, within the API limit.
 const pageSize=saved&&Number.isInteger(saved.count)?Math.min(100,Math.max(20,Math.ceil(saved.count/20)*20)):20
 return {key,saved,pageSize:ref(pageSize)}
}

export function useListPosition({resume,active,root,filterKey,page,data,hasMore,busy,error,rows}){
 const {key,saved}=resume
 const signature=computed(()=>{
  let hash=0
  for(const ch of filterKey.value)hash=(Math.imul(hash,31)+ch.charCodeAt(0))|0
  return hash
 })
 let timer
 const restoring=ref(!!saved)
 const pending=computed(()=>restoring.value&&active.value&&!error.value)
 // A refresh from the toolbar must not collapse a long list to twenty rows.
 async function refresh({reload,settled}){
  if(busy.value||pending.value)return false
  const el=root.value
  const top=Math.max(0,el?.scrollTop||0)
  const anchor=top>0&&el?Array.from(el.querySelectorAll('[data-list-row]')).find(row=>row.getBoundingClientRect().bottom>el.getBoundingClientRect().top):null
  const before=anchor?.getBoundingClientRect().top
  const count=page.value*resume.pageSize.value
  if(page.value>1&&(count<=100||top===0)){
   resume.pageSize.value=Math.min(100,count)
   page.value=1
   await nextTick()
   await settled()
  }else await reload({preserve:true})
  await nextTick()
  if(active.value&&anchor?.isConnected&&el.scrollTop===top){
   el.scrollTop+=anchor.getBoundingClientRect().top-before
  }
  return !error.value
 }
 function remember(){
  if(!active.value||!root.value||restoring.value||!data.value)return
  const position={count:rows.value.length,top:root.value.scrollTop,filter:signature.value,at:Date.now()}
  try{sessionStorage.setItem(key,JSON.stringify(position))}catch{}
 }
 function scroll(){
  if(timer||restoring.value)return
  timer=setTimeout(()=>{timer=0;remember()},100)
 }
 function cancel(){restoring.value=false}
 watch([active,root],([visible,el],_,cleanup)=>{
  if(!visible||!el)return
  el.addEventListener('scroll',scroll,{passive:true})
  el.addEventListener('touchstart',cancel,{passive:true})
  el.addEventListener('wheel',cancel,{passive:true})
  cleanup(()=>{
   clearTimeout(timer);timer=0
   el.removeEventListener('scroll',scroll)
   el.removeEventListener('touchstart',cancel)
   el.removeEventListener('wheel',cancel)
  })
 },{immediate:true,flush:'post'})
 watch([data,busy,active,root,error],async()=>{
  if(error.value){cancel();return}
  if(!restoring.value||!active.value||!root.value||!data.value||busy.value)return
  if(saved.filter!==signature.value){cancel();return}
  await nextTick()
  if(!restoring.value||!active.value||!root.value||busy.value)return
  const el=root.value
  if(el.scrollHeight-el.clientHeight<saved.top&&hasMore.value&&page.value===data.value.page){
   page.value++
   return
  }
  el.scrollTop=saved.top
  cancel()
 },{flush:'post'})
 window.addEventListener('pagehide',remember)
 onBeforeUnmount(()=>window.removeEventListener('pagehide',remember))
 return {restoring:pending,refresh}
}
