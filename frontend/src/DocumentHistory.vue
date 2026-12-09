<script setup lang="ts">
import {displayUser} from './userNames'
import {ref,watch} from 'vue'
import {api} from './session'
import {readDocumentHistory} from './documentHistory'
const props=defineProps<{kind:string,documentKey:string|number,refresh?:string|number,details?:boolean,logs?:boolean}>()
const info=ref<any>(null),error=ref(''),events=ref<any[]>([]),total=ref(0),page=ref(1)
let sequence=0
const names:Record<string,string>={created_at:'原创建时间',arrived_at:'实际到货时间',planned_ship_date:'计划发货日期',shipped_at:'实际发货时间',fba_shipment_id:'FBA 号'}
const display=(key:string,value:string)=>key.endsWith('_at')?new Date(value).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false}):value
async function load(){
 const current=++sequence;info.value=null;events.value=[];error.value=''
 if(props.documentKey==null||props.documentKey==='')return
 try{
  const data=await readDocumentHistory(props.kind,String(props.documentKey));if(current!==sequence)return;info.value=data
  if(props.logs&&data?.revision){const r=await api(`/document-tags/${props.kind}/${encodeURIComponent(props.documentKey)}/logs?`+new URLSearchParams({page:String(page.value),page_size:'10'}));if(current===sequence){events.value=r.rows;total.value=r.total}}
 }catch(e){if(current===sequence)error.value=(e as Error).message}
}
watch(()=>[props.kind,props.documentKey,props.refresh,props.logs],()=>{page.value=1;void load()},{immediate:true})
</script>
<template>
 <span v-if="error&&logs" class="history-error" :title="error" @click="load" role="button" tabindex="0" @keydown.enter="load">历史标记加载失败，点击重试</span>
 <div v-if="$slots.identifier||info?.historical||events.length" class="document-history" :class="{'history-details':details||logs,'history-with-identifier':!!$slots.identifier}">
  <span class="history-heading"><slot name="identifier"/><el-tag v-if="info?.historical" type="warning" size="small" effect="plain" :disable-transitions="true">历史</el-tag></span>
  <template v-if="info?.historical&&(details||logs)&&kind!=='purchase_order'"><small v-for="(value,key) in info.business_times" :key="key">{{names[key]||key}}：{{display(String(key),String(value))}}</small></template>
  <template v-if="logs&&(info?.historical||events.length)">
   <p class="history-note">以下为历史导入和时间补录日志；操作时间为实际录入时间，原业务时间单独保留。</p>
   <article v-for="event in events" :key="event.id"><b>{{event.title}}</b> · {{displayUser(event.actor)}} · 操作时间 {{display('created_at',event.created_at)}}
    <small v-if="event.detail.line_id">商品明细：{{event.detail.product_code||event.detail.line_id}}</small>
    <small v-for="(value,key) in event.detail.business_times" :key="key">{{names[key]||key}}：{{display(String(key),String(value))}}<template v-if="event.detail.before?.business_times?.[key]&&event.detail.before.business_times[key]!==value">（修改前：{{display(String(key),String(event.detail.before.business_times[key]))}}）</template></small>
   </article>
   <el-pagination v-if="total>10" v-model:current-page="page" :page-size="10" :total="total" layout="prev,pager,next" @current-change="load"/>
  </template>
 </div>
</template>
<style scoped>
.document-history{display:inline-flex;vertical-align:middle;gap:5px;margin:4px 0;flex-wrap:wrap}.history-heading{display:inline-flex;align-items:center;gap:6px;white-space:nowrap;flex-wrap:nowrap}.history-heading>*{flex-shrink:0}.history-with-identifier{margin:0;display:flex;align-items:flex-start;flex-direction:column}.history-details{display:flex;flex-direction:column;align-items:flex-start}.document-history small{display:block;color:#7c7467;font-size:12px;line-height:1.5;white-space:normal}.history-note{font-size:12px;color:#8c734b;margin:7px 0}.document-history article{padding:8px 12px;background:#fff9ed;border-left:3px solid #d5a048;width:100%;box-sizing:border-box;font-size:13px}.history-error{font-size:12px;color:#ae6027;cursor:pointer}
</style>
