<script setup>
import { ref, onMounted } from 'vue'
import { api } from '../api'
const rows = ref([]), clients = ref([]), ranges = ref([]), error = ref('')
const rangeId = ref(''), clientId = ref('')
async function load() { rows.value = await api('/api/ui/numbers') }
async function assign() {
  error.value = ''
  if (!rangeId.value) { error.value = 'Choose a range'; return }
  try { await api('/api/ui/assign', { method: 'POST', body: { range_id: Number(rangeId.value), client_id: clientId.value ? Number(clientId.value) : null } }); await load() }
  catch (e) { error.value = e.message }
}
onMounted(async () => { [clients.value, ranges.value] = await Promise.all([api('/api/ui/clients'), api('/api/ui/ranges')]); await load() })
</script>
<template>
  <h2>Numbers</h2>
  <form @submit.prevent="assign">
    <select v-model="rangeId"><option value="">Range…</option><option v-for="r in ranges" :key="r.id" :value="r.id">{{ r.id }} · {{ r.name }}</option></select>
    <select v-model="clientId"><option value="">(unassign)</option><option v-for="c in clients" :key="c.id" :value="c.id">{{ c.name }}</option></select>
    <button>Route whole range to client</button>
  </form>
  <div v-if="error" class="err">{{ error }}</div>
  <table>
    <thead><tr><th>Number</th><th>Range</th><th>Routed to</th></tr></thead>
    <tbody><tr v-for="r in rows" :key="r.msisdn"><td>{{ r.msisdn }}</td><td>{{ r.range_name }}</td><td>{{ r.client_name || '-' }}</td></tr></tbody>
  </table>
</template>
