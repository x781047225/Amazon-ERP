<script setup lang="ts">
import {computed} from 'vue'
const props=defineProps<{modelValue:string,end?:boolean,halfHourly?:boolean,label:string}>()
const emit=defineEmits<{ 'update:modelValue':[value:string] }>()
const options=computed(()=>{
 const step=props.halfHourly?30:15
 const values=Array.from({length:1440/step},(_,i)=>`${String(Math.floor(i*step/60)).padStart(2,'0')}:${String(i*step%60).padStart(2,'0')}`)
 if(props.end)values.push('24:00')
 return values
})
</script>
<template><el-select :model-value="modelValue" @update:model-value="(v:string)=>emit('update:modelValue',v)" :aria-label="label" placeholder="选择时间" style="width:90px"><el-option v-if="modelValue&&!options.includes(modelValue)" :value="modelValue" :label="modelValue+(halfHourly?'（请选择整点或半点）':'')" disabled/><el-option v-for="value in options" :key="value" :value="value" :label="value"/></el-select></template>
