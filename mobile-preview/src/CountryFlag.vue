<script setup>
import {computed} from 'vue'
import {countries} from './live.js'
const props=defineProps({country:String})
const code=computed(()=>String(props.country||'').trim().toUpperCase())
const flag=computed(()=>{
 if(!countries[code.value])return ''
 const iso=code.value==='UK'?'GB':code.value
 return [...iso].map(letter=>String.fromCodePoint(0x1f1e6+letter.charCodeAt(0)-65)).join('')
})
</script>
<template><span v-if="flag" class="country-flag" aria-hidden="true">{{flag}}</span></template>
<style scoped>
.country-flag{display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;width:17px;height:14px;vertical-align:-2px;font-family:"Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji",sans-serif;font-size:14px;font-weight:400;line-height:1}
</style>
