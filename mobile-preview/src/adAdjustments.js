// Entries are scoped to an account, entity and field; async results cannot settle a newer edit.
export const adjustmentField=type=>({budget:'budget',bid:'bid',placement:'adjustment'})[type]
export const adjustmentKey=(row,type,profile)=>JSON.stringify([row.profile_id||profile,row.kind,row.id,type,type==='placement'?row.placement_field:null])
export function createAdAdjustments(entries=new Map()){
 function get(row,type,profile){return entries.get(adjustmentKey(row,type,profile))}
 function start(row,type,profile,before,after,job){
  const key=adjustmentKey(row,type,profile)
  entries.set(key,{key,entityId:row.id,kind:row.kind,profile:row.profile_id||profile,type,placementField:row.placement_field,before:Number(before),after:Number(after),jobId:job.id,state:'pending',message:''})
  return key
 }
 function settle(key,jobId,result){
  const entry=entries.get(key);if(!entry||entry.jobId!==jobId)return null
  const item=result.items?.find(i=>String(i.entity_id)===String(entry.entityId)&&i.kind===entry.kind&&String(i.profile_id)===String(entry.profile)&&(!entry.placementField||Object.hasOwn(i.changes||{},entry.placementField)))
  if(item?.before_value!=null&&Number.isFinite(Number(item.before_value)))entry.before=Number(item.before_value)
  if(item?.after_value!=null&&Number.isFinite(Number(item.after_value)))entry.after=Number(item.after_value)
  const state=item?.status||result.status
  entry.state=['succeeded','success','verified'].includes(state)?'success':['failed','rejected'].includes(state)?'failed':['queued','sending','submitting','accepted'].includes(state)?'pending':'uncertain'
  entry.message=item?.message||result.message||''
  return entry
 }
 function value(row,type,profile){const entry=get(row,type,profile);return entry?.state==='success'?entry.after:row[adjustmentField(type)]}
 function blocked(row,type,profile){return ['pending','uncertain'].includes(get(row,type,profile)?.state)}
 function reconcile(rows,profile){for(const row of rows||[])for(const type of ['bid','budget','placement']){const entry=get(row,type,profile);if(entry?.state==='success'&&row[adjustmentField(type)]!=null&&Number(row[adjustmentField(type)])===entry.after)entries.delete(entry.key)}}
 return {get,start,settle,value,blocked,reconcile}
}
