<script setup>
import {computed,ref,onMounted} from 'vue'
import {money,num} from './live.js'
const props=defineProps({modelValue:[String,Number],original:[String,Number],currency:String,type:String})
const emit=defineEmits(['update:modelValue'])
const input=ref(null)
// Mount runs in the edit button's update microtask; avoid timers that lose iOS user activation.
onMounted(()=>input.value?.focus({preventScroll:true}))
const percent=computed(()=>props.type==='placement')
const name=computed(()=>props.type==='budget'?'每日预算':percent.value?'竞价调整':'竞价')
const format=value=>percent.value?num(value)+'%':money(value,props.currency)
const difference=computed(()=>{
 if(props.original==null||props.original===''||props.modelValue==null||String(props.modelValue).trim()==='')return ''
 const before=Number(props.original),after=Number(props.modelValue)
 if(!Number.isFinite(before)||!Number.isFinite(after)||after<0||(!percent.value&&after===0))return ''
 const delta=Math.round((after-before)*100)/100
 return !delta?'与当前值相同':(delta>0?'增加 ':'减少 ')+(percent.value?num(Math.abs(delta))+' 个百分点':money(Math.abs(delta),props.currency))
})
</script>
<template><div class="ad-value-comparison"><div class="ad-value-original"><span>当前{{name}}</span><output>{{original==null?'—':format(original)}}</output></div><label class="ad-value-new">新{{name}}（{{percent?'%':currency}}）<input ref="input" enterkeyhint="done" autocomplete="off" @keydown.enter.prevent="$event.target.blur()" :value="modelValue" @input="emit('update:modelValue',$event.target.value)" :aria-label="'新'+name" :placeholder="'请输入新'+name" type="number" :min="percent?0:0.01" :max="percent?900:undefined" :step="percent?1:0.01" :inputmode="percent?'numeric':'decimal'" required/></label></div><p v-if="difference" class="ad-value-difference" role="status">{{difference}}</p></template>
