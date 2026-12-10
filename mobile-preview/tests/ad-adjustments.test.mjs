import test from 'node:test'
import assert from 'node:assert/strict'
import {createAdAdjustments} from '../src/adAdjustments.js'
import {handoffAdEdit} from '../src/adSubmission.js'
const row={id:'same',kind:'keyword',profile_id:'UK',bid:.4}
test('accepted submission closes and immediately records before/after until confirmed',()=>{
 const state=createAdAdjustments();let closed=false,key
 handoffAdEdit('bid',{id:'job1',status:'sending'},{close:()=>closed=true,notify:()=>{},track:job=>key=state.start(row,'bid','UK',.4,.35,job)})
 assert.ok(closed);assert.equal(state.get(row,'bid','UK').state,'pending');assert.equal(state.value(row,'bid','UK'),.4);assert.ok(state.blocked(row,'bid','UK'))
 state.settle(key,'job1',{status:'succeeded'});assert.equal(state.value(row,'bid','UK'),.35);assert.equal(state.blocked(row,'bid','UK'),false)
 state.reconcile([row],'UK');assert.ok(state.get(row,'bid','UK'));state.reconcile([{...row,bid:.35}],'UK');assert.equal(state.get(row,'bid','UK'),undefined)
})
test('failure and ambiguous status never claim the new price, including a failed child',()=>{
 for(const result of [{status:'failed'},{status:'unknown'},{status:'succeeded',items:[{entity_id:'same',kind:'keyword',profile_id:'UK',status:'failed',message:'rejected'}]}]){
  const state=createAdAdjustments();const key=state.start(row,'bid','UK',.4,.35,{id:'j'});state.settle(key,'j',result);assert.equal(state.value(row,'bid','UK'),.4);assert.notEqual(state.get(row,'bid','UK').state,'success')
 }
})
test('accounts and fields are isolated and stale results cannot replace a newer job',()=>{
 const state=createAdAdjustments(),uk={id:'same',kind:'campaign',profile_id:'UK',budget:10},de={...uk,profile_id:'DE'}
 const key=state.start(uk,'budget','UK',10,8,{id:'old'});state.start(uk,'budget','UK',10,7,{id:'new'})
 assert.equal(state.settle(key,'old',{status:'succeeded'}),null);assert.equal(state.get(uk,'budget','UK').after,7)
 assert.equal(state.get(de,'budget','DE'),undefined);assert.equal(state.get(uk,'bid','UK'),undefined)
 state.settle(key,'new',{status:'succeeded'});assert.equal(state.value(uk,'budget','UK'),7)
})
test('network uncertainty can recover to pending and then success',()=>{
 const state=createAdAdjustments();const key=state.start(row,'bid','UK',.4,.35,{id:'j'})
 state.settle(key,'j',{status:'unknown'});assert.equal(state.get(row,'bid','UK').state,'uncertain')
 state.settle(key,'j',{status:'queued'});assert.equal(state.get(row,'bid','UK').state,'pending')
 state.settle(key,'j',{status:'succeeded'});assert.equal(state.value(row,'bid','UK'),.35)
})

test('live task amounts replace stale card values, including already-current bids',()=>{
 const state=createAdAdjustments(),stale={...row,bid:.48}
 const key=state.start(stale,'bid','UK',.48,.4,{id:'live'})
 const entry=state.settle(key,'live',{status:'succeeded',items:[{profile_id:'UK',kind:'keyword',entity_id:'same',status:'succeeded',before_value:.4,after_value:.4,message:'竞价已是目标值，无须修改'}]})
 assert.equal(entry.before,.4);assert.equal(entry.after,.4);assert.equal(state.value(stale,'bid','UK'),.4)
 assert.match(entry.message,/无须修改/);assert.equal(state.blocked(stale,'bid','UK'),false)
})

test('placement rows sharing a campaign ID have independent pending and settled values',()=>{
 const edits=createAdAdjustments()
 const row={id:'campaign',kind:'campaign',profile_id:'profile',adjustment:200}
 const product={...row,placement_field:'placementProduct'}
 const rest={...row,placement_field:'placementRest'}
 const key=edits.start(product,'placement','profile',200,250,{id:'job'})
 assert.equal(edits.blocked(product,'placement','profile'),true)
 assert.equal(edits.get(rest,'placement','profile'),undefined)
 edits.settle(key,'job',{status:'succeeded',items:[{kind:'campaign',profile_id:'profile',entity_id:'campaign',status:'succeeded',changes:{placementProduct:250}}]})
 assert.equal(edits.value(product,'placement','profile'),250)
 assert.equal(edits.value(rest,'placement','profile'),200)
})
