<script setup>
const props=defineProps({items:Array,currency:String,range:Object})
function format(item){if(item.value===null||!Number.isFinite(item.value))return '—';if(item.type==='money')return props.currency+item.value.toLocaleString('en-GB',{minimumFractionDigits:2,maximumFractionDigits:2});if(item.type==='rate')return item.value.toFixed(2)+'%';return item.value.toLocaleString('en-GB',{maximumFractionDigits:2})}
function delta(item){if(item.value===null||item.previous===null||item.previous===0)return null;return (item.value-item.previous)/Math.abs(item.previous)*100}
</script>
<template><div class="ad-metric-cards"><div v-for="item in items" :key="item.label" class="ad-metric-card" :title="item.description"><small>{{item.label}}</small><b>{{format(item)}}</b><div class="metric-comparison"><span>环比</span><strong v-if="delta(item)!==null" :class="delta(item)>0?'increase':delta(item)<0?'decrease':'unchanged'">{{delta(item)>0?'+':''}}{{delta(item).toFixed(2)}}%</strong><strong v-else class="unchanged">—</strong></div></div></div></template>
