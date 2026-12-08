import test from 'node:test'
import assert from 'node:assert/strict'
import {refreshAdCurrent} from '../src/adRefresh.js'
test('pull refresh waits for current budget sync before reporting completion',async()=>{
 const calls=[],responses=[{status:'queued'},{status:'running'},{status:'succeeded'}]
 const result=await refreshAdCurrent({profileId:'test',scope:{level:'campaign'},wait:async()=>{},api:async(...args)=>{calls.push(args);return responses.shift()}})
 assert.equal(result.status,'succeeded');assert.equal(calls.length,3)
 assert.deepEqual(calls[0],['/advertising/campaign-refresh',{profile_id:'test',level:'campaign',force:true}])
 assert.equal(calls[1][0],'/advertising/campaign-refresh?profile_id=test&level=campaign')
})
test('current status failure or timeout never reports refresh success',async()=>{
 for(const status of ['failed','running'])await assert.rejects(refreshAdCurrent({profileId:'test',maxPolls:1,wait:async()=>{},api:async()=>({status})}))
})
