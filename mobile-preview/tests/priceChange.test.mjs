import test from 'node:test'
import assert from 'node:assert/strict'
import {priceChange} from '../src/priceChange.js'
const p={price:'10',currency:'GBP',fingerprint:'test',sale_price:null}
test('price-only updates preserve promotion; combined edits use one checked task',()=>{
 assert.deepEqual(priceChange(p,{price:'12',sale_price:''},'id'),{endpoint:'price-only',body:{request_id:'id',expected_currency:'GBP',expected_fingerprint:'test',price:'12.00'}})
 const existing={...p,sale_price:'8',sale_start:'2099-01-01T00:00:00Z',sale_end:'2099-01-09T00:00:00Z'}
 assert.equal(priceChange(existing,{price:'12',sale_price:'8',start:existing.sale_start,end:existing.sale_end},'id').endpoint,'price-only')
 const combined=priceChange(p,{price:'12',sale_price:'9',start:'2099-01-01T00:00:00Z',end:'2099-01-09T00:00:00Z'},'id')
 assert.equal(combined.endpoint,'promotion');assert.equal(combined.body.price,'12.00');assert.equal(combined.body.sale_price,'9.00');assert.equal(combined.body.sale_end,'2099-01-09T00:00:00.000Z')
})
test('reject invalid amounts, dates, unchanged prices and accidental removal',()=>{
 for(const value of ['NaN','0','-1','10.999'])assert.throws(()=>priceChange(p,{price:value},'id'))
 assert.throws(()=>priceChange(p,{price:'10',sale_price:''},'id'),/没有变化/)
 assert.throws(()=>priceChange({...p,sale_price:'8'},{price:'10',sale_price:''},'id'),/清除促销/)
 assert.throws(()=>priceChange(p,{price:'10',sale_price:'11',start:'2099-01-01',end:'2099-02-01'},'id'),/低于售价/)
 assert.throws(()=>priceChange(p,{price:'10',sale_price:'8',start:'2099-01-01',end:''},'id'),/日期/)
})
