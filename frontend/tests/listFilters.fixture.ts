import {createApp,h} from 'vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import '../src/style.css'
import ProcurementPanel from '../src/ProcurementPanel.vue'
import ProcurementGenerate from '../src/ProcurementGenerate.vue'
import ShippingPanel from '../src/ShippingPanel.vue'
import WarehousePanel from '../src/WarehousePanel.vue'
import DashboardPanel from '../src/DashboardPanel.vue'
import SettingsPanel from '../src/SettingsPanel.vue'
import TodoPanel from '../src/TodoPanel.vue'
import UserPanel from '../src/UserPanel.vue'
import {refreshUserNames} from '../src/userNames'
import LogisticsPanel from '../src/LogisticsPanel.vue'
import FbaPanel from '../src/FbaPanel.vue'
import AppPagination from '../src/AppPagination.vue'
import TableReset from '../src/TableReset.vue'
import {session} from '../src/session'
session.value={id:999,username:'fixture',is_admin:!new URLSearchParams(location.search).has('operator'),permissions:['settings.view','settings.stores.view','settings.stores.operate'],active:true,stores:['DemoStoreA','DemoStoreB'],default_store:'DemoStoreA',current_store:'DemoStoreA'}
if(new URLSearchParams(location.search).has('names'))void refreshUserNames()
const panel=new URLSearchParams(location.search).get('panel')
createApp({render:()=>h('div',{class:'shell'},[h('main',{class:'main',style:'margin:0;width:100%'},[h('div',{class:'workspace-bar',style:'height:46px;background:#25354a;position:sticky;top:0;z-index:1000'}),h('div',{class:'content compact-content'},[h(panel==='dispatch'?ProcurementGenerate:panel==='warehouse'?WarehousePanel:panel==='todos'?TodoPanel:panel==='users'?UserPanel:panel==='logistics'?LogisticsPanel:panel==='fba'?FbaPanel:panel==='settings'?SettingsPanel:panel==='home'?DashboardPanel:panel==='shipping'?ShippingPanel:ProcurementPanel,{initialStore:'DemoStoreA',store:'DemoStoreA',active:true,context:{mode:'dispatch',kind:'plans',items:[{id:1,revision:1}],stores:['DemoStoreA']}})])])])}).use(ElementPlus).component('AppPagination',AppPagination).component('TableReset',TableReset).mount('#app')
