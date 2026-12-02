import {createApp,h,ref} from 'vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import HomeFinancialCards from '../src/HomeFinancialCards.vue'
createApp({setup(){const market=ref('');return()=>h('div',[
 h('select',{'aria-label':'测试站点',value:market.value,onChange:(e:Event)=>market.value=(e.target as HTMLSelectElement).value},[h('option',{value:''},'全部站点'),h('option',{value:'UK'},'英国')]),
 h(HomeFinancialCards,{store:'Demo',market:market.value,currency:'GBP',refresh:0})])}}).use(ElementPlus).mount('#app')
