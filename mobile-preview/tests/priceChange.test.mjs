import test from 'node:test'
import assert from 'node:assert/strict'
import {priceChange,priceChangeFromDraft} from '../src/priceChange.js'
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

test('separate drafts preserve untouched originals and never clear a promotion',()=>{
 const existing={...p,sale_price:'8',sale_start:'2099-01-01T00:00:00Z',sale_end:'2099-01-09T00:00:00Z'}
 const dates={start:existing.sale_start,end:existing.sale_end}
 const priceOnly=priceChangeFromDraft(existing,{...dates,price:'12',sale_price:''},'draft')
 assert.equal(priceOnly.endpoint,'price-only');assert.equal(priceOnly.body.price,'12.00')
 const saleOnly=priceChangeFromDraft(existing,{...dates,price:'',sale_price:'7.50'},'draft')
 assert.equal(saleOnly.endpoint,'promotion');assert.equal(saleOnly.body.price,'10.00');assert.equal(saleOnly.body.sale_price,'7.50')
 assert.throws(()=>priceChangeFromDraft(existing,{...dates,price:'',sale_price:''},'draft'),/没有变化/)
 assert.throws(()=>priceChangeFromDraft(existing,{...dates,price:'',sale_price:'11'},'draft'),/低于售价/)
 const datesOnly=priceChangeFromDraft(existing,{price:'',sale_price:'',start:dates.start,end:'2099-02-01'},'draft')
 assert.equal(datesOnly.body.sale_price,'8.00');assert.equal(datesOnly.body.price,'10.00')
 assert.equal(existing.price,'10');assert.equal(existing.sale_price,'8')
})
