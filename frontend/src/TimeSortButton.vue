<script setup lang="ts">
defineProps<{label:string,field:string,sortBy:string,sortOrder:string}>()
defineEmits<{sort:[field:string]}>()
</script>
<template><span class="time-sort-header">{{label}}<button type="button" class="time-sort-button" :class="{active:sortBy===field}" :aria-label="label+'排序：'+(sortBy===field?(sortOrder==='asc'?'升序':'降序'):'未排序')" :title="'按'+label+(sortBy===field&&sortOrder==='desc'?'升序':'降序')" @click.stop="$emit('sort',field)">{{sortBy===field?(sortOrder==='asc'?'↑':'↓'):'↕'}}</button></span></template>
<style scoped>.time-sort-header{display:inline-flex;align-items:center;gap:4px}.time-sort-button{border:0;background:transparent;color:#9aa9a2;padding:2px 4px;cursor:pointer;font-size:16px;line-height:20px}.time-sort-button.active,.time-sort-button:hover{color:#217660}.time-sort-button:focus-visible{outline:2px solid #217660;border-radius:3px}</style>
