import test from 'node:test'
import assert from 'node:assert/strict'
import {edgeBackGesture} from '../src/edgeBackGesture.js'
test('edge swipe accepts a shorter drag and natural thumb arc exactly once',()=>{
 const g=edgeBackGesture({now:()=>1000});g.start(50,100,0,true);g.move(62,102);g.move(110,140);assert.equal(g.end(),true);assert.equal(g.end(),false)
 g.start(200,100,0,true);g.move(300,100);assert.equal(g.end(),false)
})
test('short quick flick and final changedTouches position count, a slow short drag does not',()=>{
 let time=0;const g=edgeBackGesture({now:()=>time});g.start(10,100,0,true);time=65;assert.equal(g.end(40,104),true)
 g.start(10,100,0,true);time+=500;assert.equal(g.end(40,104),false)
 g.start(10,100,0,true);time+=500;assert.equal(g.end(60,110),true)
})
test('vertical scrolling stays vertical even if the finger later moves right',()=>{
 const g=edgeBackGesture();g.start(12,100,0,true);assert.equal(g.move(14,105),0);assert.equal(g.move(16,118),0);g.move(120,130);assert.equal(g.end(),false)
})
test('multiple fingers, cancellation, reversed drag and blocked starts do not return',()=>{
 for(const eligible of [true,false]){const g=edgeBackGesture();g.start(10,100,0,eligible);g.move(70,100,false);assert.equal(g.end(),false)}
 const g=edgeBackGesture();g.start(10,100,0,true);g.move(80,100);g.cancel();assert.equal(g.end(),false)
 g.start(10,100,0,true);g.move(90,100);g.move(20,100);assert.equal(g.end(),false)
 g.start(10,100,0,false);g.move(90,100);assert.equal(g.end(),false)
})
test('edge coordinates are relative to the phone, not the browser window',()=>{
 const g=edgeBackGesture();g.start(350,100,300,true);g.move(410,110);assert.equal(g.end(),true)
 g.start(290,100,300,true);g.move(410,110);assert.equal(g.end(),false)
})
