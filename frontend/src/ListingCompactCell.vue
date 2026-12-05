<script setup lang="ts">
import {ref} from 'vue'
const props=defineProps<{details?:string,expanded?:boolean}>()
const root=ref<HTMLElement|null>(null),text=ref('')
function describe(){
 const read=(node:Node):string=>{
  if(node.nodeType===Node.TEXT_NODE)return node.textContent||''
  if(!(node instanceof HTMLElement)||node.matches('.copy-value,svg'))return ''
  const value=Array.from(node.childNodes).map(read).join(' ')
  return /^(DIV|P|BUTTON)$/.test(node.tagName)?'\n'+value+'\n':value
 }
 text.value=[root.value?read(root.value).split('\n').map(s=>s.replace(/\s+/g,' ').trim()).filter(Boolean).join('\n'):'',props.details].filter(Boolean).join('\n')
}
</script>
<template><el-tooltip :disabled="!text" :content="text" placement="top" :show-after="250" popper-class="listing-full-cell-tooltip"><div ref="root" class="listing-compact-cell" :class="{'listing-compact-cell-expanded':expanded}" tabindex="0" @mouseenter="describe" @focusin="describe"><slot/></div></el-tooltip></template>
<style>
.listing-full-cell-tooltip{white-space:pre-line;max-width:min(560px,90vw);overflow-wrap:anywhere;line-height:1.6}
.listing-compact-cell{line-height:18px;max-height:36px;overflow:hidden;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
.listing-compact-cell.listing-compact-cell-expanded{display:block;max-height:none;overflow:visible;-webkit-line-clamp:unset}
.listing-compact-cell .compact-note{display:none!important}
</style>
