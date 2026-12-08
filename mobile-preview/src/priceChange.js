export function priceChange(pricing,form,requestId){
 const amount=value=>{const text=String(value??'').trim();if(!/^\d+(\.\d{1,2})?$/.test(text)||Number(text)<=0||Number(text)>9999999.99)throw new Error('金额必须大于0，最多两位小数');return Number(text).toFixed(2)}
 const price=amount(form.price),base={request_id:requestId,expected_currency:pricing.currency,expected_fingerprint:pricing.fingerprint}
 const saleText=String(form.sale_price??'').trim(),oldSale=pricing.sale_price==null?'':amount(pricing.sale_price)
 const stamp=value=>value?new Date(value).getTime():null
 const sameTime=(a,b)=>a==null&&b==null||Number.isFinite(stamp(a))&&Number.isFinite(stamp(b))&&Math.floor(stamp(a)/60000)===Math.floor(stamp(b)/60000)
 const sale=saleText?amount(saleText):''
 const promoChanged=sale!==oldSale||sale&&(!sameTime(form.start,pricing.sale_start)||!sameTime(form.end,pricing.sale_end))
 if(!promoChanged){if(pricing.price!=null&&price===amount(pricing.price))throw new Error('价格没有变化');return {endpoint:'price-only',body:{...base,price}}}
 if(!sale)throw new Error('请填写促销价；此弹窗不执行清除促销')
 if(Number(sale)>=Number(price))throw new Error('促销价必须低于售价')
 const start=stamp(form.start),end=stamp(form.end)
 if(!Number.isFinite(start)||!Number.isFinite(end)||!form.start||!form.end||start>=end||end<=Date.now())throw new Error('请选择有效促销日期，结束时间需晚于开始时间和当前时间')
 return {endpoint:'promotion',body:{...base,price,sale_price:sale,sale_start:new Date(start).toISOString(),sale_end:new Date(end).toISOString()}}
}

// Separate blank drafts mean "keep the original", never remove a promotion.
export function priceChangeFromDraft(pricing,draft,requestId){
 const keep=(value,original)=>String(value??'').trim()===''?(original??''):value
 return priceChange(pricing,{...draft,price:keep(draft.price,pricing.price),sale_price:keep(draft.sale_price,pricing.sale_price)},requestId)
}
