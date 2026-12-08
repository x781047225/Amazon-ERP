import test from 'node:test'
import assert from 'node:assert/strict'
import {registerHooks} from 'node:module'
registerHooks({resolve(specifier,context,next){return next(specifier==='vue'?new URL('../../frontend/node_modules/vue/index.mjs',import.meta.url).href:specifier,context)}})
const {ref,watch,nextTick}=await import('vue')
const {refreshFirstPage}=await import('../src/live.js')
test('refresh keeps filters and awaits one page-one request before finishing',async()=>{
 for(const initial of [1,3]){const page=ref(initial),error=ref(''),filters={store:'DemoStoreA',q:'test'},calls=[];let finish,pending;const reload=opts=>{calls.push([page.value,opts]);pending=new Promise(r=>finish=r);return pending};const stop=watch(page,()=>reload({preserve:true}));let done=false;const task=refreshFirstPage(page,{reload,settled:()=>pending,error}).then(v=>{done=true;return v});await nextTick();assert.equal(page.value,1);assert.equal(calls.length,1);assert.equal(done,false);finish();assert.equal(await task,true);assert.deepEqual(filters,{store:'DemoStoreA',q:'test'});stop()}
})
test('refresh errors are reported rather than claiming success',async()=>{const error=ref('');assert.equal(await refreshFirstPage(ref(1),{reload:async()=>{error.value='offline'},error}),false)})
