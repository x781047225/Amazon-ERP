<script setup>
import {computed} from 'vue'
import {num,countries} from './live.js'
const props=defineProps({context:Object});defineEmits(['back'])
const rows=computed(()=>[...new Set([...props.context.scope.markets,...Object.keys(props.context.product.country_units||{})])].map(m=>({market:m,units:props.context.product.country_units?.[m]||0})).sort((a,b)=>b.units-a.units||a.market.localeCompare(b.market)))
const total=computed(()=>rows.value.reduce((n,r)=>n+r.units,0))
</script>
<template><button class="live-back" @click="$emit('back')">‹ 返回畅销榜</button><section class="card country-sales-detail" data-testid="country-sales"><div class="product-row"><img v-if="context.product.image_url" :src="context.product.image_url" alt=""/><div><h3>{{context.product.asin}}</h3><small>{{context.product.title}}</small><small>{{context.scope.stores.join(' / ')}} · {{context.range.mode==='自定义'?context.range.start+' — '+context.range.end:context.range.mode}}</small></div></div><div class="country-sales-total"><small>合计销量</small><b>{{num(total)}} <small>件</small></b></div><h3>各国销量</h3><div v-for="r in rows" :key="r.market" class="country-sales-row"><span>{{countries[r.market]||r.market}}</span><span class="country-sales-track"><i :style="{width:(total?r.units/total*100:0)+'%'}"></i></span><b>{{num(r.units)}} <small>件</small></b></div></section></template>
