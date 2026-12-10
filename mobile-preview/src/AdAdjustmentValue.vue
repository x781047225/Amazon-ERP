<script setup>
import {computed} from 'vue'
import {money,num} from './live.js'
const props=defineProps({value:[Number,String],currency:String,emptyLabel:String,percent:Boolean,change:Object})
const transitioning=computed(()=>['pending','uncertain'].includes(props.change?.state))
const format=value=>value==null&&props.emptyLabel?props.emptyLabel:props.percent?num(value)+'%':money(value,props.currency)
</script>
<template><span class="ad-adjustment-value" :class="change?.state" aria-live="polite"><span v-if="transitioning" class="ad-adjustment-transition"><b>{{format(change.before)}}</b><span class="ad-adjustment-arrow">调整至</span><b>{{format(change.after)}}</b></span><b v-else class="ad-current-value">{{format(change?.state==='success'?change.after:value)}}</b><small v-if="transitioning">{{change.state==='pending'?(change.label||'调整中'):'结果待确认'}}</small><small v-else-if="change?.state==='failed'" :title="change.message">调整失败</small></span></template>
