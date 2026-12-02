<script setup>
import { ref, reactive, onMounted } from 'vue'
import { api } from '../api'
const rows = ref([]), error = ref('')
const blank = () => ({ name: '', kind: 'http', host: '', port: '', system_id: '', password: '' })
const form = reactive(blank())
async function load() { rows.value = await api('/api/ui/suppliers') }
async function add() {
  error.value = ''
  try {
    await api('/api/ui/suppliers', { method: 'POST', body: { ...form, port: form.port ? Number(form.port) : null } })
    Object.assign(form, blank()); await load()
  } catch (e) { error.value = e.message }
}
onMounted(load)
</script>
<template>
  <h2>Suppliers</h2>
  <form @submit.prevent="add">
    <input v-model="form.name" placeholder="Name" required>
    <select v-model="form.kind"><option>http</option><option>smpp</option></select>
    <input v-model="form.host" placeholder="SMPP host">
    <input v-model="form.port" size="5" placeholder="port">
    <input v-model="form.system_id" placeholder="system_id">
    <input v-model="form.password" placeholder="password">
    <button>Add supplier</button>
  </form>
  <div v-if="error" class="err">{{ error }}</div>
  <p class="note">HTTP suppliers push to <code>POST /api/inbound</code> with header <code>X-Upstream-Token</code>. SMPP suppliers are bound by the switch right after you add them.</p>
  <table>
    <thead><tr><th>ID</th><th>Name</th><th>Kind</th><th>Host</th><th>System ID</th></tr></thead>
    <tbody><tr v-for="r in rows" :key="r.id"><td>{{ r.id }}</td><td>{{ r.name }}</td><td>{{ r.kind }}</td><td>{{ r.host || '' }}:{{ r.port || '' }}</td><td>{{ r.system_id || '' }}</td></tr></tbody>
  </table>
</template>
