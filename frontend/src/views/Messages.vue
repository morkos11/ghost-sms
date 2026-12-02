<script setup>
import { ref, onMounted } from 'vue'
import { api } from '../api'
import MessageTable from '../components/MessageTable.vue'
const rows = ref([])
onMounted(async () => { rows.value = await api('/api/ui/messages') })
</script>
<template><h2>Message log</h2><MessageTable :rows="rows" /></template>
