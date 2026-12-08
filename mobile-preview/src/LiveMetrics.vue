<script setup>
import {money,num,pct} from './live.js'
defineProps({metrics:Object,currency:String,summary:Boolean,ready:{type:Boolean,default:true}})
</script>
<template><div :class="summary?'live-four':'live-nine'"><template v-if="summary"><div v-for="[label,key,format] in [['花费','cost',money],['点击','clicks',num],['ACOS','acos',pct],['销售额','sales',money]]" :key="key"><small>{{label}}</small><b>{{format(ready?(key==='cvr'?(metrics?.clicks?metrics.purchases/metrics.clicks*100:null):metrics?.[key]):null,currency)}}</b></div></template><template v-else><div v-for="[label,key,format] in [['点击量','clicks',num],['花费','cost',money],['广告订单','purchases',num],['曝光','impressions',num],['CPC','cpc',money],['销售额','sales',money],['CTR','ctr',pct],['ACOS','acos',pct],['CVR','cvr',pct]]" :key="key"><small>{{label}}</small><b>{{format(ready?(key==='cvr'?(metrics?.clicks?metrics.purchases/metrics.clicks*100:null):metrics?.[key]):null,currency)}}</b></div></template></div></template>
