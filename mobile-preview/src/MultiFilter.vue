<script setup>
import {ref,computed,nextTick} from 'vue'
import Icon from './Icon.vue'
import {useAnchoredPanel} from './useAnchoredPanel.js'
const props=defineProps({modelValue:Array,options:Array,label:String,allLabel:String})
const emit=defineEmits(['update:modelValue','change'])
const open=ref(false),draft=ref([]),root=ref(null),trigger=ref(null),panel=ref(null)
const position=useAnchoredPanel(open,trigger,panel)
const caption=computed(()=>props.modelValue.length===0?'未选'+props.label:props.modelValue.length===props.options.length?props.allLabel:props.modelValue.length===1?props.options.find(o=>o.value===props.modelValue[0])?.label:props.label+' ('+props.modelValue.length+')')
function toggle(){if(!open.value)draft.value=[...props.modelValue];open.value=!open.value}
function apply(){emit('update:modelValue',[...draft.value]);emit('change');open.value=false}
function only(value){draft.value=[value];apply()}
function close(){open.value=false;nextTick(()=>trigger.value?.focus({preventScroll:true}))}
</script>
<template>
<div ref="root" class="multi-filter" @keydown.esc="open=false">
<button ref="trigger" class="multi-trigger" :aria-label="label+'筛选'" aria-haspopup="dialog" :aria-expanded="open" @click="toggle"><span>{{caption}}</span><Icon name="down" :size="12"/></button>
<Teleport to="body"><div v-if="open" class="select-overlay" @click.self="close" @keydown.esc="close"><div ref="panel" class="multi-menu" :style="position" role="dialog" :aria-label="label+'多选'">
<div class="multi-actions"><span>已选 {{draft.length}}</span><button class="text-button" @click="draft=options.map(o=>o.value)">全选</button><button class="text-button" @click="draft=[]">清空</button></div>
<div class="multi-options"><div v-for="o in options" :key="o.value" class="multi-option"><label><input type="checkbox" v-model="draft" :value="o.value"/><span>{{o.label}}</span></label><button type="button" class="select-only" :aria-label="'仅选'+o.label" title="仅选此项" @click="only(o.value)">仅选</button></div></div>
<div class="multi-footer"><button class="text-button" @click="open=false">取消</button><button class="primary" @click="apply">确定</button></div>
</div></div></Teleport>
</div>
</template>
