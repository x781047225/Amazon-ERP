<script setup>
import MobileSheet from './MobileSheet.vue'
import {ref,onMounted,onBeforeUnmount} from 'vue'
import {mobileApi} from './mobileApi.js'
import {status} from './live.js'
import DateFilter from './DateFilter.vue'
import CustomTime from './CustomTime.vue'
import {priceChange} from './priceChange.js'
const props=defineProps({listing:Object});const emit=defineEmits(['close','changed'])
const pricing=ref(null),busy=ref(true),error=ref(''),job=ref(null),form=ref({price:'',sale_price:'',start:'',end:''})
const dates=ref({mode:'自定义'}),startTime=ref('00:00'),endTime=ref('23:59')
const requestId=crypto.randomUUID();let timer,alive=true
const local=v=>{const d=new Date(v);return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16)}
onMounted(async()=>{try{const p=await mobileApi(`/listings/${props.listing.id}/price`);if(!alive)return;pricing.value=p;const a=p.sale_start?local(p.sale_start):'',b=p.sale_end?local(p.sale_end):'';form.value={price:p.price??'',sale_price:p.sale_price??'',start:a,end:b};dates.value={mode:'自定义',start:a.slice(0,10),end:b.slice(0,10)};if(a)startTime.value=a.slice(11);if(b)endTime.value=b.slice(11)}catch(e){if(alive)error.value=e.message}finally{if(alive)busy.value=false}})
onBeforeUnmount(()=>{alive=false;clearTimeout(timer)})
function close(){if(!busy.value)emit('close')}
async function poll(){try{const value=await mobileApi(`/listings/${props.listing.id}/price/jobs/${requestId}`);if(!alive)return;job.value=value;if(['queued','submitting'].includes(value.status))timer=setTimeout(poll,3000);else emit('changed')}catch(e){if(alive)error.value=e.message}}
async function submit(){if(busy.value||job.value||!pricing.value?.editable)return;error.value='';try{const change=priceChange(pricing.value,{...form.value,start:dates.value.start?dates.value.start+'T'+startTime.value:'',end:dates.value.end?dates.value.end+'T'+endTime.value:''},requestId);busy.value=true;const result=await mobileApi(`/listings/${props.listing.id}/${change.endpoint}/queue`,change.body);if(!alive)return;job.value=result;poll()}catch(e){if(alive)error.value=e.message}finally{if(alive)busy.value=false}}
</script>
<template><MobileSheet label="调整商品价格" @close="close"><div class="live-row"><h2>调整价格</h2><button :disabled="busy" @click="close" aria-label="关闭调价">×</button></div><p class="live-muted">{{listing.store}} · {{listing.sku}} · {{pricing?.currency}}</p><form @submit.prevent="submit"><div class="mobile-edit-body"><fieldset v-if="!job" :disabled="busy||!pricing?.editable"><label>售价<input v-model="form.price" type="number" step="0.01" min="0.01" required/></label><label>促销价<input v-model="form.sale_price" type="number" step="0.01" min="0.01" placeholder="未设置"/></label><div class="live-price-dates"><span>促销日期</span><DateFilter v-model="dates" label="促销" custom-only/><p class="live-muted">{{dates.start||'开始日期'}} — {{dates.end||'结束日期'}}</p><div class="live-row"><label>开始时间<CustomTime v-model="startTime" label="开始时间"/></label><label>结束时间<CustomTime v-model="endTime" label="结束时间"/></label></div><small class="live-muted">时间按当前设备时区</small></div></fieldset><div v-else class="live-result"><b>{{status(job.status)}}</b><p>{{job.message}}</p></div><p v-if="busy&&!job" class="live-muted">正在处理…</p><p v-if="pricing&&!pricing.editable" class="live-error">价格资料不完整，请先在ERP同步商品。</p><p v-if="error" class="live-error" role="alert">{{error}}</p><p class="live-muted">提交后由后台执行，操作记录标记为移动端。</p></div><footer class="mobile-edit-footer"><button v-if="!job" type="submit" class="mobile-primary" :disabled="busy||!pricing?.editable">提交修改</button><button v-else type="button" class="mobile-primary" @click="close">关闭</button></footer></form></MobileSheet></template>
