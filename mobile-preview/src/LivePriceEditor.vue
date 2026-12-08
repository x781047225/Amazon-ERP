<script setup>
import MobileSheet from './MobileSheet.vue'
import AdValueEditor from './AdValueEditor.vue'
import NumericKeypad from './NumericKeypad.vue'
import {ref,onMounted,onBeforeUnmount} from 'vue'
import {mobileApi} from './mobileApi.js'
import {status} from './live.js'
import DateFilter from './DateFilter.vue'
import CustomTime from './CustomTime.vue'
import {priceChangeFromDraft} from './priceChange.js'
const props=defineProps({listing:Object,initialField:{type:String,default:'price'}});const emit=defineEmits(['close','changed'])
const pricing=ref(null),busy=ref(true),error=ref(''),job=ref(null),form=ref({price:'',sale_price:'',start:'',end:''})
const activeField=ref(props.initialField==='sale_price'?'sale_price':'price')
const dates=ref({mode:'自定义'}),startTime=ref('00:00'),endTime=ref('00:00'),showTime=ref(false)
const requestId=crypto.randomUUID();let timer,alive=true
const local=v=>{const d=new Date(v);return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16)}
onMounted(async()=>{try{const p=await mobileApi(`/listings/${props.listing.id}/price`);if(!alive)return;pricing.value=p;const a=p.sale_start?local(p.sale_start):'',b=p.sale_end?local(p.sale_end):'';form.value={price:'',sale_price:'',start:a,end:b};dates.value={mode:'自定义',start:a.slice(0,10),end:b.slice(0,10)};if(a)startTime.value=a.slice(11);if(b)endTime.value=b.slice(11)}catch(e){if(alive)error.value=e.message}finally{if(alive)busy.value=false}})
onBeforeUnmount(()=>{alive=false;clearTimeout(timer)})
function validatePromotionDates(range){
 const start=new Date(range.start+'T'+startTime.value).getTime(),end=new Date(range.end+'T'+endTime.value).getTime()
 if(!Number.isFinite(start)||!Number.isFinite(end)||end<=start)return '结束时间需晚于开始时间，请重新选择结束日期'
 if(end<=Date.now())return '结束时间需晚于当前时间，请重新选择结束日期'
 return ''
}
function close(){if(!busy.value)emit('close')}
async function poll(){try{const value=await mobileApi(`/listings/${props.listing.id}/price/jobs/${requestId}`);if(!alive)return;job.value=value;if(['queued','submitting'].includes(value.status))timer=setTimeout(poll,3000);else emit('changed')}catch(e){if(alive)error.value=e.message}}
async function submit(){if(busy.value||job.value||!pricing.value?.editable)return;error.value='';try{const change=priceChangeFromDraft(pricing.value,{...form.value,start:dates.value.start?dates.value.start+'T'+startTime.value:'',end:dates.value.end?dates.value.end+'T'+endTime.value:''},requestId);busy.value=true;const result=await mobileApi(`/listings/${props.listing.id}/${change.endpoint}/queue`,change.body);if(!alive)return;job.value=result;poll()}catch(e){if(alive)error.value=e.message}finally{if(alive)busy.value=false}}
</script>
<template>
<MobileSheet compact label="调整商品价格" @close="close">
 <div class="live-row"><h2>调整价格</h2><button :disabled="busy" @click="close" aria-label="关闭调价">×</button></div>
 <p class="live-muted price-product" :title="listing.sku">{{listing.sku}} · {{pricing?.currency}}</p>
 <form @submit.prevent="submit">
  <div class="mobile-edit-body">
   <fieldset class="price-fields" v-if="!job" :disabled="busy||!pricing?.editable">
    <AdValueEditor compact v-model="form.price" :original="pricing?.price" :currency="pricing?.currency" label="售价" placeholder="输入新价" :editing="activeField==='price'" @edit="activeField='price'" @done="activeField=null"/>
    <AdValueEditor compact v-model="form.sale_price" :original="pricing?.sale_price" :currency="pricing?.currency" label="促销价" empty-original="未设置" placeholder="输入新价" :editing="activeField==='sale_price'" @edit="activeField='sale_price'" @done="activeField=null"/>
    <div class="price-dates-row"><span>促销日期</span><DateFilter v-model="dates" label="促销" custom-only auto-apply :validate-range="validatePromotionDates" :trigger-label="dates.start&&dates.end?dates.start+' 至 '+dates.end:'选择日期'"/></div>
    <button class="price-time-toggle" type="button" :aria-expanded="showTime" @click="showTime=!showTime;activeField=null">{{startTime}} — {{endTime}} · {{showTime?'收起时间':'修改时间'}}</button>
    <div v-if="showTime" class="price-time-fields"><label>开始时间<CustomTime v-model="startTime" label="开始时间"/></label><label>结束时间<CustomTime v-model="endTime" label="结束时间"/></label><small>按设备时区</small></div>
    <p class="price-hint">留空保持原价</p>
   </fieldset>
   <div v-else class="live-result"><b>{{status(job.status)}}</b><p>{{job.message}}</p></div>
   <p v-if="busy&&!job" class="live-muted">正在处理…</p><p v-if="pricing&&!pricing.editable" class="live-error">价格资料不完整，请先在ERP同步商品。</p><p v-if="error" class="live-error" role="alert">{{error}}</p>
  </div>
  <footer class="mobile-edit-footer">
   <template v-if="!job&&pricing?.editable&&activeField"><p class="price-keypad-label" role="status">正在输入：新{{activeField==='price'?'售价':'促销价'}}（{{pricing.currency}}）</p><NumericKeypad v-model="form[activeField]" :disabled="busy" @done="activeField=null"/></template>
   <button v-if="!job" type="submit" class="mobile-primary" :disabled="busy||!pricing?.editable">提交修改</button><button v-else type="button" class="mobile-primary" @click="close">关闭</button>
  </footer>
 </form>
</MobileSheet>
</template>
<style scoped>
.price-product{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;margin:0 0 8px}
.price-fields :deep(.ad-value-comparison.compact){grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-top:10px;align-items:center}
.price-fields :deep(.ad-value-original){display:flex;align-items:center;gap:8px;min-width:0}
.price-fields :deep(.ad-value-original>span){flex-shrink:0;color:#617c69}
.price-fields :deep(.ad-value-original output){background:none;border:0;padding:0;margin:0;min-height:44px;font-size:16px;font-weight:600;width:auto}
.price-fields :deep(.ad-value-new){display:flex;align-items:center;gap:8px}
.price-fields :deep(.ad-value-new)::before{content:'→';color:#97a69b;font-size:14px}
.price-fields :deep(.ad-value-entry){min-height:44px;padding:10px;margin:0;font-size:16px}
.price-fields :deep(.ad-value-difference){margin:4px 0 0;text-align:right;font-size:11px}
.price-dates-row{display:flex;align-items:center;gap:10px;margin-top:12px;font-size:12px;color:#617c69}
.price-dates-row>span{flex-shrink:0}
.price-dates-row :deep(.date-filter){flex:1;min-width:0}
.price-dates-row :deep(.date-trigger){width:100%;min-height:44px;height:auto;padding:8px;font-size:12px;line-height:1.4}
.price-time-toggle{display:block;width:100%;min-height:36px;text-align:right;color:#53735c;font-size:12px}
.price-time-fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px 12px}
.price-time-fields label{margin:0;font-size:12px;color:#789378}
.price-time-fields small{grid-column:1/-1;color:#8a9b8e;font-size:11px}
.price-hint{margin:4px 0 0;font-size:11px;color:#8a9b8e}
.price-keypad-label{font-size:12px;color:#53735c;margin:0 0 4px}
</style>
