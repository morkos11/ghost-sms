<script setup>
import { ref, reactive, onMounted } from 'vue'
import { api } from '../api'
const rows = ref([]), error = ref('')
const blank = () => ({ name: '', country: '', prefix: '', count: 10, cost: 0.005, max_per_cli_number: '', max_per_cli_range: '' })
const form = reactive(blank())
async function load() { rows.value = await api('/api/ui/ranges') }
async function add() {
  error.value = ''
  const n = v => (v === '' || v === null ? null : Number(v))
  try {
    await api('/api/ui/ranges', { method: 'POST', body: { ...form, count: Number(form.count), cost: Number(form.cost), max_per_cli_number: n(form.max_per_cli_number), max_per_cli_range: n(form.max_per_cli_range) } })
    Object.assign(form, blank()); await load()
  } catch (e) { error.value = e.message }
}
onMounted(load)
</script>
<template>
  <h2>Ranges</h2>
  <form @submit.prevent="add">
    <input v-model="form.name" placeholder="Range name" required>
    <input v-model="form.country" size="3" placeholder="CC">
    <input v-model="form.prefix" placeholder="Prefix" required>
    <input v-model="form.count" size="5">
    <input v-model="form.cost" size="6">
    <input v-model="form.max_per_cli_number" placeholder="Per-CLI/number cap" size="17">
    <input v-model="form.max_per_cli_range" placeholder="Per-CLI/range cap" size="17">
    <button>Add range + generate numbers</button>
  </form>
  <div v-if="error" class="err">{{ error }}</div>
  <table>
    <thead><tr><th>ID</th><th>Name</th><th>Country</th><th>Prefix</th><th>Cost/SMS</th><th>Per-CLI/number cap</th><th>Per-CLI/range cap</th><th>Numbers</th></tr></thead>
    <tbody><tr v-for="r in rows" :key="r.id"><td>{{ r.id }}</td><td>{{ r.name }}</td><td>{{ r.country || '-' }}</td><td>{{ r.prefix }}</td><td>{{ r.cost }}</td><td>{{ r.max_per_cli_number || 'No limit' }}</td><td>{{ r.max_per_cli_range || 'No limit' }}</td><td>{{ r.n }}</td></tr></tbody>
  </table>
</template>
