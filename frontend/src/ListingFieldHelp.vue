<script setup lang="ts">
defineProps<{text?:string}>()
</script>
<template><el-tooltip v-if="text" :content="text" placement="top" :show-after="200" :show-on-focus="true" :popper-style="{maxWidth:'430px',whiteSpace:'pre-line',lineHeight:'1.7'}"><button type="button" class="field-help" aria-label="查看填写说明" @click.prevent>!</button></el-tooltip></template>
<style scoped>.field-help{display:inline-flex;align-items:center;justify-content:center;width:15px;height:15px;padding:0;margin-left:7px;border:1px solid #91a398;border-radius:50%;background:transparent;color:#788e80;font:600 11px/1 sans-serif;cursor:help;vertical-align:middle}.field-help:focus-visible{outline:2px solid #247762;outline-offset:3px}</style>
