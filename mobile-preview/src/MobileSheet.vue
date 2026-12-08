<script setup>
import {ref,onMounted,onBeforeUnmount} from 'vue'
const props=defineProps({label:String,compact:Boolean});defineEmits(['close'])
const bounds=ref({}),keyboardOpen=ref(false),sheet=ref(null)
function resize(){
 const v=window.visualViewport
 bounds.value=v?{top:v.offsetTop+'px',height:v.height+'px',bottom:'auto'}:{}
 keyboardOpen.value=!!v&&document.documentElement.clientHeight-v.height>120
}
onMounted(()=>{resize();window.visualViewport?.addEventListener('resize',resize);window.visualViewport?.addEventListener('scroll',resize)})
onBeforeUnmount(()=>{if(sheet.value?.contains(document.activeElement))document.activeElement.blur();window.visualViewport?.removeEventListener('resize',resize);window.visualViewport?.removeEventListener('scroll',resize)})
</script>
<template><Teleport to="body"><div class="live-overlay mobile-edit-overlay" :style="bounds" @click.self="$emit('close')"><section ref="sheet" class="live-sheet mobile-edit-sheet" :class="{'keyboard-open':keyboardOpen,'compact-price-sheet':compact}" role="dialog" aria-modal="true" :aria-label="label" @keydown.esc="$emit('close')"><slot/></section></div></Teleport></template>
