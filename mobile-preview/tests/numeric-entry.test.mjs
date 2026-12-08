import test from 'node:test'
import assert from 'node:assert/strict'
import {numericEntry,validAdAmount} from '../src/numericEntry.js'
test('decimal keypad preserves partial input, handles deletion and rejects extra precision',()=>{
 let value=''
 for(const key of ['.','3','5','.','9'])value=numericEntry(value,key)
 assert.equal(value,'0.35')
 value=numericEntry(value,'Backspace');assert.equal(value,'0.3')
 assert.equal(numericEntry(value,'clear'),'')
 assert.equal(numericEntry('0','4'),'4')
 assert.equal(numericEntry('','Backspace'),'')
 for(const key of ['e','-','+','x'])assert.equal(numericEntry('1',key),'1')
})
test('placement input has no decimals and amount validation retains currency constraints',()=>{
 assert.equal(numericEntry('30','.',true),'30')
 assert.equal(numericEntry('90','0',true),'900')
 assert.equal(numericEntry('900','1',true),'900')
 for(const value of ['',0,'0.00','-1','Infinity','1e2','0.001','x'])assert.equal(validAdAmount(value),false)
 for(const value of ['0.01','0.35','10','10.','10.50'])assert.equal(validAdAmount(value),true)
})
