// Current campaign metadata is separate from historical performance metrics.
export function mergeCampaignCurrent(row,current){
 if(!current)return row
 if(row.kind==='campaign'){
  // A later list response may already contain a newer spend report.
  if((row.spend_date||'')>(current.spend_date||'')||(row.spend_date===current.spend_date&&new Date(row.spend_updated_at||0)>new Date(current.spend_updated_at||0)))current={...current,today_spend:row.today_spend,spend_date:row.spend_date,spend_updated_at:row.spend_updated_at,spend_status:row.spend_status}
  if(new Date(row.state_updated_at||0)>new Date(current.state_updated_at||0))return {...row,today_spend:current.today_spend,spend_date:current.spend_date,spend_updated_at:current.spend_updated_at,spend_status:current.spend_status}
  return {...row,...current,kind:row.kind,key:row.key}
 }
 if(['PAUSED','ARCHIVED'].includes(row.state))return row
 const blocker=['PAUSED','ARCHIVED'].includes(current.state)?current.state:current.servingStatus
 if(['OUT_OF_BUDGET','BUDGET_UPDATING','PAUSED','ARCHIVED'].some(s=>String(blocker).endsWith(s)))return {...row,servingStatus:blocker,serving_status_inherited:true,serving_status_source:'campaign',serving_status_at:current.serving_status_at}
 if(row.serving_status_inherited&&row.serving_status_source==='campaign')return {...row,servingStatus:row.raw_fields?.['extendedData.servingStatus']||row.raw_fields?.servingStatus||'STATUS_ENABLED',serving_status_inherited:false}
 return row
}
export function budgetUsage(row){
 const spend=row.today_spend==null?null:Number(row.today_spend),budget=Number(row.budget)
 if(spend==null||!Number.isFinite(spend)||spend<0||!(budget>0))return null
 const percent=spend/budget*100
 return {spend,percent,bar:Math.min(100,percent),remaining:Math.max(0,budget-spend),tone:percent>=100?'danger':percent>=80?'warning':'normal'}
}

// Use a stable page of at most 50 campaigns, even when scrolling back up.
export function campaignWindow(ids,visibleIndex){
 if(ids.length<=50)return ids
 const start=Math.floor(Math.max(0,Math.min(visibleIndex,ids.length-1))/40)*40
 return ids.slice(start,start+50)
}
