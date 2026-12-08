import test from 'node:test'
import assert from 'node:assert/strict'
import {resolveBackAction,canStartBackGesture} from '../src/mobileBack.js'
import {edgeBackGesture} from '../src/edgeBackGesture.js'
const home=()=>{},origin=()=>{}
test('all page families dispatch an edge swipe to the same action as back',()=>{
 for(const tab of ['statistics','orders','ads','user','products']){
  let count=0;const back=()=>count++
  const action=resolveBackAction({tab,views:{[tab]:{canGoBack:true,back}},home})
  assert.equal(action,back)
  const gesture=edgeBackGesture();gesture.start(8,100,0,canStartBackGesture({canBack:!!action,single:true,overlay:false,blocked:false}));gesture.move(100,108);if(gesture.end())action()
  assert.equal(count,1,tab)
 }
 for(const tab of ['ranking','countrySales'])assert.equal(resolveBackAction({tab,home}),home)
})
test('nested ad pages return one level before returning to the originating statistics page',()=>{
 const back=()=>{};const context={tab:'ads',origin:{from:'statistics',to:'ads'},returnToOrigin:origin}
 assert.equal(resolveBackAction({...context,views:{ads:{canGoBack:true,back}}}),back)
 assert.equal(resolveBackAction({...context,views:{ads:{canGoBack:false,back}}}),origin)
 assert.equal(resolveBackAction({tab:'products',origin:{from:'ads',to:'products'},returnToOrigin:origin,views:{products:{canGoBack:true,back}}}),origin)
 assert.equal(resolveBackAction({tab:'user',origin:{from:'home',to:'user'},returnToOrigin:origin,views:{user:{canGoBack:true,isNotificationRoot:true,back}}}),origin)
})
test('bottom-tab roots and a stale origin cannot navigate back',()=>{
 for(const tab of ['home','statistics','orders','products','ads','user'])assert.equal(resolveBackAction({tab,views:{},origin:{to:'other'},home}),null)
})
test('editing, horizontal tables, menus and multitouch do not swipe away a page',()=>{
 const base={canBack:true,single:true,overlay:false,blocked:false}
 for(const flags of [{canBack:false},{single:false},{overlay:true},{blocked:true}])assert.equal(canStartBackGesture({...base,...flags}),false)
 assert.equal(canStartBackGesture(base),true)
})
