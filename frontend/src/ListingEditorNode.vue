<script setup lang="ts">
import {computed,ref,inject} from 'vue'
import type {EditorSchema} from './listingTypes'
import ListingFieldHelp from './ListingFieldHelp.vue'
import {emptyValue,editorLabels,sameValue,nativeOptionLabel} from './listingEditorValues'
const props=defineProps<{schema:EditorSchema,modelValue:any,baseline:any,path:string,disabled?:boolean}>()
const emit=defineEmits<{'update:modelValue':[value:any],submit:[path:string]}>()
const browseLabels=inject<any>('listing-browse-labels',{value:{}})
const marketplace=inject<any>('listing-marketplace',{value:'UK'})
const feedback=inject<any>('listing-input-feedback',{})
const variantOverride=ref<number|null>(null)
const node=computed(()=>variantOverride.value!==null&&props.schema.variants?.[variantOverride.value]?{...props.schema,...props.schema.variants[variantOverride.value],variants:props.schema.variants,variantIndex:variantOverride.value}:props.schema)
const kind=computed(()=>node.value.type||(node.value.properties?'object':node.value.items?'array':typeof props.modelValue==='object'&&props.modelValue!==null?'opaque':'string'))
const modified=computed(()=>!sameValue(props.modelValue,props.baseline))
const status=computed(()=>feedback.value?.[props.path])
const sent=computed(()=>status.value&&['accepted','unknown','submitting'].includes(status.value.status)&&sameValue(status.value.value,props.modelValue))
const items=computed<any[]>(()=>Array.isArray(props.modelValue)?props.modelValue:[])
const displayedItems=computed(()=>items.value.length?items.value:props.baseline?.length?[]:[emptyValue(node.value.items||{})])
const fields=computed(()=>Object.entries(node.value.properties||{}).filter(([k,n])=>!['marketplace_id','language_tag'].includes(k)&&!n.hidden).sort(([a],[b])=>props.path.startsWith('externally_assigned_product_identifier.')?(['type','value'].indexOf(a)-['type','value'].indexOf(b)):0))
const options=computed(()=>{const values=node.value.enum||node.value.anyOf?.find(n=>n.enum)?.enum||[];return props.path.startsWith('recommended_browse_nodes.')&&props.modelValue&&browseLabels.value[props.modelValue]&&!values.includes(props.modelValue)?[...values,props.modelValue]:values})
const suggested=computed(()=>!node.value.enum&&!!node.value.anyOf?.some(n=>!n.enum&&n.type==='string'))
const enumNames=computed(()=>node.value.enumNames||node.value.anyOf?.find(n=>n.enum)?.enumNames||[])
const isLong=computed(()=>['bullet_point','product_description','generic_keyword','title_differentiation'].some(k=>props.path.startsWith(k)))
const count=computed(()=>Array.from(String(props.modelValue??'').replace(props.path.startsWith('product_description')?/<[^>]*>/g:/$^/g,'')).length)
const bytes=computed(()=>new TextEncoder().encode(String(props.modelValue??'')).length)
const locked=computed(()=>props.disabled||node.value.editable===false||node.value.readOnly||node.value.hidden)
function setKey(k:string,v:any){const value={...(props.modelValue||emptyValue(node.value)||{})};if(v===undefined)delete value[k];else value[k]=v;emit('update:modelValue',value)}
function setItem(i:number,v:any){const a=[...items.value];a[i]=v;emit('update:modelValue',a)}
function add(){emit('update:modelValue',[...items.value,emptyValue(node.value.items!)])}
function choose(index:number){variantOverride.value=index;emit('update:modelValue',emptyValue(node.value.variants![index]))}
function optionLabel(v:any,i:number){return props.path.startsWith('recommended_browse_nodes.')?(browseLabels.value[v]||enumNames.value[i]||String(v)):nativeOptionLabel(v,enumNames.value[i],marketplace.value)}
function title(key:string,n:EditorSchema){return (key==='value'?n.title:undefined)||editorLabels[key]||n.title||key}
function itemTitle(item:any,i:number){if(props.path==='purchasable_offer')return `${item?.audience==='B2B'?'企业买家':'普通买家'}报价 · ${item?.currency||'请选择币种'}`;return `第 ${i+1} 项`}
const dateTime=computed(()=>node.value.format==='date-time'||node.value.variants?.some(n=>n.format==='date-time'))
function displayDate(v:any){if(!v)return undefined;const n=Date.parse(v);return Number.isFinite(n)?new Date(n+8*3600000).toISOString().slice(0,19).replace('T',' '):v}
function setDate(v:any){emit('update:modelValue',v?new Date(v.replace(' ','T')+'+08:00').toISOString():undefined)}

const isImage=computed(()=>props.path.includes('image_locator')&&props.path.endsWith('media_location')&&typeof props.modelValue==='string'&&props.modelValue.startsWith('https://'))
</script>
<template>
 <div class="editor-node">
 <el-select v-if="node.variants?.length&&kind!=='string'" :model-value="node.variantIndex||0" :disabled="locked" :aria-label="path+' 格式'" @update:model-value="choose"><el-option v-for="(variant,i) in node.variants" :key="i" :value="i" :label="variant.title||`填写方式 ${i+1}`"/></el-select>
 <div v-if="kind==='array'" class="editor-array" :class="{compact:displayedItems.length===1&&path!=='purchasable_offer'}">
  <div v-for="(item,i) in displayedItems" :key="i" class="editor-array-item">
   <div v-if="items.length>1||path==='purchasable_offer'" class="editor-array-head"><strong>{{itemTitle(item,i)}}</strong><el-button v-if="items.length" link :disabled="locked" @click="emit('update:modelValue',items.filter((_:any,j:number)=>i!==j))">移除此项</el-button></div>
   <ListingEditorNode :schema="node.itemSchemas?.[i]||node.items||{}" :model-value="item" :baseline="baseline?.[i]" :path="`${path}.${i}`" :disabled="locked" @submit="p=>emit('submit',p)" @update:model-value="v=>setItem(i,v)"/>
  </div>
  <span v-if="!items.length&&baseline?.length" class="empty-value">已标记删除</span>
  <el-button v-if="items.length&&(node.maxItems??1000)>items.length&&!(node.maxUniqueItems===1&&!(node.selectors||[]).some(k=>!['marketplace_id','language_tag'].includes(k)))" link type="primary" :disabled="locked" @click="add">＋ 添加一项</el-button>
 </div>
 <div v-else-if="kind==='object'" class="editor-object" :class="{'single-value':fields.length===1,'external-id':path.startsWith('externally_assigned_product_identifier.')}">
  <div v-for="([key,fieldNode]) in fields" :key="key" class="editor-property" :class="{'wide-property':fieldNode.type==='array'||fieldNode.type==='object'}">
   <label v-if="fields.length>1||!['value','name'].includes(key)">{{title(key,fieldNode)}}<span v-if="node.required?.includes(key)" class="required"> *</span><ListingFieldHelp :text="[fieldNode.readOnly||fieldNode.editable===false?'当前不可编辑':'',fieldNode.description].filter(Boolean).join('\n')"/></label>
   <ListingEditorNode :schema="fieldNode" :model-value="modelValue?.[key]" :baseline="baseline?.[key]" :path="`${path}.${key}`" :disabled="locked" @submit="p=>emit('submit',p)" @update:model-value="v=>setKey(key,v)"/>
  </div>
 </div>
 <p v-else-if="kind==='opaque'" class="empty-value">当前模板未提供此内容的编辑结构，请同步模板后再编辑。</p>
 <div v-else :title="locked?'当前不可编辑':undefined" class="editor-control" :class="{modified}" :data-input-path="path">
  <div class="input-line">
  <el-select v-if="options.length||node.type==='boolean'" :model-value="modelValue??undefined" :aria-label="path" clearable filterable :allow-create="suggested" default-first-option placeholder="请选择" :disabled="locked" @update:model-value="(v:any)=>emit('update:modelValue',v===''?undefined:v)"><el-option v-for="(v,i) in options.length?options:[true,false]" :key="String(v)" :label="optionLabel(v,i)" :value="v"/></el-select>
  <el-input-number v-else-if="node.type==='number'||node.type==='integer'" :aria-label="path" :model-value="modelValue??undefined" :precision="node.type==='integer'?0:undefined" :disabled="locked" placeholder="请输入" controls-position="right" @update:model-value="(v:any)=>emit('update:modelValue',v??undefined)"/>
  <el-date-picker v-else-if="dateTime" :aria-label="path" :model-value="displayDate(modelValue)" type="datetime" value-format="YYYY-MM-DD HH:mm:ss" format="YYYY-MM-DD HH:mm" placeholder="选择日期和时间（北京时间）" :disabled="locked" @update:model-value="setDate"/><el-input v-else :aria-label="path" :model-value="modelValue==null?'':typeof modelValue==='object'?'':String(modelValue)" :disabled="locked" :type="isLong?'textarea':'text'" :autosize="isLong?{minRows:path.startsWith('product_description')?6:2,maxRows:16}:undefined" :placeholder="node.format==='date-time'?'例如 2026-12-04T08:00:00Z':node.format==='date'?'YYYY-MM-DD':'请输入'" @update:model-value="(v:any)=>emit('update:modelValue',v)"/>
  <button v-if="modified&&!locked&&!sent" type="button" class="submit-check" :aria-label="'提交 '+path" title="仅提交此输入框的修改" @click="emit('submit',path)">✓</button>
  </div>
  <p v-if="status" class="input-status" :class="status.status">{{status.message}}</p>
  <el-image v-if="isImage" :src="modelValue" fit="contain" class="image-preview"/>
  <div v-if="node.type==='string'&&!dateTime&&!options.length&&(modelValue||node.maxLength||node.maxUtf8ByteLength)" class="editor-count" :class="{over:(node.maxLength!=null&&count>node.maxLength)||(node.maxUtf8ByteLength!=null&&bytes>node.maxUtf8ByteLength)}">{{count}} 字符<span v-if="node.maxLength!=null"> / {{node.maxLength}}</span><span v-if="node.maxUtf8ByteLength!=null"> · {{bytes}} / {{node.maxUtf8ByteLength}} 字节</span></div>
 </div>
 </div>
</template>
<style scoped>
.editor-object{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px 20px}.wide-property{grid-column:1/-1}.editor-object.external-id{grid-template-columns:minmax(130px,180px) minmax(0,1fr)}.editor-object.single-value{display:block}.editor-property{min-width:0}.editor-property>label{display:block;font-size:12px;color:#63796b;margin:6px 0}.editor-array-item{padding:12px 16px;margin-bottom:10px;border:1px solid #e4ece7;border-radius:6px}.compact>.editor-array-item{padding:0;border:0}.editor-array-head{display:flex;justify-content:space-between;align-items:center;font-size:13px;color:#395648;margin-bottom:10px}.editor-count{font-size:11px;color:#90a095;text-align:right;margin-top:5px}.over,.required{color:#bf513c}.input-line{display:flex;gap:8px;align-items:center}.input-line>:first-child{flex:1;min-width:0}.el-select,.el-input-number{width:100%}.empty-value{font-size:12px;color:#87968c}.image-preview{width:120px;height:120px;margin-top:10px}.submit-check{flex:0 0 32px;height:32px;border:1px solid #acd7c4;border-radius:5px;background:#edf8f1;color:#168153;font-size:22px;cursor:pointer}.input-status{font-size:11px;color:#997442}.input-status.verified{color:#168153}.input-status.rejected{color:#bf513c}.editor-control.modified :deep(.el-input__wrapper),.editor-control.modified :deep(.el-select__wrapper),.editor-control.modified :deep(.el-textarea__inner){box-shadow:0 0 0 1px #55aa83 inset}@media(max-width:750px){.editor-object{grid-template-columns:1fr}}
</style>
