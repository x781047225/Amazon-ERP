import test from 'node:test'
import assert from 'node:assert/strict'
import {EventEmitter} from 'node:events'
import {apiGuardian} from '../dev-api.mjs'
function fixture(probe=async()=>false){
  const children=[]
  const guardian=apiGuardian({probe,start:()=>{const p=new EventEmitter();p.kills=[];p.kill=s=>p.kills.push(s);children.push(p);return p}})
  return {guardian,children}
}
test('starts once, recovers an exited child, and stops only its child',async()=>{
  const {guardian,children}=fixture()
  await Promise.all([guardian.tick(),guardian.tick()]);await guardian.tick()
  assert.equal(children.length,1)
  children[0].emit('exit',1);await guardian.tick();assert.equal(children.length,2)
  guardian.stop();await guardian.tick()
  assert.deepEqual(children[0].kills,[]);assert.deepEqual(children[1].kills,['SIGTERM']);assert.equal(children.length,2)
})
test('reuses existing API without owning or stopping it',async()=>{
  const {guardian,children}=fixture(async()=>true)
  await guardian.tick();guardian.stop();assert.equal(children.length,0)
})
test('closing during probe cannot spawn an orphan process',async()=>{
  let release;const {guardian,children}=fixture(()=>new Promise(resolve=>release=resolve))
  const checking=guardian.tick();guardian.stop();release(false);await checking
  assert.equal(children.length,0)
})
test('spawn errors are retried on the next health cycle',async()=>{
  const {guardian,children}=fixture()
  await guardian.tick();children[0].emit('error',new Error('test'));await guardian.tick()
  assert.equal(children.length,2);guardian.stop()
})
