<script setup>
import {computed} from 'vue'
import {num} from './live.js'
const props=defineProps({points:{type:Array,default:()=>[]},currency:String})
const max=computed(()=>Math.max(1,...props.points.flatMap(p=>[Number(p.cost)||0,Number(p.clicks)||0])))
const ratioMax=computed(()=>Math.max(20,...props.points.map(p=>Number(p.acos)||0)))
const x=i=>36+(i+.5)*270/props.points.length
const y=(v,m)=>160-Number(v)/m*125
function line(key,m){return props.points.map((p,i)=>p[key]==null?'':`${i&&props.points[i-1][key]!=null?'L':'M'}${x(i)},${y(p[key],m)}`).join(' ')}
</script>
<template><div class="live-chart"><div class="live-legend"><span>▮ 花费</span><span>━ 点击</span><span>━ ACOS</span></div><p v-if="!points.length" class="live-muted">所选日期暂无已同步日报</p><svg v-else viewBox="0 0 350 190" role="img" aria-label="每日花费柱状图、点击和ACOS折线图"><text x="36" y="14">{{currency}} / 次</text><text x="306" y="14" text-anchor="end">ACOS</text><g v-for="n in [0,.5,1]" :key="n"><line x1="36" x2="306" :y1="y(max*n,max)" :y2="y(max*n,max)" stroke="#dfe7df" stroke-dasharray="4 4"/><text x="31" :y="y(max*n,max)+4" text-anchor="end">{{num(max*n)}}</text><text x="310" :y="y(max*n,max)+4">{{Math.round(ratioMax*n)}}%</text></g><g v-for="(p,i) in points" :key="p.date"><rect v-if="p.cost!=null" :x="x(i)-Math.min(8,90/points.length)" :y="y(p.cost,max)" :width="Math.min(16,180/points.length)" :height="160-y(p.cost,max)" fill="#8fb398" rx="2"><title>{{p.date}} 花费 {{p.cost}} / 点击 {{p.clicks}} / ACOS {{p.acos==null?'—':Number(p.acos).toFixed(2)+'%'}}</title></rect><text v-if="i===0||i===points.length-1||i%Math.ceil(points.length/5)===0" :x="x(i)" y="180" text-anchor="middle">{{p.date?.slice(5)}}</text></g><path :d="line('clicks',max)" fill="none" stroke="#4e88ab" stroke-width="2"/><path :d="line('acos',ratioMax)" fill="none" stroke="#cb9153" stroke-width="2"/></svg></div></template>
