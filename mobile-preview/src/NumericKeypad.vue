<script setup>
import {numericEntry} from './numericEntry.js'
const props=defineProps({modelValue:[String,Number],integer:Boolean,disabled:Boolean})
const emit=defineEmits(['update:modelValue','done'])
function press(key){if(!props.disabled)emit('update:modelValue',numericEntry(props.modelValue,key,props.integer))}
</script>
<template><fieldset class="numeric-keypad" :disabled="disabled" aria-label="数字键盘"><div class="numeric-keypad-toolbar"><button type="button" @click="press('clear')">清空</button><button type="button" @click="emit('done')">完成</button></div><div class="numeric-keypad-grid"><button v-for="digit in ['1','2','3','4','5','6','7','8','9']" :key="digit" type="button" @click="press(digit)">{{digit}}</button><button type="button" :disabled="integer" aria-label="小数点" @click="press('.')">{{integer?'':'.'}}</button><button type="button" @click="press('0')">0</button><button type="button" aria-label="删除一位" @click="press('Backspace')">⌫</button></div></fieldset></template>
<style scoped>
.numeric-keypad{margin:0 0 12px;border:0;padding:0;min-width:0}
.numeric-keypad-toolbar{display:flex;justify-content:space-between;margin-bottom:8px}
.numeric-keypad-toolbar button{font-size:13px;color:#346d53;min-height:32px;padding:4px 10px}
.numeric-keypad-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.numeric-keypad-grid button{min-height:44px;border:1px solid #dce5df;border-radius:8px;background:#eef3ed;font-size:24px;font-weight:550;color:#2c4737;touch-action:manipulation}
.numeric-keypad-grid button:active{background:#d4e4d5}
.numeric-keypad-grid button:disabled{opacity:.35}
</style>
