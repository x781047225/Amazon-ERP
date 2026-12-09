<script setup lang="ts">
import {computed} from 'vue'
const props=defineProps<{modelValue?:string}>()
const emit=defineEmits<{(e:'update:modelValue',value:string):void,(e:'change',value:string):void}>()
const selected=computed({get:()=>(props.modelValue||'').split(',').filter(Boolean),set:(values:string[])=>emit('update:modelValue',[...new Set(values)].join(','))})
</script>
<template><el-select class="erp-multi-filter" v-model="selected" multiple clearable collapse-tags collapse-tags-tooltip :max-collapse-tags="1" @change="(values:string[])=>emit('change',values.join(','))"><slot/></el-select></template>
