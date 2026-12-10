<script setup lang="ts">
import {computed,onMounted,ref} from 'vue'
import {ElMessage} from 'element-plus'
import {api} from './session'
import {useLocalPagination} from './localPagination'

type Account={id:string,store:string,country:string,account_type:string,enabled:boolean,campaign_count:number}
const accounts=ref<Account[]>([]),query=ref(''),loading=ref(false),saving=ref(''),error=ref('')
const labels:Record<string,string>={seller:'Seller（卖家）',vendor:'Vendor（供应商）',unknown:'未知'}
const filtered=computed(()=>{
  const term=query.value.trim().toLowerCase()
  return accounts.value.filter(row=>[row.store,row.country,row.account_type,row.id].some(value=>value.toLowerCase().includes(term)))
})
const pager=useLocalPagination(()=>filtered.value)
async function load(){
  loading.value=true
  error.value=''
  try{accounts.value=(await api('/settings/ads-accounts')).rows}
  catch(e){error.value=(e as Error).message}
  finally{loading.value=false}
}
async function toggle(row:Account,value:boolean){
  if(saving.value||loading.value)return
  saving.value=row.id
  error.value=''
  try{
    const result=await api('/settings/ads-accounts/'+encodeURIComponent(row.id),{enabled:value})
    row.enabled=result.enabled
    ElMessage.success(value?'已启用广告账户':'已在 ERP 停用广告账户')
  }catch(e){error.value=(e as Error).message}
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
    <el-table :data="pager.rows.value" v-loading="loading" border>
      <el-table-column prop="store" label="店铺" min-width="130"/>
      <el-table-column prop="country" label="站点" width="90"/>
      <el-table-column label="账户类型" min-width="160">
        <template #default="{row}">{{ labels[row.account_type]||row.account_type }}</template>
      </el-table-column>
      <el-table-column prop="id" label="广告资料 ID" min-width="180"/>
      <el-table-column prop="campaign_count" label="已同步活动数" width="135"/>
      <el-table-column label="ERP 启用" width="110" align="center">
        <template #default="{row}">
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
