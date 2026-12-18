<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {api} from './session'

type Term={term:string,cost:number,acos:number|null}
type Source={campaign_id:string,adgroup_id:string,campaign:string,adgroup:string}
type Product={sources:Source[],store:string,country:string,account:string,sku:string|null,asin:string,name:string,currency:string,terms:Term[]}
const props=defineProps<{profiles:any[],store:string,country:string,context?:any}>()
const store=ref(props.store),country=ref(props.country.includes(',')?'':props.country)
const stores=computed(()=>[...new Set(props.profiles.map(p=>p.account))])
const countries=computed(()=>[...new Set(props.profiles.filter(p=>!store.value||store.value===p.account).map(p=>p.country==='GB'?'UK':p.country))])
const rows=ref<Product[]>([]),selected=ref<Product>(),open=ref(false)
const loading=ref(false),error=ref(''),updated=ref(''),query=ref(''),page=ref(1),termPage=ref(1)
const filtered=computed(()=>{
  const q=query.value.trim().toLowerCase()
  return q?rows.value.filter(r=>[r.sku,r.asin,r.name,...(r.sources||[]).flatMap(s=>[s.campaign,s.adgroup,s.campaign_id,s.adgroup_id])].some(v=>v?.toLowerCase().includes(q))||r.terms.some(t=>t.term.toLowerCase().includes(q))):rows.value
})
watch(query,()=>page.value=1)
function details(row:Product){selected.value=row;termPage.value=1;open.value=true}
let sequence=0
async function load(){
  const id=++sequence
  page.value=1;open.value=false;rows.value=[];error.value='';updated.value='';loading.value=true
  const ctx=props.context
  const params=new URLSearchParams(ctx?{profile_id:ctx.profileId,campaign_id:ctx.campaign?.id||'',adgroup_id:ctx.group?.id||''}:{store:store.value,country:country.value})
  try{
    const result=await api('/advertising/keyword-pool?'+params)
    if(id!==sequence)return
    rows.value=result.rows
    if(result.updated_at)updated.value=new Date(result.updated_at).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})
  }catch(e){if(id===sequence)error.value=(e as Error).message}
  finally{if(id===sequence)loading.value=false}
}
watch([store,country,()=>props.context],load,{immediate:true})
</script>
<template>
<section class="panel keyword-pool">
  <div class="pool-tools">
    <strong>关键池</strong>
    <template v-if="!context">
      <el-select v-model="store" aria-label="关键池店铺" placeholder="全部店铺" clearable @change="country=''">
        <el-option v-for="s in stores" :key="s" :value="s" :label="s"/>
      </el-select>
      <el-select v-model="country" aria-label="关键池国家" placeholder="全部国家" clearable>
        <el-option v-for="c in countries" :key="c" :label="c" :value="c"/>
      </el-select>
    </template>
    <el-input v-model="query" placeholder="SKU / ASIN / 品名 / 活动 / 广告组 / 关键词" clearable/>
    <el-button :loading="loading" @click="load">刷新列表</el-button>
    <span class="muted">{{updated?'数据更新于 '+updated+'（北京时间）':'暂无统计记录'}}</span>
  </div>
  <p class="muted">每周一北京时间 05:00 汇总已同步的用户搜索词，按广告账户统计。收录有订单的词，总花费包含未出单日。无法确定商品的词按广告组单列。</p>
  <el-alert v-if="error" type="error" :title="error" :closable="false"/>
  <div class="pool-table">
  <el-table v-loading="loading" :data="filtered.slice((page-1)*50,page*50)" border height="100%" empty-text="暂无符合条件的出单词">
    <el-table-column label="店铺" min-width="160"><template #default="{row}">{{row.store}} <span class="muted">· {{row.account}}</span></template></el-table-column>
    <el-table-column prop="country" label="国家" width="96"/>
    <el-table-column label="SKU" min-width="220"><template #default="{row}">{{row.sku||'—'}}</template></el-table-column>
    <el-table-column label="ASIN" min-width="140"><template #default="{row}">{{row.asin||'—'}}</template></el-table-column>
    <el-table-column label="品名" min-width="260"><template #default="{row}">{{row.name||'—'}}</template></el-table-column>
    <el-table-column v-for="(label,field) in {campaign:'广告活动',adgroup:'广告组'}" :key="field" :label="label" min-width="210">
      <template #default="{row}">
        <div v-for="source in row.sources" :key="source.campaign_id+'/'+source.adgroup_id" class="pool-source"
             :title="source[field]+' · ID '+source[field+'_id']">{{source[field]}}</div>
        <span v-if="!row.sources?.length">—</span>
      </template>
    </el-table-column>
    <el-table-column label="关键词数量" width="140" align="center">
      <template #default="{row}"><el-button type="primary" link @click="details(row)">{{row.terms.length}}</el-button></template>
    </el-table-column>
  </el-table>
  </div>
  <el-pagination v-model:current-page="page" :total="filtered.length" :page-size="50" layout="total,prev,pager,next"/>
  <el-dialog v-model="open" title="出单关键词" width="min(800px,94vw)" append-to-body>
    <template v-if="selected">
      <p>{{selected.store}} · {{selected.country}} · {{selected.sku||selected.asin||selected.name}}</p>
      <el-table :data="selected.terms.slice((termPage-1)*50,termPage*50)" max-height="55vh" border>
        <el-table-column prop="term" label="关键词" min-width="200"/>
        <el-table-column label="总花费" width="160" align="right"><template #default="{row}">{{row.cost.toFixed(2)}} {{selected.currency}}</template></el-table-column>
        <el-table-column label="ACOS" width="125" align="right"><template #default="{row}">{{row.acos==null?'—':row.acos.toFixed(2)+'%'}}</template></el-table-column>
      </el-table>
      <el-pagination v-model:current-page="termPage" :total="selected.terms.length" :page-size="50" layout="total,prev,pager,next"/>
    </template>
  </el-dialog>
</section>
</template>
<style scoped>
.keyword-pool{display:flex;flex-direction:column;flex:1;min-height:0;padding:20px 20px 12px;overflow:auto}
.pool-table{flex:1;min-height:0;--table-sticky-top:0px}
.keyword-pool>.el-pagination{flex-shrink:0;margin-top:8px}
.pool-source{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;line-height:22px}
.pool-tools{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.pool-tools strong{font-size:18px;margin-right:10px}
.pool-tools .el-select{width:165px}
.pool-tools .el-input{width:340px}
.el-pagination{justify-content:flex-end;margin-top:16px}
</style>
