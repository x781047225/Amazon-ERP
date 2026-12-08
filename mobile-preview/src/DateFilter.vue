<script setup>
import {ref,computed,nextTick,onBeforeUnmount} from 'vue'
import Icon from './Icon.vue'
import {useAnchoredPanel} from './useAnchoredPanel.js'
const props=defineProps({modelValue:Object,label:String,triggerLabel:String,autoApply:Boolean,validateRange:Function,disabled:Boolean,customOnly:Boolean,months:Boolean,allowToday:{type:Boolean,default:true}})
const emit=defineEmits(['update:modelValue'])
const opened=ref(false),custom=ref(false),start=ref(''),end=ref(''),selecting=ref('start'),error=ref(''),trigger=ref(null),panel=ref(null),month=ref(new Date())
const position=useAnchoredPanel(opened,trigger,panel,()=>custom.value?320:null)
const panelPosition=computed(()=>props.autoApply&&custom.value?{...position.value,top:'50%',transform:'translateY(-50%)',maxHeight:'calc(100dvh - 24px)'}:position.value)
const title=computed(()=>month.value.getFullYear()+'年 '+(month.value.getMonth()+1)+'月')
const format=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`
const days=computed(()=>{const y=month.value.getFullYear(),m=month.value.getMonth(),offset=(new Date(y,m,1).getDay()+6)%7,n=new Date(y,m+1,0).getDate();return [...Array(offset).fill(null),...Array.from({length:n},(_,i)=>({day:i+1,value:format(new Date(y,m,i+1))}))]})
function close(){opened.value=false;nextTick(()=>trigger.value?.focus({preventScroll:true}))}
function open(){if(props.disabled)return;start.value=props.modelValue.start||format(new Date());end.value=props.modelValue.end||start.value;month.value=new Date(start.value+'T12:00:00');custom.value=props.customOnly||props.modelValue.mode==='自定义';selecting.value='start';error.value='';opened.value=true;nextTick(()=>panel.value?.focus({preventScroll:true}))}
function choose(mode){if(mode==='自定义'){custom.value=true;nextTick(()=>panel.value?.focus({preventScroll:true}));return}emit('update:modelValue',{mode});close()}
function move(n){month.value=new Date(month.value.getFullYear(),month.value.getMonth()+n,1)}
function pick(value){
 error.value=''
 if(selecting.value==='start'){
  start.value=value
  if(props.autoApply)end.value=''
  else if(end.value<value)end.value=value
  selecting.value='end'
 }else{
  end.value=value
  if(props.autoApply){apply();return}
  if(value<start.value)start.value=value
  selecting.value='start'
 }
}
function apply(){if(!start.value||!end.value||start.value>end.value||Date.parse(end.value)-Date.parse(start.value)>365*86400000){error.value='请选择有效日期范围，最长366天';return}const message=props.validateRange?.({start:start.value,end:end.value});if(message){error.value=message;return}emit('update:modelValue',{mode:'自定义',start:start.value,end:end.value});close()}
function key(e){if(e.key==='Escape'){e.preventDefault();close()}if(e.key==='Tab'){const nodes=[...panel.value.querySelectorAll('button:not(:disabled)')];if(!nodes.length)return;if(e.shiftKey&&document.activeElement===nodes[0]){e.preventDefault();nodes.at(-1).focus()}else if(!e.shiftKey&&document.activeElement===nodes.at(-1)){e.preventDefault();nodes[0].focus()}}}
onBeforeUnmount(()=>opened.value=false)
</script>
<template><div class="date-filter"><button ref="trigger" type="button" class="date-trigger" :disabled="disabled" :aria-label="(label||'统计')+'时间'" aria-haspopup="dialog" :aria-expanded="opened" @click="open"><span>{{triggerLabel||(customOnly?'选择日期':modelValue.mode)}}</span><Icon name="chevron" :size="13"/></button><Teleport to="body"><div v-if="opened" class="date-overlay" @click.self="close"><section ref="panel" class="date-panel" :class="{'date-calendar-panel':custom,'date-compact':autoApply&&custom}" :style="panelPosition" role="dialog" :aria-label="(label||'统计')+'日期筛选'" tabindex="-1" @keydown="key"><div v-if="custom" class="date-panel-heading"><h3>{{autoApply?(selecting==='start'?'选择开始日期':'选择结束日期'):'选择日期'}}</h3><button type="button" aria-label="关闭日期筛选" @click="close">×</button></div><div v-if="!customOnly" class="date-shortcuts"><button v-for="p in ['今日','昨日','近7天','近30天',...(months?['本月','上月']:[]),'自定义']" :key="p" type="button" :disabled="p==='今日'&&!allowToday" :class="{selected:p==='自定义'?custom:!custom&&modelValue.mode===p}" @click="choose(p)">{{p}}<span class="date-option-check" :style="{visibility:(p==='自定义'?custom:!custom&&modelValue.mode===p)?'visible':'hidden'}">✓</span></button></div><template v-if="custom"><p v-if="autoApply" class="date-compact-range" role="status">{{start||'开始日期'}} 至 {{end||'结束日期'}}</p><div v-else class="date-range-inputs"><button :class="{selected:selecting==='start'}" @click="selecting='start'"><small>开始日期</small>{{start}}</button><span>至</span><button :class="{selected:selecting==='end'}" @click="selecting='end'"><small>结束日期</small>{{end}}</button></div><div class="calendar-heading"><button type="button" aria-label="上个月" @click="move(-1)">‹</button><b>{{title}}</b><button type="button" aria-label="下个月" @click="move(1)">›</button></div><div class="calendar-grid"><small v-for="v in ['一','二','三','四','五','六','日']" :key="v">{{v}}</small><template v-for="(d,i) in days" :key="i"><button v-if="d" type="button" :aria-label="d.value" :class="{endpoint:d.value===start||d.value===end,inrange:d.value>start&&d.value<end}" @click="pick(d.value)">{{d.day}}</button><span v-else></span></template></div><p v-if="error" class="live-error" role="alert">{{error}}</p><p v-if="autoApply" class="date-selection-hint" role="status">{{selecting==='start'?'依次选择开始、结束日期':'选好结束日期后自动确认'}}</p><button v-else type="button" class="mobile-primary" @click="apply">应用日期</button></template></section></div></Teleport></div></template>

<style scoped>
.date-selection-hint{font-size:12px;color:#617c69;margin:8px 0 0;text-align:center}
.date-panel.date-compact{padding:10px}
.date-compact .date-panel-heading{margin-bottom:0}
.date-compact .date-panel-heading button{min-height:32px;min-width:32px}
.date-compact-range{margin:2px 0 4px;font-size:12px;color:#617c69;line-height:20px}
.date-compact .calendar-heading button{min-height:36px}
.date-compact .calendar-grid{gap:2px;margin:4px 0}
.date-compact .calendar-grid small{padding:3px;font-size:11px}
.date-compact .calendar-grid button{min-height:36px}
.date-compact .date-selection-hint{margin-top:4px;font-size:11px}
</style>
