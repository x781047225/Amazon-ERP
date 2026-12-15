<script setup lang="ts">
import {computed,onMounted,ref} from 'vue'
import {ElMessage} from 'element-plus'
import {accountTypes as labels,adsProfileLabel} from './adsProfileLabel'
import {api} from './session'
import {useLocalPagination} from './localPagination'

type Account={id:string,store:string,country:string,account_type:string,enabled:boolean,campaign_count:number}
const accounts=ref<Account[]>([]),query=ref(''),loading=ref(false),saving=ref(''),error=ref('')
const filtered=computed(()=>{
  const term=query.value.trim().toLowerCase()
  return accounts.value.filter(row=>[row.store,row.country,row.account_type,row.id].some(value=>value.toLowerCase().includes(term)))
})
const pager=useLocalPagination(()=>filtered.value)
async function load(){
  loading.value=true
  error.value=''
  try{
    const result=await api('/settings/ads-accounts')
    accounts.value=result.rows
    return true
  }
  catch(e){accounts.value=[];error.value='账户状态读取失败，请刷新。'+(e as Error).message;return false}
  finally{loading.value=false}
}
async function toggle(row:Account,value:boolean){
  if(saving.value||loading.value)return
  saving.value=row.id
  error.value=''
  try{
    const label=adsProfileLabel({...row,account:row.store})
    let failure=''
    try{await api('/settings/ads-accounts/'+encodeURIComponent(row.id),{enabled:value})}
    catch(e){failure=(e as Error).message}
    if(!await load()){
      error.value=[label,failure,error.value].filter(Boolean).join('。')
      return
    }
    const current=accounts.value.find(a=>a.id===row.id)
    if(!current){error.value=label+' 已不在可管理账户列表中';return}
    if(current.enabled!==value){
      error.value=label+' 仍为'+(current.enabled?'启用':'停用')+'状态。'+(failure||'请刷新后重试')
      return
    }
    window.dispatchEvent(new Event('erp:ads-accounts-changed'))
    ElMessage.success(label+(value?' 在 ERP 已启用':' 在 ERP 已停用'))
  }
  finally{saving.value=''}
}
onMounted(load)
</script>

<template>
  <div class="ads-accounts">
    <div class="settings-tools account-tools">
      <el-input v-model="query" placeholder="搜索店铺、站点、类型或广告 ID" clearable/>
      <el-button :loading="loading" :disabled="!!saving" @click="load">刷新</el-button>
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false"/>
    <el-table row-key="id" :data="pager.rows.value" v-loading="loading" border>
      <el-table-column prop="store" label="店铺" min-width="130"/>
      <el-table-column prop="country" label="站点" width="90"/>
      <el-table-column label="账户类型" min-width="160">
        <template #default="{row}">{{ labels[row.account_type]||row.account_type }}</template>
      </el-table-column>
      <el-table-column prop="id" label="广告资料 ID" min-width="180"/>
      <el-table-column prop="campaign_count" label="已同步活动数" width="135"/>
      <el-table-column label="ERP 启用" width="150" align="center">
        <template #default="{row}">
          {{ row.enabled ? '已启用' : '已停用' }}
          <el-switch :model-value="row.enabled"
            :aria-label="'启用 '+row.store+' '+row.country+' '+row.account_type"
            :disabled="!!saving||loading" @change="(value:unknown)=>toggle(row,value===true)"/>
        </template>
      </el-table-column>
    </el-table>
    <AppPagination v-model:current-page="pager.page.value" v-model:page-size="pager.pageSize.value" :total="pager.total.value"/>
  </div>
</template>

<style scoped>
.account-tools{display:flex;align-items:center;gap:12px;margin:14px 0}
.account-tools .el-input{width:275px}
</style>
