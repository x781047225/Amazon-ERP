<script setup lang="ts">
import {computed} from 'vue'
import type {EditField,EditorSchema} from './listingTypes'
import ListingEditorNode from './ListingEditorNode.vue'
import ListingFieldHelp from './ListingFieldHelp.vue'
import {cloneValue,emptyValue,sameValue} from './listingEditorValues'
const props=defineProps<{field:EditField,modelValue:any[],baseline:any[],disabled:boolean}>()
const emit=defineEmits<{'update:modelValue':[value:any[]],submit:[path:string]}>()
const entries=computed(()=>props.modelValue.length?props.modelValue:[emptyValue(props.field.schema?.items||{})])
const prices=[['our_price','日常售价'],['discounted_price','促销价'],['minimum_seller_allowed_price','最低允许售价'],['maximum_seller_allowed_price','最高允许售价']]
const advanced=computed(()=>Object.fromEntries(Object.entries(props.field.schema?.items?.properties||{}).filter(([k,v])=>!['marketplace_id','audience','currency',...prices.map(p=>p[0])].includes(k)&&!v.hidden)))
function schema(i:number):EditorSchema{return props.field.schema?.itemSchemas?.[i]||props.field.schema?.items||{}}
function update(i:number,key:string,value:any){const all=cloneValue(props.modelValue);const entry=all[i]||emptyValue(schema(i))||{};if(value===undefined)delete entry[key];else entry[key]=value;all[i]=entry;emit('update:modelValue',all)}
function priceSchema(i:number,key:string){const n=schema(i).properties?.[key]?.items?.properties?.schedule?.items||{};return {...n,properties:Object.fromEntries([...new Set(['value_with_tax','start_at','end_at',...Object.keys(n.properties||{})])].filter(k=>n.properties?.[k]).map(k=>[k,n.properties![k]!]))}}
function schedules(i:number,key:string):any[]{return props.modelValue[i]?.[key]?.[0]?.schedule||[emptyValue(priceSchema(i,key))||{}]}
function updatePrice(i:number,key:string,j:number,value:any){const blocks=cloneValue(props.modelValue[i]?.[key]||[emptyValue(schema(i).properties?.[key]?.items||{})||{}]);blocks[0].schedule=[...(blocks[0].schedule||[])];blocks[0].schedule[j]=value;update(i,key,blocks)}
function remove(i:number){emit('update:modelValue',props.modelValue.filter((_,j)=>i!==j))}
function add(){emit('update:modelValue',[...props.modelValue,emptyValue(props.field.schema?.items||{})||{}])}
</script>
<template>
 <section class="offer-editor" data-field="purchasable_offer">
  <header><h3>售价与促销计划<span v-if="field.required" class="required"> *</span><ListingFieldHelp :text="[field.description,'普通买家与企业买家分别设置。金额为所选币种的含税价格；时间按北京时间（UTC+8）显示。'].filter(Boolean).join('\n')"/></h3><el-button v-if="!sameValue(modelValue,baseline)" link :disabled="disabled" @click="emit('update:modelValue',cloneValue(baseline))">撤销报价修改</el-button></header>
  <article v-for="(entry,i) in entries" :key="i">
   <header><h4>{{entry?.audience==='B2B'?'企业买家报价':entry?.audience==='ALL'?'普通买家报价':'新增报价'}} <small>{{entry?.currency}}</small></h4><el-button v-if="modelValue.length" link :disabled="disabled" @click="remove(i)">删除此报价</el-button></header>
   <div class="offer-meta"><div v-for="key in ['audience','currency']" :key="key"><label>{{key==='audience'?'买家类型':'币种'}}<span v-if="schema(i).required?.includes(key)" class="required"> *</span></label><ListingEditorNode :schema="schema(i).properties?.[key]||{}" :model-value="entry?.[key]" :baseline="baseline[i]?.[key]" :path="`purchasable_offer.${i}.${key}`" :disabled="disabled||!field.editable" @update:model-value="v=>update(i,key,v)" @submit="p=>emit('submit',p)"/></div></div>
   <section v-for="[key,label] in prices.filter(([key])=>schema(i).properties?.[key!])" :key="key" class="price-section"><header><h4>{{label}}<span v-if="schema(i).required?.includes(key!)" class="required"> *</span></h4><el-button v-if="entry?.[key!]" link :disabled="disabled" @click="update(i,key!,undefined)">清除{{label}}</el-button></header>
    <template v-if="!entry?.[key!]||entry[key!].length===1"><ListingEditorNode v-for="(schedule,j) in schedules(i,key!)" :key="j" :schema="priceSchema(i,key!)" :model-value="schedule" :baseline="baseline[i]?.[key!]?.[0]?.schedule?.[j]" :path="`purchasable_offer.${i}.${key}.0.schedule.${j}`" :disabled="disabled||!field.editable" @update:model-value="v=>updatePrice(i,key!,j,v)" @submit="p=>emit('submit',p)"/></template>
    <ListingEditorNode v-else :schema="schema(i).properties![key!]!" :model-value="entry[key!]" :baseline="baseline[i]?.[key!]" :path="`purchasable_offer.${i}.${key}`" :disabled="disabled||!field.editable" @update:model-value="v=>update(i,key!,v)" @submit="p=>emit('submit',p)"/>
   </section>
   <details v-if="Object.keys(advanced).length"><summary>更多报价设置：上架时间、数量折扣与自动定价</summary><ListingEditorNode :schema="{...schema(i),properties:advanced}" :model-value="entry" :baseline="baseline[i]" :path="`purchasable_offer.${i}`" :disabled="disabled||!field.editable" @update:model-value="v=>{const all=cloneValue(modelValue);all[i]=v;emit('update:modelValue',all)}" @submit="p=>emit('submit',p)"/></details>
  </article>
  <el-button v-if="field.editable" link type="primary" :disabled="disabled" @click="add">＋ 添加买家报价</el-button>
  <button v-if="!modelValue.length&&baseline.length" class="delete-check" :disabled="disabled" @click="emit('submit','purchasable_offer')">✓ 提交报价删除</button>
 </section>
</template>
<style scoped>
header{display:flex;justify-content:space-between;align-items:center}h3,h4{font-size:14px;color:#395648}h4{margin:10px 0}.note{font-size:12px;color:#738c7e;line-height:1.8}.required{color:#bf513c}article{padding:16px 20px;border:1px solid #dce9e2;border-radius:8px;margin:16px 0}.offer-meta{display:grid;grid-template-columns:1fr 1fr;gap:20px;max-width:700px}label{display:block;font-size:12px;color:#63796b;margin:6px 0}.price-section{border-top:1px solid #edf1ee;margin-top:14px;padding-top:6px}details{margin-top:18px;font-size:12px}summary{cursor:pointer;color:#247762;margin-bottom:12px}.delete-check{color:#168153;background:#edf8f1;border:1px solid #acd7c4;padding:8px;cursor:pointer}small{font-weight:400}
</style>
