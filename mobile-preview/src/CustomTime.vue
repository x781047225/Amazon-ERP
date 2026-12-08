<script setup>
import {computed} from 'vue'
import CustomSelect from './CustomSelect.vue'
const props=defineProps({modelValue:String,label:String}),emit=defineEmits(['update:modelValue'])
const hours=Array.from({length:24},(_,i)=>String(i).padStart(2,'0')),minutes=Array.from({length:60},(_,i)=>String(i).padStart(2,'0'))
const hour=computed({get:()=>props.modelValue?.slice(0,2)||'00',set:v=>emit('update:modelValue',v+':'+minute.value)}),minute=computed({get:()=>props.modelValue?.slice(3,5)||'00',set:v=>emit('update:modelValue',hour.value+':'+v)})
</script>
<template><div class="custom-time"><CustomSelect v-model="hour" :options="hours.map(v=>({value:v,label:v}))" :aria-label="label+'小时'"/><span>:</span><CustomSelect v-model="minute" :options="minutes.map(v=>({value:v,label:v}))" :aria-label="label+'分钟'"/></div></template>
