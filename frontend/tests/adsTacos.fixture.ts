import AdsCreatePage from '../src/AdsCreatePage.vue'
import {ref,createApp,h} from 'vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import '../src/style.css'
import AdvertisingPanel from '../src/AdvertisingPanel.vue'
import TableReset from '../src/TableReset.vue'
import {session} from '../src/session'
session.value={id:999,username:'tacos-fixture',is_admin:true,active:true,stores:['Demo'],default_store:'Demo',current_store:'Demo'}
const params=new URLSearchParams(location.search)
const props=params.has('focused')&&!params.has('context')?{focus:{store:'Demo',marketplace:'UK',asin:'B0TEST0003',request:1}}:params.has('context')?{context:{profileId:'test',store:'Demo',country:'UK',campaign:{id:'c1',name:'模拟活动'},asin:params.has('focused')?'B0TEST0003':'',group:params.has('group')?{id:'g1',name:'模拟广告组'}:null}}:{}
const copy=ref<any>(null)
createApp({render:()=>copy.value?h(AdsCreatePage,copy.value):h(AdvertisingPanel,{...props,active:true,onOpenCreate:(c:any)=>{if(params.has('copy'))copy.value=c},onOpenEntity:(context:any)=>{(window as any).__openedAdsContext=context}})}).use(ElementPlus).component('TableReset',TableReset).mount('#app')
