<script setup lang="ts">
import {displayUser} from './userNames'
import DocumentHistory from './DocumentHistory.vue'
import {ref,watch} from 'vue'
import {api} from './session'
const props=defineProps<{modelValue:boolean,kind:'channels'|'settlements',entityId?:number}>()
const emit=defineEmits(['update:modelValue'])
const rows=ref<any[]>([]),page=ref(1),pageSize=ref(20),total=ref(0),loading=ref(false),error=ref('')
let generation=0
async function load(){
 const current=++generation;loading.value=true;error.value=''
 try{const query=new URLSearchParams({page:String(page.value),page_size:String(pageSize.value)});if(props.entityId)query.set('entity_id',String(props.entityId))
 const data=await api(`/logistics/${props.kind}/audit/logs?`+query);if(current===generation){rows.value=data.rows;total.value=data.total}}
 catch(e){if(current===generation)error.value=(e as Error).message}
 finally{if(current===generation)loading.value=false}
}
watch(()=>[props.modelValue,props.kind,props.entityId],()=>{if(props.modelValue){page.value=1;rows.value=[];load()}else generation++})
function display(value:any):string{
 if(value==null||value==='')return '—'
 if(value==='settled')return '已结算';if(value==='unsettled')return '未结算'
 if(typeof value==='object'&&value.name&&value.channel)return `${value.name} · ${value.country} · ${value.channel} (${value.currency||''})`
 if(typeof value==='object')return JSON.stringify(value)
 return String(value)
}
const time=(value:string)=>new Date(value).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})
</script>
<template><el-dialog :model-value="modelValue" :title="kind==='channels'?'物流渠道操作日志':'物流结算操作日志'" width="min(980px,95vw)" @close="emit('update:modelValue',false)">
 <DocumentHistory v-if="modelValue&&kind==='settlements'&&entityId" kind="settlement" :document-key="entityId" details logs/><el-alert v-if="error" :title="error" type="error" :closable="false"/>
 <div v-loading="loading" class="logistics-log-list">
 <el-empty v-if="!loading&&!error&&!rows.length" description="暂无操作日志"/>
 <article v-for="row in rows" :key="row.log_id" class="logistics-log-entry">
 <div class="logistics-log-heading"><strong>{{row.action}} · {{row.entity_name}}</strong><DocumentHistory v-if="kind==='settlements'&&!entityId" kind="settlement" :document-key="row.entity_id"/><span>{{time(row.created_at)}}</span></div>
 <p>{{displayUser(row.actor)}} · {{row.source==='token'?'MCP / API':row.source==='web'?'ERP 页面':'历史记录'}} · 已完成 · 日志 {{row.log_id}}</p>
 <p v-if="!row.before_known" class="logistics-log-legacy">历史记录未保存修改前内容，下方展示当时保存的数据。</p>
 <el-table :data="row.changes" size="small" border><el-table-column prop="field" label="项目" width="150"/><el-table-column label="修改前"><template #default="{row:item}">{{display(item.before)}}</template></el-table-column><el-table-column label="修改后"><template #default="{row:item}">{{display(item.after)}}</template></el-table-column></el-table>
 </article></div>
 <AppPagination v-model:current-page="page" v-model:page-size="pageSize" :total="total" @change="load"/>
</el-dialog></template>
<style scoped>.logistics-log-list{max-height:65vh;overflow:auto;min-height:120px}.logistics-log-entry{margin:0 0 24px}.logistics-log-heading{display:flex;justify-content:space-between;gap:12px}.logistics-log-heading span,.logistics-log-entry p{font-size:13px;color:#71867d}.logistics-log-legacy{color:#a16e27!important}</style>
