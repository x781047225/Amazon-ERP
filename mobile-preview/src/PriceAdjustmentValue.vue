<script setup>
import {computed} from 'vue'
import AdAdjustmentValue from './AdAdjustmentValue.vue'
import {pricePresentation} from './pricePresentation.js'

const props=defineProps({listing:Object,field:String})
const display=computed(()=>pricePresentation(props.listing,props.field))
</script>

<template>
 <AdAdjustmentValue v-bind="display" :empty-label="field==='sale_price'?'未设置':'—'"/>
</template>
