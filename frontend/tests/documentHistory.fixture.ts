import {createApp,h} from 'vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import '../src/style.css'
import SettingsPanel from '../src/SettingsPanel.vue'
import ProcurementPanel from '../src/ProcurementPanel.vue'
import ShippingPanel from '../src/ShippingPanel.vue'
import LogisticsPanel from '../src/LogisticsPanel.vue'
import AppPagination from '../src/AppPagination.vue'
import TableReset from '../src/TableReset.vue'
import {session} from '../src/session'
session.value={id:999,username:'history-fixture',is_admin:true,active:true,stores:['Demo'],default_store:'Demo',current_store:'Demo'}
const panel=new URLSearchParams(location.search).get('panel')
createApp({render:()=>h(panel==='settings'?SettingsPanel:panel==='shipping'?ShippingPanel:panel==='logistics'?LogisticsPanel:ProcurementPanel,{initialStore:'Demo',active:true})}).use(ElementPlus).component('AppPagination',AppPagination).component('TableReset',TableReset).mount('#app')
