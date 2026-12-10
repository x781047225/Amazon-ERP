import test from 'node:test'
import assert from 'node:assert/strict'
import {resumeView,saveView,forgetView} from '../src/mobileResume.js'

function storage(){
 const values=new Map()
 return {getItem:key=>values.get(key),setItem:(key,value)=>values.set(key,value),removeItem:key=>values.delete(key)}
}

test('a reload restores the current view only to the same account',()=>{
 const session=storage(),local=storage()
 const view={tab:'ads',ads:{campaign:{id:'example'},group:{id:'example-group'}}}
 saveView(1,view,session,local,100)
 assert.deepEqual(resumeView(1,session,local,101),view)
 assert.equal(resumeView(2,session,local,101),null)
 assert.equal(resumeView(1,session,local,101+12*60*60*1000),null)
})

test('if the browser loses its session, only the main tab is recovered',()=>{
 const session=storage(),local=storage()
 saveView(1,{tab:'products',productId:123},session,local,100)
 assert.deepEqual(resumeView(1,storage(),local,101),{tab:'products'})
 forgetView(1,session,local)
 assert.equal(resumeView(1,session,local,101),null)
})
