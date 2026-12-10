// A received job is durable on the server; closing the editor must not cancel it.
export function handoffAdEdit(type,job,{close,notify,track}){
 if(!['bid','budget','placement'].includes(type))return false
 if(!job?.id)throw new Error('未收到任务确认，请重试')
 if(['failed','rejected'].includes(job.status))throw new Error(job.message||'提交失败，请重试')
 close()
 notify?.('已提交，后台执行中')
 track(job)
 return true
}

// Persist the intended bid before reading Amazon; stale list data must not
// cause the old preview route to reject an already-current remote amount.
export function submitAdBid(api,{requestId,profile,row,value}){
 return api('/advertising/edit/bulk-bid-submit',{request_id:requestId,items:[{profile_id:profile,kind:row.kind,entity_id:row.id,changes:{bid:Number(value)}}]})
}
