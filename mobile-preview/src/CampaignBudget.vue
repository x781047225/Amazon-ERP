<script setup>
import {computed} from 'vue'
import AdAdjustmentValue from './AdAdjustmentValue.vue'
import Icon from './Icon.vue'
import {budgetAppearance} from './adDelivery.js'
import {budgetUsage} from './campaignCurrent.js'
import {money} from './live.js'
const props=defineProps({row:Object,currency:String,change:Object,disabled:Boolean})
defineEmits(['edit'])
const usage=computed(()=>budgetUsage(props.row))
const appearance=computed(()=>budgetAppearance(props.row))
const outOfBudget=computed(()=>appearance.value.tone==='danger')
const showProgress=computed(()=>usage.value&&!outOfBudget.value&&appearance.value.label!=='更新中'&&(!props.change||props.change.state==='failed'))
const reportNote=computed(()=>{
 const stamp=props.row.spend_updated_at
 const time=stamp?new Date(stamp).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'}):''
 const state=props.row.spend_status
 if(state==='failed')return '更新失败 · 上次报表 '+time
 if(state==='updating')return '更新中 · 上次报表 '+time
 return time?'报表同步于 '+time:'报表时间未知'
})
const tone=computed(()=>['PAUSED','ARCHIVED'].includes(props.row.state)?appearance.value.tone:showProgress.value?usage.value.tone:appearance.value.tone)
</script>
<template><button :class="['campaign-budget live-budget campaign-budget-card','budget-'+tone]" :disabled="disabled" @click="$emit('edit')">
 <span class="budget-main"><span class="budget-label">每日预算</span><small v-if="appearance.label" class="budget-state-inline" :class="'delivery-'+appearance.tone">{{outOfBudget?'亚马逊预算不足':appearance.label}}</small><AdAdjustmentValue :value="row.budget" :change="change" :currency="currency"/><Icon name="edit" :size="16"/></span>
 <span v-if="usage" class="budget-usage"><span>今日已报花费 <b>{{money(usage.spend,currency)}}</b></span><span v-if="showProgress">已报用量 {{Math.floor(usage.percent)}}%</span></span>
 <span v-if="showProgress" class="budget-progress" role="progressbar" aria-label="根据已同步花费计算的预算用量" :aria-valuenow="usage.bar" aria-valuemin="0" aria-valuemax="100"><span :style="{width:usage.bar+'%'}"/></span>
 <small v-if="usage" class="budget-updated">{{reportNote}}<span>花费可能延迟</span></small>
<small v-else class="budget-absent">{{row.spend_status==='updating'?'今日花费更新中':row.spend_status==='failed'?'今日花费更新失败，稍后重试':'今日花费暂无数据'}}</small>
</button></template>
