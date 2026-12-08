import test from 'node:test'
import assert from 'node:assert/strict'
import {pullGesture} from '../src/pullGesture.js'
test('pull refresh requires the top and a deliberate downward drag',()=>{const g=pullGesture();g.start(0,0,false);assert.equal(g.move(0,200),0);assert.equal(g.end(),false);g.start(0,0,true);assert.equal(g.move(0,100),50);assert.equal(g.end(),false);g.start(0,0,true);assert.equal(g.move(0,150),75);assert.equal(g.end(),true);assert.equal(g.end(),false)})
test('horizontal, upward, multi-touch and cancelled gestures never refresh',()=>{const g=pullGesture();for(const [x,y,eligible] of [[100,40,true],[0,-20,true],[0,180,false]]){g.start(0,0,true);assert.equal(g.move(x,y,eligible),0);assert.equal(g.end(),false)}g.start(0,0,true);g.move(0,180);g.cancel();assert.equal(g.end(),false)})
