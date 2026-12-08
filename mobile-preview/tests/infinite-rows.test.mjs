import test from 'node:test'
import assert from 'node:assert/strict'
import {registerHooks} from 'node:module'
registerHooks({resolve(specifier,context,next){return next(specifier==='vue'?new URL('../../frontend/node_modules/vue/index.mjs',import.meta.url).href:specifier,context)}})
const {ref,nextTick}=await import('vue')
const {useInfiniteRows}=await import('../src/useInfiniteRows.js')
const observers=[]
globalThis.IntersectionObserver=class{constructor(cb){this.cb=cb;observers.push(this)}observe(){}disconnect(){}}
function fixture(){const data=ref(null),busy=ref(false),error=ref(''),page=ref(1),filterKey=ref('campaigns'),active=ref(true),root=ref(null);return {data,busy,error,page,filterKey,active,...useInfiniteRows({data,busy,error,page,filterKey,active,root,key:r=>r.id})}}
const reply=(page,rows,total=5)=>({page,page_size:2,rows:rows.map(id=>({id})),total})
test('append, deduplicate, refresh and restore loaded navigation rows',()=>{
 const f=fixture();f.data.value=reply(1,[1,2]);f.page.value=2;f.data.value=reply(2,[2,3]);assert.deepEqual(f.rows.value.map(r=>r.id),[1,2,3]);
 f.data.value={...reply(2,[2,3]),rows:[{id:2,budget:7},{id:3}]};assert.equal(f.rows.value[1].budget,7);
 const saved=f.capture();f.filterKey.value='groups';assert.equal(f.rows.value.length,0);assert.equal(f.page.value,1);f.data.value=reply(1,[10],1);
 f.filterKey.value='campaigns';f.restore(saved);assert.equal(f.page.value,2);assert.deepEqual(f.rows.value.map(r=>r.id),[1,2,3]);
 f.page.value=1;f.data.value=reply(1,[1,4]);assert.deepEqual(f.rows.value.map(r=>r.id),[1,4]);
})
test('sentinel requests only next page and stops on errors, inactive views and last page',async()=>{
 const f=fixture();f.sentinel.value={};f.data.value=reply(1,[1,2]);await nextTick();await nextTick();
 const observer=observers.at(-1);observer.cb([{isIntersecting:true}]);observer.cb([{isIntersecting:true}]);assert.equal(f.page.value,2);
 f.error.value='offline';observer.cb([{isIntersecting:true}]);assert.equal(f.page.value,2);
 f.error.value='';f.data.value=reply(2,[3,4]);await nextTick();await nextTick();f.active.value=false;observers.at(-1).cb([{isIntersecting:true}]);assert.equal(f.page.value,2);
 f.page.value=3;f.data.value=reply(3,[5]);assert.equal(f.hasMore.value,false);
})
