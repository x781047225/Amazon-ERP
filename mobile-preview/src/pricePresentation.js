import {priceJobs} from './operationFeedback.js'

function activeJob(listing){
 const local=priceJobs.get(listing.id)
 if(local&&['queued','submitting'].includes(local.status))return local
 if(listing.pending_price?.id===local?.id)return null
 return listing.pending_price
}

export const priceIsPending=listing=>!!activeJob(listing)

export function pricePresentation(listing,field){
 const job=activeJob(listing)
 if(job){
  const pricing=job.pricing||listing.pricing
  const target=job.target||job
  const before=pricing?.[field]
  const after=target[field]
  const dateChanged=field==='sale_price'&&target.sale_price!=null&&(
   Date.parse(pricing?.sale_start)!==Date.parse(target.sale_start)||Date.parse(pricing?.sale_end)!==Date.parse(target.sale_end))
  const changed=after!=null&&(before==null||Number(before)!==Number(after)||dateChanged)
  return {value:before,currency:pricing?.currency,change:changed?{
   before,after,state:'pending',label:dateChanged&&Number(before)===Number(after)?'促销时间调整中':'调整中',
  }:null}
 }
 const local=priceJobs.get(listing.id)
 const confirmed=local?.pricing&&['accepted','verified'].includes(local.status)
 const newerListing=Date.parse(listing.pricing?.synced_at)>Date.parse(local?.pricing?.synced_at)
 const pricing=confirmed&&!newerListing?local.pricing:listing.pricing
 return {value:pricing?.[field],currency:pricing?.currency,change:null}
}
