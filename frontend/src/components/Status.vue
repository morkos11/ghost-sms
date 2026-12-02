<script setup>
import { computed } from 'vue'
const props = defineProps({ value: String })
const cls = computed(() => props.value === 'DELIVERED_OVER_LIMIT' ? 'warn' : ['DELIVERED', 'SENT'].includes(props.value) ? 'ok' : 'bad')
const label = computed(() => props.value === 'DELIVERED_OVER_LIMIT' ? 'OVER LIMIT · CLIENT $0' : props.value)
</script>
<template><span :class="cls">{{ label }}</span></template>
