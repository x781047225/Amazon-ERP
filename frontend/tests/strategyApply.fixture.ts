import {createApp,h} from 'vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import AdsStrategyPanel from '../src/AdsStrategyPanel.vue'
import TableReset from '../src/TableReset.vue'
import {session} from '../src/session'
session.value={id:999,username:'strategy-fixture',is_admin:true,active:true,stores:['Demo'],default_store:'Demo',current_store:'Demo'}
createApp({render:()=>h(AdsStrategyPanel,{profiles:[{id:'test',account:'Demo',country:'GB',currency:'GBP'},{id:'de',account:'Demo',country:'DE',currency:'EUR'}],store:'Demo',country:'UK'})}).use(ElementPlus).component('TableReset',TableReset).mount('#app')
