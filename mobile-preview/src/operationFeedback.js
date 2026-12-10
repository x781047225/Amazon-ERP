import {reactive,ref} from 'vue'
import {mobileApi} from './mobileApi.js'

export const operationFailure=ref('')
export const priceJobRevision=ref(0)
export const priceJobs=reactive(new Map())
let noticeTimer
export function dismissFailure(){
 clearTimeout(noticeTimer)
 operationFailure.value=''
}
export function reportFailure(message){
 dismissFailure()
 operationFailure.value=message
 noticeTimer=setTimeout(dismissFailure,6500)
}

export function trackPriceJob(listingId,requestId,pricing,target){
 priceJobs.set(listingId,{id:requestId,status:'queued',pricing,target})
 const deadline=Date.now()+20*60*1000
 async function poll(){
  let delay=3000
  try{
   const result=await mobileApi(`/listings/${listingId}/price/jobs/${requestId}`)
   if(!['queued','submitting'].includes(result.status)){
    if(priceJobs.get(listingId)?.id===requestId){
     priceJobs.set(listingId,{id:requestId,status:result.status,pricing:result.pricing})
     setTimeout(()=>{if(priceJobs.get(listingId)?.id===requestId)priceJobs.delete(listingId)},30000)
    }
    priceJobRevision.value++
    if(['failed','rejected'].includes(result.status))reportFailure(result.message||'商品调价失败')
    return
   }
  }catch{
   delay=15000
  }
  if(Date.now()<deadline)setTimeout(poll,delay)
  else if(priceJobs.get(listingId)?.id===requestId){
   priceJobs.delete(listingId)
   priceJobRevision.value++
  }
 }
 void poll()
}
