import {createApp} from 'vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import '../src/style.css'
import LogisticsPanel from '../src/LogisticsPanel.vue'
import AppPagination from '../src/AppPagination.vue'
import TableReset from '../src/TableReset.vue'
import {session} from '../src/session'
session.value={id:1,username:'test',is_admin:false,active:true,stores:['DemoStoreA'],default_store:'DemoStoreA',current_store:'DemoStoreA',permissions:['logistics.settlements.view','logistics.settlements.operate']}
createApp(LogisticsPanel).use(ElementPlus).component('AppPagination',AppPagination).component('TableReset',TableReset).mount('#app')
