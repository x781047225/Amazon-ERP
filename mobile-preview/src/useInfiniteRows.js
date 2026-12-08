import {ref,computed,watch,nextTick,onBeforeUnmount} from 'vue'
export function useInfiniteRows({data,busy,error,page,filterKey,active,root,key}){
 const rows=ref([]),sentinel=ref(null),loadedPage=ref(0)
 const hasMore=computed(()=>loadedPage.value>0&&!!data.value?.rows?.length&&loadedPage.value*(data.value?.page_size||20)<(data.value?.total||0))
 watch(filterKey,()=>{rows.value=[];loadedPage.value=0;page.value=1},{flush:'sync'})
 watch(data,value=>{if(!value||value.page!==page.value)return
  if(value.page===1)rows.value=value.rows
  else {const merged=new Map(rows.value.map(r=>[key(r),r]));for(const r of value.rows)merged.set(key(r),r);rows.value=[...merged.values()]}
  loadedPage.value=value.page
 },{immediate:true,flush:'sync'})
 let observer,epoch=0
 function cleanup(){observer?.disconnect()}
 watch([sentinel,active,busy,error,hasMore],async()=>{const rev=++epoch;cleanup();if(!active.value||busy.value||error.value||!hasMore.value)return;await nextTick();if(rev!==epoch||!sentinel.value)return
  observer=new IntersectionObserver(entries=>{if(entries.some(e=>e.isIntersecting)&&active.value&&!busy.value&&!error.value&&page.value===loadedPage.value){cleanup();page.value++}},{root:root.value,rootMargin:'0px 0px 160px 0px'})
  observer.observe(sentinel.value)
 },{immediate:true,flush:'post'})
 onBeforeUnmount(()=>{epoch++;cleanup()})
 function capture(){return {rows:[...rows.value],loadedPage:loadedPage.value,data:data.value}}
 function restore(saved){if(!saved)return;page.value=saved.loadedPage||1;data.value=saved.data;rows.value=saved.rows;loadedPage.value=saved.loadedPage}
 return {rows,sentinel,hasMore,capture,restore}
}
