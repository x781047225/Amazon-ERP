<script setup>
import {computed,ref,useSlots,useAttrs,nextTick,Fragment} from 'vue'
import Icon from './Icon.vue'
import {useAnchoredPanel} from './useAnchoredPanel.js'
defineOptions({inheritAttrs:false})
const props=defineProps({modelValue:[String,Number],value:[String,Number],disabled:Boolean,options:Array,compact:Boolean})
const emit=defineEmits(['update:modelValue','change']),slots=useSlots(),attrs=useAttrs(),opened=ref(false),trigger=ref(null),panel=ref(null),focused=ref(0)
function text(v){return Array.isArray(v)?v.map(text).join(''):v&&typeof v==='object'?text(v.children):v==null?'':String(v)}
function flatten(v){return v.flatMap(n=>n.type===Fragment?flatten(n.children||[]):n.type==='option'?[{value:n.props?.value??text(n.children),label:text(n.children),disabled:n.props?.disabled}]:[])}
const items=computed(()=>props.options||flatten(slots.default?.()||[])),selected=computed(()=>props.modelValue??props.value),current=computed(()=>items.value.find(o=>String(o.value)===String(selected.value)))
const position=useAnchoredPanel(opened,trigger,panel,()=>null)
function close(){opened.value=false;nextTick(()=>trigger.value?.focus({preventScroll:true}))}
async function open(){if(props.disabled||trigger.value?.matches(':disabled'))return;opened.value=!opened.value;if(!opened.value)return;focused.value=Math.max(0,items.value.findIndex(o=>String(o.value)===String(selected.value)));await nextTick();panel.value?.focus({preventScroll:true})}
function choose(o){if(o.disabled)return;emit('update:modelValue',o.value);emit('change',{target:{value:o.value}});close()}
function key(e){if(e.key==='Escape'||e.key==='Tab'){if(e.key==='Escape')e.preventDefault();close()}else if(['ArrowDown','ArrowUp','Home','End'].includes(e.key)){e.preventDefault();focused.value=e.key==='Home'?0:e.key==='End'?items.value.length-1:(focused.value+(e.key==='ArrowDown'?1:-1)+items.value.length)%items.value.length;panel.value?.querySelectorAll('[role=option]')[focused.value]?.scrollIntoView({block:'nearest'})}else if(e.key==='Enter'||e.key===' '){e.preventDefault();if(items.value[focused.value])choose(items.value[focused.value])}}
</script>
<template><div class="custom-select" :class="attrs.class"><button ref="trigger" type="button" class="custom-select-trigger" :aria-label="attrs['aria-label']||'选择选项'" :disabled="disabled" aria-haspopup="listbox" :aria-expanded="opened" @click="open" @keydown.down.prevent="open"><span>{{current?.label||'请选择'}}</span><Icon name="down" :size="13"/></button><Teleport to="body"><div v-if="opened" class="select-overlay" @click.self="close"><div ref="panel" class="custom-select-panel" :style="position" role="listbox" :aria-label="attrs['aria-label']||'选择选项'" tabindex="-1" @keydown="key"><button v-for="(o,i) in items" :key="o.value" type="button" role="option" :disabled="o.disabled" :aria-selected="String(o.value)===String(selected)" :class="{selected:String(o.value)===String(selected),focused:focused===i}" @click="choose(o)"><span>{{o.label}}</span><span class="select-option-check"><Icon v-if="String(o.value)===String(selected)" name="check" :size="13"/></span></button></div></div></Teleport></div></template>
