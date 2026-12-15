import {createApp,h} from 'vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import AdsStrategyPanel from '../src/AdsStrategyPanel.vue'
import TaskCenter from '../src/AdsSearchTaskStatus.vue'
import TableReset from '../src/TableReset.vue'
import {session} from '../src/session'
session.value={id:999,username:'strategy-fixture',is_admin:true,active:true,stores:['Demo'],default_store:'Demo',current_store:'Demo'}
createApp({render:()=>[h(TaskCenter),h(AdsStrategyPanel,{profiles:[{id:'111',account:'Demo',country:'UK',account_type:'seller'},{id:'222',account:'Demo',country:'UK',account_type:'vendor'},{id:'333',account:'Other',country:'UK',account_type:'seller'}],store:'Demo',country:'UK'})]}).use(ElementPlus).component('TableReset',TableReset).mount('#app')
