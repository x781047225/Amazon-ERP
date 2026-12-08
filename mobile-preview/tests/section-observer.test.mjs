import test from 'node:test'
import assert from 'node:assert/strict'
import {sectionObserver} from '../src/sectionObserver.js'
test('offscreen cards do not load; entering view loads once; disposal prevents late requests',()=>{
 const seen=[],observed=new Set();let callback,disconnected=false
 const gate=sectionObserver(k=>seen.push(k),cb=>{callback=cb;return {observe:el=>observed.add(el),unobserve:el=>observed.delete(el),disconnect:()=>{disconnected=true}}})
 const trend={},profit={};gate.observe(trend,'trend');gate.observe(profit,'profit');assert.deepEqual(seen,[])
 callback([{target:profit,isIntersecting:false}]);assert.deepEqual(seen,[])
 callback([{target:trend,isIntersecting:true}]);callback([{target:trend,isIntersecting:true}]);assert.deepEqual(seen,['trend']);assert.equal(observed.has(trend),false)
 gate.disconnect();callback([{target:profit,isIntersecting:true}]);assert.deepEqual(seen,['trend']);assert.equal(disconnected,true)
})
test('browsers without intersection observation still load sections',()=>{
 const seen=[],gate=sectionObserver(k=>seen.push(k),()=>null)
 gate.observe({},'ads');gate.observe({},'ads');assert.deepEqual(seen,['ads']);gate.disconnect()
})
