<script setup>
import {computed,ref,watch} from 'vue'
import {money,num,pct} from './live.js'
const props=defineProps({points:{type:Array,default:()=>[]},currency:String})
const selection=ref(null)
const selected=computed(()=>props.points[selection.value]||null)
watch(()=>props.points,(points,previous)=>{
 if(points[selection.value]?.date!==previous[selection.value]?.date)selection.value=null
})
function selectDate(event){
 if(!event.isPrimary||event.button>0)return
 const bounds=event.currentTarget.getBoundingClientRect()
 const x=(event.clientX-bounds.left)/bounds.width*350
 selection.value=Math.min(props.points.length-1,Math.max(0,Math.floor((x-36)/270*props.points.length)))
}
function followTouch(event){
 if(event.pointerType==='touch'&&event.buttons===1)selectDate(event)
}
function changeByKey(event){
 if(!['ArrowLeft','ArrowRight'].includes(event.key))return
 event.preventDefault()
 const delta=event.key==='ArrowLeft'?-1:1
 selection.value=Math.min(props.points.length-1,Math.max(0,(selection.value??(delta>0?-1:props.points.length))+delta))
}
const max=computed(()=>Math.max(1,...props.points.flatMap(p=>[Number(p.cost)||0,Number(p.clicks)||0])))
const ratioMax=computed(()=>Math.max(20,...props.points.map(p=>Number(p.acos)||0)))
const x=i=>36+(i+.5)*270/props.points.length
const y=(v,m)=>160-Number(v)/m*125
function line(key,m){return props.points.map((p,i)=>p[key]==null?'':`${i&&props.points[i-1][key]!=null?'L':'M'}${x(i)},${y(p[key],m)}`).join(' ')}
</script>
<template><div class="live-chart"><div class="live-legend"><span>▮ 花费</span><span>━ 点击</span><span>━ ACOS</span></div><div class="ad-chart-values" aria-live="polite"><template v-if="selected"><strong>{{selected.date}}</strong><span>花费 <b>{{money(selected.cost,currency)}}</b></span><span>点击 <b>{{num(selected.clicks)}}</b></span><span>ACOS <b>{{pct(selected.acos)}}</b></span></template><span v-else-if="points.length">轻点图表查看当天数据</span></div><p v-if="!points.length" class="live-muted">所选日期暂无已同步日报</p><svg v-else viewBox="0 0 350 190" role="slider" tabindex="0" aria-label="查看指定日期的广告数据" aria-valuemin="0" :aria-valuemax="points.length-1" :aria-valuenow="selection??0" :aria-valuetext="selected?.date||'请选择日期'" @pointerdown="selectDate" @pointermove="followTouch" @keydown="changeByKey"><rect width="350" height="190" fill="transparent"/><line v-if="selected" :x1="x(selection)" :x2="x(selection)" y1="32" y2="160" stroke="#788c80" stroke-dasharray="3 3"/><text x="36" y="14">{{currency}} / 次</text><text x="306" y="14" text-anchor="end">ACOS</text><g v-for="n in [0,.5,1]" :key="n"><line x1="36" x2="306" :y1="y(max*n,max)" :y2="y(max*n,max)" stroke="#dfe7df" stroke-dasharray="4 4"/><text x="31" :y="y(max*n,max)+4" text-anchor="end">{{num(max*n)}}</text><text x="310" :y="y(max*n,max)+4">{{Math.round(ratioMax*n)}}%</text></g><g v-for="(p,i) in points" :key="p.date"><rect v-if="p.cost!=null" :x="x(i)-Math.min(8,90/points.length)" :y="y(p.cost,max)" :width="Math.min(16,180/points.length)" :height="160-y(p.cost,max)" fill="#8fb398" rx="2"><title>{{p.date}} 花费 {{p.cost}} / 点击 {{p.clicks}} / ACOS {{p.acos==null?'—':Number(p.acos).toFixed(2)+'%'}}</title></rect><text v-if="i===0||i===points.length-1||i%Math.ceil(points.length/5)===0" :x="x(i)" y="180" text-anchor="middle">{{p.date?.slice(5)}}</text></g><path :d="line('clicks',max)" fill="none" stroke="#4e88ab" stroke-width="2"/><path :d="line('acos',ratioMax)" fill="none" stroke="#cb9153" stroke-width="2"/></svg></div></template>

<style scoped>
.live-chart svg{touch-action:pan-y;cursor:pointer}
.ad-chart-values{display:flex;flex-wrap:wrap;gap:4px 8px;justify-content:center;align-content:center;min-height:42px;font-size:11px;color:#486356;background:#f1f5f1;border-radius:8px}
.ad-chart-values:empty{display:none}
</style>
