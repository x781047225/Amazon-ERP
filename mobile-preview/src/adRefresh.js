// Refresh current budgets/status independently of the selected historical report dates.
export async function refreshAdCurrent({api,profileId,scope={},wait=ms=>new Promise(resolve=>setTimeout(resolve,ms)),maxPolls=20}){
 const params={profile_id:profileId,...scope}
 let result=await api('/advertising/campaign-refresh',{...params,force:true})
 for(let count=0;['queued','running'].includes(result.status)&&count<maxPolls;count++){
  await wait(1500)
  result=await api('/advertising/campaign-refresh?'+new URLSearchParams(params))
 }
 if(result.status!=='succeeded')throw new Error(result.message||'预算和状态仍在更新，请稍后下拉刷新')
 return result
}
