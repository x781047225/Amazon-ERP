import test from 'node:test'
import assert from 'node:assert/strict'
import {mergeCampaignCurrent,budgetUsage} from '../src/campaignCurrent.js'
test('current campaign metadata replaces stale pause without replacing historical metrics',()=>{
 const row={id:'1',kind:'campaign',state:'PAUSED',state_updated_at:'2026-12-08T00:00:00Z',metrics:{cost:70}},current={id:'1',state:'ENABLED',servingStatus:'OUT_OF_BUDGET',budget:10,state_updated_at:'2026-12-09T00:00:00Z'}
 const merged=mergeCampaignCurrent(row,current)
 assert.equal(merged.state,'ENABLED');assert.equal(merged.servingStatus,'OUT_OF_BUDGET');assert.equal(merged.metrics.cost,70)
 assert.equal(mergeCampaignCurrent({...row,state_updated_at:'2026-12-10T00:00:00Z'},current).state,'PAUSED')
})
test('campaign delivery changes never toggle a paused child',()=>{
 const current={state:'ENABLED',servingStatus:'OUT_OF_BUDGET'}
 assert.equal(mergeCampaignCurrent({kind:'keyword',state:'PAUSED'},current).state,'PAUSED')
 const child=mergeCampaignCurrent({kind:'keyword',state:'ENABLED'},current)
 assert.equal(child.state,'ENABLED');assert.equal(child.servingStatus,'OUT_OF_BUDGET')
 assert.equal(mergeCampaignCurrent(child,{state:'ENABLED',servingStatus:'STATUS_ENABLED'}).servingStatus,'STATUS_ENABLED')
})
test('today budget progress never uses historical cost and retains overspend',()=>{
 assert.equal(budgetUsage({budget:10,metrics:{cost:70}}),null)
 assert.deepEqual(budgetUsage({budget:10,today_spend:0}),{spend:0,percent:0,bar:0,remaining:10,tone:'normal'})
 assert.equal(budgetUsage({budget:10,today_spend:8}).tone,'warning')
 assert.deepEqual(budgetUsage({budget:10,today_spend:12}),{spend:12,percent:120,bar:100,remaining:0,tone:'danger'})
 assert.equal(budgetUsage({budget:0,today_spend:2}),null)
})
test('a delayed status snapshot cannot erase spend already supplied with the list',()=>{
 const row={id:'1',kind:'campaign',state_updated_at:'2026-12-09T10:00:00Z',today_spend:4,spend_date:'2026-12-09',spend_updated_at:'2026-12-09T10:00:00Z'}
 const current={state:'ENABLED',state_updated_at:'2026-12-09T11:00:00Z',today_spend:null,spend_date:'2026-12-09',spend_updated_at:null}
 assert.equal(mergeCampaignCurrent(row,current).today_spend,4)
 assert.equal(mergeCampaignCurrent({...row,spend_date:'2026-12-10'}, {...current,today_spend:10,spend_updated_at:'2026-12-09T12:00:00Z'}).today_spend,4)
})

test('a new account day without a report clears the prior day spend',()=>{
 const row={kind:'campaign',today_spend:9,spend_date:'2026-10-01',spend_updated_at:'2026-10-01T22:30:00Z'}
 const current={today_spend:null,spend_date:'2026-10-02',spend_updated_at:null}
 assert.equal(mergeCampaignCurrent(row,current).today_spend,null)
})
test('campaign refresh follows the visible group on long lists',async()=>{
 const {campaignWindow}=await import('../src/campaignCurrent.js')
 const ids=Array.from({length:130},(_,i)=>i)
 for(const index of [0,39,40,79,93,129,2]){
  const batch=campaignWindow(ids,index)
  assert.ok(batch.length<=50&&batch.includes(index)&&batch.includes(Math.min(129,index+5)))
 }
})
