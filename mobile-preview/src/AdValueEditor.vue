<script setup>
import {computed} from 'vue'
import {numericEntry} from './numericEntry.js'
import {money,num} from './live.js'
const props=defineProps({modelValue:[String,Number],original:[String,Number],currency:String,type:String,editing:Boolean})
const emit=defineEmits(['update:modelValue','edit','done'])
function keydown(event){
 if(event.ctrlKey||event.metaKey||event.altKey)return
 if(/^[0-9.]$/.test(event.key)||event.key==='Backspace'||event.key==='Delete'){
  event.preventDefault();emit('edit');emit('update:modelValue',numericEntry(props.modelValue,event.key==='Delete'?'clear':event.key,percent.value))
 }else if(event.key==='Enter'){event.preventDefault();emit('done')}
}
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
<template><div class="ad-value-comparison"><div class="ad-value-original"><span>当前{{name}}</span><output>{{original==null?'—':format(original)}}</output></div><div class="ad-value-new"><span>新{{name}}（{{percent?'%':currency}}）</span><button type="button" class="ad-value-entry" :class="{editing}" :aria-label="'新'+name+'：'+(modelValue||'未填写')+'，点击输入'" :aria-expanded="editing" @click="emit('edit')" @keydown="keydown"><span v-if="String(modelValue??'')">{{modelValue}}</span><span v-else class="ad-value-placeholder">请输入新{{name}}</span></button></div></div><p v-if="difference" class="ad-value-difference" role="status">{{difference}}</p></template>
