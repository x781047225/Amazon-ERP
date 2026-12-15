<script setup lang="ts">
import {orderedCountryMap} from './countryOrder'

import {ref,onMounted} from 'vue'
import {api,session} from './session'
import {freightPrice,type FreightAverage} from './freightPrice'

type FreightRow = FreightAverage & {
  product_id:number
  code:string
  name:string
  image_url:string|null
  dimensions_cm:(number|null)[]
  weight_g:number|null
}
const rows=ref<FreightRow[]>([]),total=ref(0),page=ref(1),pageSize=ref(25)
const query=ref(''),appliedQuery=ref(''),busy=ref(false),error=ref('')
const store=ref(''),country=ref(''),countries=ref<Record<string,string>>({})
let request=0
async function load(){
  const sequence=++request
  busy.value=true
  error.value=''
  try{
    const params=new URLSearchParams({q:appliedQuery.value,store:store.value,country:country.value,page:String(page.value),page_size:String(pageSize.value)})
    const result=await api('/logistics/freight-statistics?'+params)
    if(sequence===request){
      rows.value=result.rows
      total.value=result.total
      countries.value=result.countries||{}
    }
  }catch(e){
    if(sequence===request)error.value=(e as Error).message
  }finally{
    if(sequence===request)busy.value=false
  }
}
function search(){
  appliedQuery.value=query.value.trim()
  page.value=1
  void load()
}
onMounted(load)
</script>

<template>
  <div class="freight-statistics">
    <form class="hub-tools freight-tools" @submit.prevent="search">
      <el-input v-model="query" placeholder="搜索标品 ID / 编码 / 品名" clearable @clear="search"/>
      <el-select v-model="store" aria-label="头程店铺筛选" placeholder="全部店铺" filterable clearable :value-on-clear="''" @change="search">
        <el-option v-for="name in session?.stores" :key="name" :label="name" :value="name"/>
      </el-select>
      <el-select v-model="country" aria-label="头程国家筛选" placeholder="全部国家" filterable clearable :value-on-clear="''" @change="search">
        <el-option v-for="(name,code) in orderedCountryMap(countries)" :key="code" :label="name" :value="code"/>
      </el-select>
      <el-button type="primary"  native-type="submit">查询</el-button>
      <el-button @click="load">刷新</el-button>
    </form>
    <el-alert v-if="error" :title="error" type="error" :closable="false"/>
    <el-table :data="rows" v-loading="busy" border>
      <el-table-column label="图片" width="78" align="center">
        <template #default="{row}">
          <el-image v-if="row.image_url" :src="row.image_url" :alt="row.name" fit="contain"
            class="freight-image" :preview-src-list="[row.image_url]" preview-teleported>
            <template #error><span class="muted">暂无图片</span></template>
          </el-image>
          <span v-else class="muted">暂无图片</span>
        </template>
      </el-table-column>
      <el-table-column prop="product_id" label="标品 ID" width="100"/>
      <el-table-column prop="code" label="标品编码" min-width="160" show-overflow-tooltip/>
      <el-table-column prop="name" label="品名" min-width="200" show-overflow-tooltip/>
      <el-table-column prop="store" label="店铺" width="120"/>
      <el-table-column prop="marketplace" label="站点" width="90"/>
      <el-table-column label="包装尺寸（cm）" min-width="150" align="center">
        <template #default="{row}">{{ row.dimensions_cm.every((n:number|null)=>n!=null) ? row.dimensions_cm.map(Number).join(' × ') : '—' }}</template>
      </el-table-column>
      <el-table-column label="单品毛重（g）" width="130" align="center">
        <template #default="{row}">{{ row.weight_g==null ? '—' : Number(row.weight_g) }}</template>
      </el-table-column>
      <el-table-column label="平均头程价格" min-width="150" align="right">
        <template #default="{row}">{{ freightPrice(row) }} / 件</template>
      </el-table-column>
    </el-table>
    <AppPagination v-model:current-page="page" v-model:page-size="pageSize" :total="total" @change="load"/>
  </div>
</template>

<style scoped>
.freight-tools{display:flex;gap:8px;align-items:center;margin:14px 0}
.freight-tools .el-input{width:240px}
.freight-tools .el-select{width:145px}
.freight-image{width:44px;height:44px;vertical-align:middle}
</style>
