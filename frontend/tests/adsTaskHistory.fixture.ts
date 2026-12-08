import {createApp,h} from 'vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import '../src/style.css'
import AdsSearchTaskStatus from '../src/AdsSearchTaskStatus.vue'
import {session} from '../src/session'
import * as taskJobs from '../src/adsSearchJobs'
;(window as any).__adsTaskFixture={session,taskJobs}
session.value={id:999,username:'task-fixture',is_admin:true,active:true,stores:['Demo'],default_store:'Demo',current_store:'Demo'}
createApp({render:()=>h('div',{style:'display:flex;justify-content:flex-end;background:#263548;padding:15px'},[h(AdsSearchTaskStatus)])}).use(ElementPlus).mount('#app')
