import {createApp,h} from 'vue'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'
import '../src/style.css'
import FinancePanel from '../src/FinancePanel.vue'
import AdsSearchTaskStatus from '../src/AdsSearchTaskStatus.vue'
import AppPagination from '../src/AppPagination.vue'
import TableReset from '../src/TableReset.vue'
import {session} from '../src/session'
session.value={id:991,username:'finance-review',is_admin:true,active:true,stores:['DemoStoreA','DemoStoreB'],default_store:'DemoStoreA',current_store:'DemoStoreA'}
createApp({render:()=>h('div',{},[h('header',{style:'background:#263747;padding:16px;display:flex;justify-content:flex-end'},[h(AdsSearchTaskStatus)]),h(FinancePanel,{store:'DemoStoreA'})])}).use(ElementPlus,{locale:zhCn}).component('AppPagination',AppPagination).component('TableReset',TableReset).mount('#app')
