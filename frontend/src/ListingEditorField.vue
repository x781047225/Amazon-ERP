<script setup lang="ts">
import {computed} from 'vue'
import ListingEditorNode from './ListingEditorNode.vue'
import ListingValue from './ListingValue.vue'
import ListingFieldHelp from './ListingFieldHelp.vue'
import type {EditField} from './listingTypes'
const props=defineProps<{field:EditField,modelValue:any,baseline:any,disabled?:boolean}>()
const help=computed(()=>[!props.field.editable?'当前不可编辑：'+(props.field.reason||'此字段为只读'):null,props.field.description,props.field.key==='gpsr_safety_attestation'?'此选项不是已取得认证证书，请按商品实际情况选择。':null].filter(Boolean).join('\n'))
const modified=computed(()=>JSON.stringify(props.modelValue)!==JSON.stringify(props.baseline))
defineEmits<{'update:modelValue':[value:any],submit:[path:string]}>()
</script>
<template><div class="editor-field" :class="{modified}" :data-field="field.key"><div class="editor-field-head"><h3>{{field.label}}<span v-if="field.required" class="required"> *</span><ListingFieldHelp :text="help"/> <span v-if="modified" class="modified-badge">已修改</span></h3><div><el-button v-if="modified" link :disabled="disabled" @click="$emit('update:modelValue',JSON.parse(JSON.stringify(baseline)))">撤销修改</el-button><button v-if="modified&&field.editable&&!modelValue?.length" class="submit-check" :disabled="disabled" title="提交此属性的删除" @click="$emit('submit',field.key)">✓</button></div></div><ListingEditorNode :title="!field.editable?'当前不可编辑：'+field.reason:undefined" v-if="field.schema" :schema="field.schema" :model-value="!modified&&!modelValue?.length&&field.reference?.length?field.reference:modelValue" :baseline="!baseline?.length&&field.reference?.length?field.reference:baseline" :path="field.key" :disabled="disabled||!field.editable" @submit="p=>$emit('submit',p)" @update:model-value="v=>$emit('update:modelValue',v)"/><template v-else><ListingValue v-if="field.raw?.length" :value="field.raw"/></template></div></template>
<style scoped>
.submit-check{color:#168153;background:#edf8f1;border:1px solid #acd7c4;border-radius:4px;font-size:20px;cursor:pointer}.required{color:#be503c;margin-right:5px}.editor-field{padding:18px 0;border-bottom:1px solid #edf1ee}.editor-field-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:10px}.editor-field-head h3{font-size:14px!important;margin:0!important;color:#395648}
.editor-field.modified{border-left:3px solid #d6a23d;padding-left:14px}.modified-badge{display:inline-block;margin-left:8px;padding:2px 7px;border-radius:4px;background:#fff3d6;color:#8b6015;font-size:11px;font-weight:500}
</style>
