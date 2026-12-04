<script setup lang="ts">
import {computed,ref,watch,provide} from 'vue'
import type {ListingDetail,EditField} from './listingTypes'
import ListingVariationFamily from './ListingVariationFamily.vue'
import ListingOfferEditor from './ListingOfferEditor.vue'
import ListingEditorField from './ListingEditorField.vue'
import ListingValue from './ListingValue.vue'
import ListingFieldHelp from './ListingFieldHelp.vue'
const props=defineProps<{detail:ListingDetail,form:Record<string,any[]>,baseline:Record<string,any[]>,disabled:boolean,issues:{fields:string[],message:string,path:string}[],resolving:boolean}>()
provide('listing-marketplace',computed(()=>props.detail.marketplace))
const emit=defineEmits<{'change':[key:string,value:any[]],submit:[path:string],busy:[value:boolean],dirty:[value:boolean]}>()
const sections=[['identity','产品识别'],['description','描述'],['details','产品详情'],['variations','变种'],['offers','报价'],['compliance','安全与合规']]
const familyEditor=ref<InstanceType<typeof ListingVariationFamily>|null>(null),variationOpened=ref(false)
defineExpose({saveChildren:async()=>familyEditor.value?await familyEditor.value.saveDrafts():true})
const current=ref('identity'),query=ref(''),filter=ref('recommended')
function changed(f:EditField){return JSON.stringify(props.form[f.key])!==JSON.stringify(props.baseline[f.key])}
watch(current,v=>{if(v==='variations')variationOpened.value=true})
watch(()=>props.detail.id,()=>{variationOpened.value=false;current.value='identity';filter.value='recommended';query.value=''})
const isParent=computed(()=>props.form.parentage_level?.[0]?.value==='parent'||(props.detail.listing_data.relationships as any[])?.some(g=>g.relationships?.some((r:any)=>r.type==='VARIATION'&&r.childSkus?.length)))
const matched=computed(()=>props.detail.edit_fields.filter(f=>{
 if(query.value)return `${f.label} ${f.key}`.toLowerCase().includes(query.value.toLowerCase())
 return filter.value==='all'||filter.value==='required'&&f.required||filter.value==='recommended'&&(f.required||f.recommended||changed(f)||props.issues.some(i=>i.fields.includes(f.key)))
}))
const visible=computed(()=>matched.value.filter(f=>f.section===current.value))
const pending=computed(()=>props.detail.edit_fields.filter(changed))
const imageFields=computed(()=>visible.value.filter(f=>f.key.includes('image_locator')))
const normalFields=computed(()=>visible.value.filter(f=>!['externally_assigned_product_identifier','merchant_suggested_asin'].includes(f.key)&&!f.key.includes('image_locator')&&!(isParent.value&&f.key==='child_parent_sku_relationship')))
const identityVisible=computed(()=>current.value==='identity'&&visible.value.some(f=>['externally_assigned_product_identifier','merchant_suggested_asin'].includes(f.key)))
const browseLabels=computed(()=>{
 const labels:Record<string,string>={}
 function schemaNames(n:any){if(!n||typeof n!=='object')return;if(Array.isArray(n.enum))n.enum.forEach((v:any,i:number)=>{if(n.enumNames?.[i])labels[String(v)]=n.enumNames[i]});for(const v of Object.values(n))if(v&&typeof v==='object')schemaNames(v)}
 schemaNames(props.detail.edit_fields.find(f=>f.key==='recommended_browse_nodes')?.schema)
 function catalogNames(n:any){if(!n||typeof n!=='object')return;if(n.classificationId&&n.displayName&&!labels[n.classificationId])labels[n.classificationId]=n.displayName;for(const v of Object.values(n))if(v&&typeof v==='object')catalogNames(v)}
 catalogNames(props.detail.catalog_data)
 return labels
})
provide('listing-browse-labels',browseLabels)
</script>
<template>
 <div class="attribute-editor">
  <div class="editor-filters"><el-input v-model="query" clearable placeholder="搜索全部属性名称" aria-label="搜索全部属性"/><el-select v-model="filter" aria-label="筛选属性"><el-option label="必填" value="required"/><el-option label="推荐" value="recommended"/><el-option label="全部" value="all"/></el-select><ListingFieldHelp text="推荐显示必填、常用、已有内容及本次修改的属性；全部可查看模板中的其他属性。推荐范围由 ERP 整理，并非亚马逊后台推荐清单的逐项复制。"/><span>{{resolving?'正在检查关联要求…':`共 ${detail.edit_fields.length} 个属性 · 已修改 ${pending.length} 项`}}</span></div>
  <div class="editor-layout">
   <nav><button v-for="[key,label] in sections" :key="key" :class="{active:current===key}" @click="current=key"><strong>{{label}}</strong><span>{{matched.filter(f=>f.section===key).length}} 项</span><small v-if="pending.some(f=>f.section===key)">已修改 {{pending.filter(f=>f.section===key).length}} 项</small></button></nav>
   <main>
    <div v-if="current==='variations'" class="section-note">{{isParent?'父商品通过变体主题组织子商品；子商品的颜色、售价和数量在下方表格编辑。':'子商品请填写父 SKU 和与父商品一致的变体主题。'}}</div>
    <template v-if="current==='offers'"><details><summary>查看当前报价与库存</summary><ListingValue :value="detail.listing_data.offers"/><ListingValue :value="detail.listing_data.fulfillmentAvailability"/></details></template>
    <el-empty v-if="!visible.length" description="此分类没有符合筛选条件的属性"/>
    <section v-if="identityVisible" class="external-identity" data-field="external_product_id"><h3>外部产品 ID</h3><div><label>外部产品 ID 类型<el-input model-value="ASIN" readonly aria-label="外部产品 ID 类型"/></label><label>外部产品 ID<el-input :model-value="detail.asin||'未返回'" readonly aria-label="外部产品 ID"/></label></div></section>
    <template v-for="field in normalFields" :key="field.key"><ListingOfferEditor v-if="field.key==='purchasable_offer'" :field="field" :model-value="form[field.key]||[]" :baseline="baseline[field.key]||[]" :disabled="disabled" @submit="p=>emit('submit',p)" @update:model-value="v=>emit('change',field.key,v)"/><ListingEditorField v-else :field="field" :model-value="form[field.key]||[]" :baseline="baseline[field.key]||[]" :disabled="disabled" @submit="p=>emit('submit',p)" @update:model-value="v=>emit('change',field.key,v)"/><p v-for="(issue,i) in issues.filter(x=>x.fields.includes(field.key))" :key="i" class="field-error">{{issue.message}}</p></template>
    <ListingVariationFamily v-if="variationOpened" v-show="current==='variations'" ref="familyEditor" :detail="detail" :disabled="disabled" :theme="form.variation_theme?.[0]?.name" @busy="v=>emit('busy',v)" @dirty="v=>emit('dirty',v)"/>
    <template v-if="imageFields.length"><h3>图片<ListingFieldHelp text="填写可公开读取的图片地址。"/></h3><ListingEditorField v-for="field in imageFields" :key="field.key" :field="field" :model-value="form[field.key]||[]" :baseline="baseline[field.key]||[]" :disabled="disabled" @submit="p=>emit('submit',p)" @update:model-value="v=>emit('change',field.key,v)"/></template>
   </main>
  </div>
 </div>
</template>
<style scoped>
.external-identity{padding:18px 0;border-bottom:1px solid #edf1ee}.external-identity h3{font-size:14px;color:#395648}.external-identity>div{display:grid;grid-template-columns:180px minmax(0,1fr);gap:20px}.external-identity label{font-size:12px;color:#63796b}.external-identity .el-input{margin-top:8px}
.editor-filters{display:flex;gap:12px;align-items:center;padding:16px 0;flex-wrap:wrap}.editor-filters>.el-input{width:300px}.editor-filters>.el-select{width:150px}.editor-filters>span{font-size:12px;color:#7e9386}.editor-layout{display:grid;grid-template-columns:190px minmax(0,1fr);gap:28px}.editor-layout nav{position:sticky;top:112px;max-height:calc(100vh - 190px);overflow-y:auto;align-self:start;display:grid;gap:8px}.editor-layout nav button{background:#f6f9f7;border:1px solid #e0e8e3;border-radius:7px;padding:16px;text-align:left;color:#496454;cursor:pointer}.editor-layout nav button.active{background:#e8f4ee;border-color:#247762}.editor-layout nav strong{display:block;font-size:15px;margin-bottom:8px}.editor-layout nav span,.editor-layout nav small{font-size:11px;margin-right:7px}.editor-layout nav small{color:#9c6b21}.editor-layout main{min-width:0;max-width:1250px}.section-note{font-size:12px;color:#738c7e;line-height:1.8;padding:12px;background:#f6f9f7;border-radius:6px}details{margin:15px 0;font-size:12px}.field-error{font-size:12px;color:#bd533e;overflow-wrap:anywhere}@media(max-width:750px){.editor-layout{display:block}.editor-layout nav{position:static;display:flex;overflow:auto;gap:5px}.editor-layout nav button{flex:0 0 110px;padding:10px}}
</style>
