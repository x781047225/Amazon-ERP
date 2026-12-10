<script setup lang="ts">
import {ref,computed} from 'vue'
import type {DocumentColumn} from './documentColumns'
const props=defineProps<{modelValue:string[],options:DocumentColumn[],title:string}>()
const emit=defineEmits<{'update:modelValue':[value:string[]]}>()
const open=ref(false),query=ref(''),draft=ref<string[]>([])
const filtered=computed(()=>props.options.filter(c=>c.label.includes(query.value.trim())))
function start(){draft.value=[...props.modelValue];query.value='';open.value=true}
function move(index:number,delta:number){const target=index+delta;if(target<0||target>=draft.value.length)return;[draft.value[index],draft.value[target]]=[draft.value[target]!,draft.value[index]!]}
function save(){emit('update:modelValue',[...draft.value]);open.value=false}
</script>
<template>
 <el-button @click="start">自定义列</el-button>
 <el-dialog v-model="open" :title="title+' · 自定义列'" width="650px" append-to-body>
  <el-input v-model="query" placeholder="搜索列名称" clearable/>
  <div class="column-picker">
   <el-checkbox-group v-model="draft"><el-checkbox v-for="c in filtered" :key="c.key" :value="c.key">{{c.label}}</el-checkbox></el-checkbox-group>
   <div class="selected-columns"><div v-for="(key,i) in draft" :key="key"><span>{{options.find(c=>c.key===key)?.label}}</span><el-button text :disabled="i===0" :aria-label="'上移 '+options.find(c=>c.key===key)?.label" @click="move(i,-1)">↑</el-button><el-button text :disabled="i===draft.length-1" :aria-label="'下移 '+options.find(c=>c.key===key)?.label" @click="move(i,1)">↓</el-button></div></div>
  </div>
  <template #footer><el-button @click="draft=options.filter(c=>c.default!==false).map(c=>c.key)">恢复默认列</el-button><el-button @click="open=false">取消</el-button><el-button type="primary" :disabled="!draft.length" @click="save">保存列设置</el-button></template>
 </el-dialog>
</template>
<style scoped>
.column-picker{display:grid;grid-template-columns:1fr 1fr;gap:20px;margin-top:16px}.column-picker>div{max-height:420px;overflow:auto}.el-checkbox-group{display:flex;flex-direction:column}.selected-columns>div{display:flex;align-items:center;gap:4px;min-height:36px}.selected-columns span{flex:1}.selected-columns .el-button{margin:0;padding:4px}
</style>
