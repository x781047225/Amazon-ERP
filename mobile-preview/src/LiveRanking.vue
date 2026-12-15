<script setup>
import {orderedCountries} from '../../frontend/src/countryOrder.ts'

import CountryFlag from './CountryFlag.vue'
import {ref,computed,watch} from 'vue'
import {resource,query,dateParams,countries,num,money} from './live.js'
import {useInfiniteRows} from './useInfiniteRows.js'
import CustomSelect from './CustomSelect.vue'
import MultiFilter from './MultiFilter.vue'
import DateFilter from './DateFilter.vue'
import Icon from './Icon.vue'
const props=defineProps({user:Object,markets:Array,context:Object,active:Boolean,scrollContainer:Object})
const shops=ref([]),selectedMarkets=ref([]),range=ref({mode:'近30天'}),dimension=ref('asin'),metric=ref('units'),currency=ref('GBP'),page=ref(1)
watch(()=>props.context,c=>{if(!c)return;shops.value=[...c.scope.stores];selectedMarkets.value=[...c.scope.markets];range.value={...c.range};metric.value=c.metric==='销售额'?'sales':'units';currency.value=c.scope.currency;dimension.value='asin'},{immediate:true})
const filterKey=computed(()=>JSON.stringify([shops.value,selectedMarkets.value,range.value,dimension.value,metric.value,currency.value]))
const {data,busy,error,reload}=resource(()=>shops.value.length&&selectedMarkets.value.length?'/mobile/ranking?'+query({stores:shops.value,markets:selectedMarkets.value,...dateParams(range.value),dimension:dimension.value,metric:metric.value,currency:currency.value,page:page.value}):null,{preserveOnChange:true})
const {rows,sentinel,hasMore}=useInfiniteRows({data,busy,error,page,filterKey,active:computed(()=>props.active),root:computed(()=>props.scrollContainer),key:r=>r.key})
const dimensionName=computed(()=>({asin:'ASIN',parent:'父ASIN',store:'店铺'})[dimension.value])
</script>
<template><div class="ranking-filters"><MultiFilter v-model="shops" :options="user.stores.map(s=>({value:s,label:s}))" label="畅销榜店铺" all-label="所有店铺"/><MultiFilter v-model="selectedMarkets" :options="orderedCountries(markets).map(m=>({value:m,label:countries[m]||m}))" label="畅销榜国家" all-label="所有国家"/><DateFilter months v-model="range" label="畅销榜"/></div><div class="ranking-options"><CustomSelect compact v-model="dimension" aria-label="畅销榜维度" :options="[{value:'asin',label:'ASIN'},{value:'parent',label:'父ASIN'},{value:'store',label:'店铺'}]"/><CustomSelect compact v-model="metric" aria-label="畅销榜指标" :options="[{value:'units',label:'销量'},{value:'sales',label:'销售额'}]"/><span>{{metric==='sales'?currency+' · ':''}}降序</span></div><p v-if="error" class="live-error">{{error}} <button @click="reload">重试</button></p><p v-if="busy&&!rows.length" class="live-empty">正在加载畅销榜…</p><p v-else-if="!error&&!rows.length" class="live-empty">暂无符合条件的数据</p><section v-if="rows.length" class="card stats-ranking full-ranking"><article v-for="(r,i) in rows" :key="r.key" class="stats-row"><div class="stats-row-main"><div class="rank-art"><img v-if="r.image_url" :src="r.image_url" alt=""/><Icon v-else :name="dimension==='store'?'home':'box'" :size="35"/><span>{{i+1}}</span></div><div class="stats-info"><h3>{{r.name}}</h3><p><CountryFlag :country="r.marketplace"/>{{countries[r.marketplace]||r.marketplace}}<template v-if="dimension!=='store'"> · {{r.stores.join('、')}}</template></p><small v-if="dimension==='parent'">{{r.parent_missing?'未同步父级，按子ASIN单列':r.child_count+' 个子ASIN'}}</small><small v-else-if="dimension==='store'">{{r.child_count}} 个ASIN</small><small v-else class="ranking-title">{{r.title}}</small></div><div class="stats-numbers"><b>{{metric==='units'?num(r.units):money(r.sales,currency)}}</b><small>{{metric==='units'?'销量':'销售额'}}</small><small v-if="metric==='sales'&&(r.estimated||r.sales_partial)">{{r.sales_partial?'已知部分': '含预估'}}</small></div></div></article></section><div ref="sentinel" class="infinite-sentinel" role="status">{{busy&&rows.length?'正在加载更多…':rows.length&&!hasMore?'已显示全部':''}}</div><p class="footnote">按{{dimensionName}}和国家统计{{metric==='units'?'销量':'销售额'}}<template v-if="metric==='sales'">；缺失订单金额按售价预估</template>。</p></template>
