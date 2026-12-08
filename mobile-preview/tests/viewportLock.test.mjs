import test from 'node:test'
import assert from 'node:assert/strict'
import {installViewportLock} from '../src/viewportLock.js'
test('blocks pinch gestures but preserves single-finger scroll and removes listeners',()=>{
 const handlers=new Map()
 const target={addEventListener(type,fn,options){assert.equal(options.passive,false);handlers.set(type,fn)},removeEventListener(type,fn){assert.equal(handlers.get(type),fn);handlers.delete(type)}}
 const stop=installViewportLock(target)
 let blocked=0
 const event={cancelable:true,preventDefault(){blocked++}}
 handlers.get('touchmove')({...event,touches:[{}]});assert.equal(blocked,0)
 handlers.get('touchmove')({...event,touches:[{},{}]});assert.equal(blocked,1)
 for(const type of ['gesturestart','gesturechange','gestureend'])handlers.get(type)(event)
 assert.equal(blocked,4)
 handlers.get('gesturestart')({...event,cancelable:false});assert.equal(blocked,4)
 stop();assert.equal(handlers.size,0)
})
