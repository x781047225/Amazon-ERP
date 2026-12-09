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
const tone=computed(()=>appearance.value.tone==='danger'||['PAUSED','ARCHIVED'].includes(props.row.state)?appearance.value.tone:usage.value?.tone||appearance.value.tone)
</script>
<template><button :class="['campaign-budget live-budget campaign-budget-card','budget-'+tone]" :disabled="disabled" @click="$emit('edit')">
 <span class="budget-main"><span class="budget-label">每日预算</span><small v-if="appearance.label" class="budget-state-inline">{{appearance.label}}</small><AdAdjustmentValue :value="row.budget" :change="change" :currency="currency"/><Icon name="edit" :size="16"/></span>
 <span v-if="usage" class="budget-usage"><span>今日花费 <b>{{money(usage.spend,currency)}}</b></span><span v-if="usage">剩余 {{money(usage.remaining,currency)}}</span></span>
 <span v-if="usage" class="budget-progress" role="progressbar" aria-label="今日预算使用比例" :aria-valuenow="usage.bar" aria-valuemin="0" aria-valuemax="100"><span :style="{width:usage.bar+'%'}"/></span>
 <small v-if="usage" class="budget-updated">{{row.spend_updated_at?'已同步 · '+new Date(row.spend_updated_at).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'}):'等待今日花费同步'}}<span v-if="usage">已用 {{usage.percent.toFixed(0)}}%</span></small>
<small v-else class="budget-absent">{{row.spend_status==='updating'?'今日花费更新中':row.spend_status==='failed'?'今日花费更新失败，稍后重试':'今日花费暂无数据'}}</small>
</button></template>
