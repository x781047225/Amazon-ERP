import {api} from './session'
type Pending={key:string,resolve:(value:any)=>void,reject:(error:unknown)=>void}
let pending=new Map<string,Pending[]>(),scheduled=false
// Coalesce a render's requests without keeping stale historical labels in a global cache.
export function readDocumentHistory(kind:string,key:string):Promise<any>{
 return new Promise((resolve,reject)=>{
  pending.set(kind,[...(pending.get(kind)||[]),{key,resolve,reject}])
  if(!scheduled){scheduled=true;queueMicrotask(flush)}
 })
}
async function flush(){
 const batch=pending;pending=new Map();scheduled=false
 for(const [kind,items] of batch){
  const keys=[...new Set(items.map(i=>i.key))]
  for(let i=0;i<keys.length;i+=100){
   const chunk=keys.slice(i,i+100),waiting=items.filter(item=>chunk.includes(item.key))
   try{const result=await api(`/document-tags/${kind}?`+new URLSearchParams({keys:chunk.join(',')}));for(const item of waiting)item.resolve(result.rows[item.key])}
   catch(error){for(const item of waiting)item.reject(error)}
  }
 }
}
