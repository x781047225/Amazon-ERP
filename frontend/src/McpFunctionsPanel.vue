<script setup lang="ts">
import {ref,computed,onMounted} from 'vue'
import {ElMessage} from 'element-plus'
import {api} from './session'
import {useLocalPagination} from './localPagination'
type Feature={id:string,name:string,module:string,action:string,description:string,tools:string[],enabled:boolean}
const rows=ref<Feature[]>([]),revision=ref(0),query=ref(''),module=ref(''),action=ref(''),loading=ref(false),saving=ref(''),error=ref('')
const modules=computed(()=>[...new Set(rows.value.map(r=>r.module))].sort())
const filtered=computed(()=>rows.value.filter(r=>(!module.value||r.module===module.value)&&(!action.value||r.action===action.value)&&(!query.value.trim()||[r.name,r.description,...r.tools].join(' ').toLowerCase().includes(query.value.trim().toLowerCase()))))
const pager=useLocalPagination(()=>filtered.value)
function apply(data:any){rows.value=data.rows;revision.value=data.revision}
async function load(){loading.value=true;error.value='';try{apply(await api('/settings/mcp-functions'))}catch(e){error.value=(e as Error).message}finally{loading.value=false}}
async function toggle(row:Feature,value:any){if(saving.value||loading.value)return;saving.value=row.id;error.value='';try{apply(await api('/settings/mcp-functions',{revision:revision.value,changes:{[row.id]:Boolean(value)}}));ElMessage.success((value?'已开放：':'已关闭：')+row.name)}catch(e){error.value=(e as Error).message}finally{saving.value=''}}
onMounted(load)
</script>
<template>
 <section class="mcp-functions">
  <div class="mcp-function-tools settings-tools"><el-input v-model="query" placeholder="搜索 MCP 功能或工具名称" clearable/><el-select v-model="module" placeholder="全部模块" clearable><el-option v-for="m in modules" :key="m" :value="m" :label="m"/></el-select><el-select v-model="action" placeholder="全部类型" clearable><el-option value="查询" label="查询"/><el-option value="操作" label="操作"/></el-select><el-button :disabled="!!saving" @click="load">刷新</el-button></div>
  <p class="mcp-scope">勾选即开放，取消勾选即关闭，立即保存并对所有 MCP 连接生效。账号原有权限仍然有效，同一接口的关联工具共用开关。</p>
  <el-alert v-if="error" :title="error" type="error" :closable="false"/>
  <el-table :data="pager.rows.value" row-key="id" border v-loading="loading">
   <el-table-column label="开放" width="80" align="center"><template #default="{row}"><el-checkbox :key="row.id+':'+revision+':'+saving" :model-value="row.enabled" :disabled="!!saving||loading" :aria-label="'开放 '+row.name" @change="(v:any)=>toggle(row,v)"/></template></el-table-column>
   <el-table-column prop="module" label="模块" width="180"/>
   <el-table-column label="功能" min-width="240"><template #default="{row}"><span>{{row.name}}</span><div class="mcp-tool-names">{{row.tools.join(' / ')}}</div></template></el-table-column>
   <el-table-column prop="action" label="类型" width="80"/>
   <el-table-column prop="description" label="功能说明" min-width="350" show-overflow-tooltip/>
  </el-table>
  <AppPagination v-model:current-page="pager.page.value" v-model:page-size="pager.pageSize.value" :total="pager.total.value"/>
 </section>
</template>
<style scoped>
.mcp-functions{margin-top:16px;min-width:0}.mcp-function-tools{display:flex;gap:10px;align-items:center}.mcp-function-tools>.el-input{width:300px}.mcp-function-tools>.el-select{width:180px}.mcp-scope{color:#81928a;font-size:12px;margin:12px 0}.mcp-tool-names{color:#81928a;font-size:12px;overflow-wrap:anywhere}
</style>
