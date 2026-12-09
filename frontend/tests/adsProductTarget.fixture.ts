import {createApp,h} from 'vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import '../src/style.css'
import AdvertisingPanel from '../src/AdvertisingPanel.vue'
import AppPagination from '../src/AppPagination.vue'
import {session} from '../src/session'
session.value={id:999,username:'product-target-fixture',is_admin:true,active:true,stores:['Demo'],default_store:'Demo',current_store:'Demo'}
const params=new URLSearchParams(location.search),country=params.get('country')||'UK'
createApp({render:()=>h(AdvertisingPanel,{context:params.has('root')?undefined:{profileId:'test',store:'Demo',country,campaign:{id:'c1',name:'商品投放测试'},group:{id:'g1',name:'测试广告组'}},active:true})}).use(ElementPlus).component('AppPagination',AppPagination).mount('#app')
