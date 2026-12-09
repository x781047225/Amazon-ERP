import test from 'node:test'
import assert from 'node:assert/strict'
import {handoffAdEdit} from '../src/adSubmission.js'
import {deliveryLabels,deliverySource} from '../src/adDelivery.js'
test('accepted bid, budget and placement jobs close immediately and continue independently',()=>{
 for(const type of ['bid','budget','placement']){const events=[],job={id:'test-job',status:'queued'};assert.equal(handoffAdEdit(type,job,{close:()=>events.push('close'),notify:t=>events.push(t),track:j=>events.push(j)}),true);assert.deepEqual(events,['close','已提交，后台执行中',job])}
})
test('rejected or unconfirmed submissions keep the editor open',()=>{
 for(const job of [{},{id:'x',status:'failed',message:'失败'},{id:'x',status:'rejected'}])assert.throws(()=>handoffAdEdit('budget',job,{close:()=>assert.fail('must remain open')}))
 assert.equal(handoffAdEdit('state',{id:'x'},{}),false)
})
test('delivery labels show current and inherited budget limits independently of enabled state',()=>{
 assert.deepEqual(deliveryLabels({state:'ENABLED',servingStatus:'OUT_OF_BUDGET'}),[{label:'预算不足',tone:'danger'}])
 assert.equal(deliverySource({serving_status_inherited:true,serving_status_source:'campaign'}),'受所属广告活动限制')
 assert.equal(deliveryLabels({servingStatus:{reason:['CAMPAIGN_OUT_OF_BUDGET_DETAIL','OUT_OF_BUDGET']}}).length,1)
 assert.equal(deliveryLabels({raw_fields:{'extendedData.servingStatus':'OUT_OF_STOCK'}})[0].label,'缺货')
 assert.deepEqual(deliveryLabels({state:'ENABLED',budget:1,metrics:{cost:9999}}),[])
})

test('budget tint uses current serving status and never historical spend',async()=>{
 const {budgetAppearance,extraDeliveryLabels}=await import('../src/adDelivery.js')
 const r={state:'ENABLED',servingStatus:'CAMPAIGN_OUT_OF_BUDGET_DETAIL',budget:20,metrics:{cost:1}}
 assert.deepEqual(budgetAppearance(r),{tone:'danger',label:'预算不足'})
 assert.deepEqual(extraDeliveryLabels(r,'campaign'),[])
 assert.equal(extraDeliveryLabels(r,'adgroup')[0].label,'预算不足')
 assert.equal(budgetAppearance({...r,servingStatus:'BUDGET_UPDATING'}).tone,'warning')
 assert.deepEqual(budgetAppearance({...r,servingStatus:'STATUS_ENABLED',metrics:{cost:9999}}),{tone:'normal',label:''})
 assert.equal(budgetAppearance({...r,state:'PAUSED'}).tone,'muted')
})

test('mobile bids submit durable intent without calling stale preview',async()=>{
 const {submitAdBid}=await import('../src/adSubmission.js');const calls=[]
 const job=await submitAdBid(async(path,body)=>{calls.push({path,body});return {id:'queued-bid',status:'sending'}},{requestId:'request',profile:'profile',row:{id:'target',kind:'keyword'},value:'0.4'})
 assert.deepEqual(calls,[{path:'/advertising/edit/bulk-bid-submit',body:{request_id:'request',items:[{profile_id:'profile',kind:'keyword',entity_id:'target',changes:{bid:.4}}]}}])
 assert.equal(job.id,'queued-bid')
})
