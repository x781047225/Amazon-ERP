<script setup>
import {computed,ref} from 'vue'
import {num} from './live.js'

const props=defineProps({today:Array,yesterday:Array,field:String,unit:String,busy:Boolean})
const selected=ref(null)
const labels=[0,4,8,12,16,20,23]
const plot={left:12,right:270,top:48,bottom:144,width:320}
const axisStep=computed(()=>{
 const highest=Math.max(1,...[...props.today,...props.yesterday].map(row=>Number(row[props.field])||0))
 const target=Math.max(1,highest/3)
 const magnitude=10**Math.floor(Math.log10(target))
 return magnitude*[1,2,5,10].find(step=>step*magnitude>=target)
})
const ticks=computed(()=>[0,1,2,3].map(index=>index*axisStep.value))
const x=hour=>plot.left+hour*(plot.right-plot.left)/23
const y=value=>plot.bottom-value/(3*axisStep.value)*(plot.bottom-plot.top)
const valueAt=(rows,hour)=>rows.find(row=>row.hour===hour)?.[props.field]
const currentHour=computed(()=>selected.value??props.today.findLast(row=>row[props.field]!=null)?.hour??0)
const label=hour=>String(hour).padStart(2,'0')+':00'
const axisNumber=new Intl.NumberFormat('zh-CN',{notation:'compact',maximumFractionDigits:1})
function displayValue(rows){
 const value=valueAt(rows,currentHour.value)
 if(value==null)return '—'
 return props.field==='units'?num(value)+' 件':props.unit+num(value)
}
const clamp=hour=>Math.max(0,Math.min(23,hour))
function selectAt(event){
 if(!event.isPrimary||event.button>0)return
 const bounds=event.currentTarget.getBoundingClientRect()
 const viewX=(event.clientX-bounds.left)*plot.width/bounds.width
 selected.value=clamp(Math.round((viewX-plot.left)*23/(plot.right-plot.left)))
}
function followTouch(event){
 if(event.isPrimary&&event.pointerType==='touch'&&event.buttons===1)selectAt(event)
}
function onKey(event){
 const destinations={ArrowLeft:currentHour.value-1,ArrowRight:currentHour.value+1,Home:0,End:23}
 if(!(event.key in destinations))return
 event.preventDefault()
 selected.value=clamp(destinations[event.key])
}
function line(rows){
 let continues=false
 return rows.map(row=>{
  const value=row[props.field]
  if(value==null){continues=false;return ''}
  const point=(continues?'L':'M')+x(row.hour)+','+y(value)
  continues=true
  return point
 }).join(' ')
}
</script>

<template>
 <div class="hourly-sales">
  <div class="chart-unit">按站点当地小时 · {{unit}}</div>
  <template v-if="today.length||yesterday.length">
   <div class="hourly-chart">
    <div class="hourly-values" aria-live="polite">
     <strong>{{label(currentHour)}}</strong>
     <span class="hourly-today">今日 <b>{{displayValue(today)}}</b></span>
     <span class="hourly-yesterday">昨日 <b>{{displayValue(yesterday)}}</b></span>
    </div>
    <svg viewBox="0 0 320 165" role="slider" tabindex="0" aria-label="查看指定小时"
         aria-valuemin="0" aria-valuemax="23" :aria-valuenow="currentHour" :aria-valuetext="label(currentHour)"
         @pointerdown="selectAt" @pointermove="followTouch" @keydown="onKey">
     <rect :x="0" :y="plot.top-6" :width="plot.width" :height="165-plot.top+6" fill="transparent"/>
     <g aria-hidden="true">
      <template v-for="tick in ticks" :key="tick">
       <line :x1="plot.left" :x2="plot.right" :y1="y(tick)" :y2="y(tick)" stroke="#dce7de" stroke-dasharray="3 3"/>
       <text :x="plot.right+6" :y="y(tick)" dominant-baseline="middle" class="hourly-axis">{{axisNumber.format(tick)}}</text>
      </template>
      <line :x1="x(currentHour)" :x2="x(currentHour)" :y1="plot.top" :y2="plot.bottom" stroke="#aabcb0"/>
      <path :d="line(yesterday)" fill="none" stroke="#517a9b" stroke-width="2"/>
      <path :d="line(today)" fill="none" stroke="#2e7555" stroke-width="2"/>
      <template v-for="[rows,color] in [[today,'#2e7555'],[yesterday,'#517a9b']]" :key="color">
       <circle v-if="valueAt(rows,currentHour)!=null" :cx="x(currentHour)" :cy="y(valueAt(rows,currentHour))" r="3.5" :fill="color"/>
      </template>
      <text v-for="hour in labels" :key="hour" :x="x(hour)" y="160" text-anchor="middle" class="hourly-axis">{{label(hour).slice(0,2)}}</text>
     </g>
    </svg>
   </div>
  </template>
  <p v-else class="empty">{{busy?'正在加载…':'暂无分时数据'}}</p>
 </div>
</template>

<style scoped>
.hourly-chart{position:relative}
.hourly-chart svg{display:block;width:100%;cursor:pointer;touch-action:pan-y}
.hourly-axis{fill:#63786b;font-size:10px}
.hourly-values{position:absolute;z-index:1;top:3%;inset-inline:0;pointer-events:none;display:flex;justify-content:center;flex-wrap:wrap;gap:4px 10px;padding:6px;font-size:12px;background:#f1f5f1;border-radius:8px;font-variant-numeric:tabular-nums}
.hourly-today{color:#2e7555}
.hourly-yesterday{color:#517a9b}
</style>
