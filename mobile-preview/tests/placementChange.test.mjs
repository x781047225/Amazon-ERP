import test from 'node:test'
import assert from 'node:assert/strict'
import {placementChange} from '../src/placementChange.js'
test('placement edits target only the selected adjustment, including zero',()=>{
 for(const field of ['placementTop','placementRest','placementProduct','placementBusiness']){
  assert.deepEqual(placementChange({placement_field:field,adjustment:20},'0'),{[field]:0})
  assert.deepEqual(placementChange({placement_field:field,adjustment:0},'900'),{[field]:900})
 }
})
test('reject missing, fractional, out of range, unchanged and unrelated fields',()=>{
 const row={placement_field:'placementRest',adjustment:10}
 for(const value of [null,undefined,'',' ','abc',-1,901,1.5,Infinity,10])assert.throws(()=>placementChange(row,value))
 assert.throws(()=>placementChange({placement_field:'state',adjustment:0},1))
})
