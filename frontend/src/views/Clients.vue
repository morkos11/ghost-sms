<script setup>
import { ref, reactive, onMounted } from 'vue'
import { api, money } from '../api'

const rows = ref([]), error = ref('')
const blank = () => ({ name: '', system_id: '', password: '', login_username: '', login_password: '', balance: 10, rate_in: 0.01, rate_out: 0.02, payout_rate: 0.003, payout_period: 'weekly' })
const form = reactive(blank())
const topups = reactive({})

async function load() { rows.value = await api('/api/ui/clients') }
async function add() {
  error.value = ''
  try { await api('/api/ui/clients', { method: 'POST', body: { ...form } }); Object.assign(form, blank()); await load() }
  catch (e) { error.value = e.message }
}
async function toggle(r) { await api(`/api/ui/clients/${r.id}/failed-access`, { method: 'POST' }); await load() }
async function topup(r) {
  error.value = ''
  try { await api(`/api/ui/clients/${r.id}/topup`, { method: 'POST', body: { amount: Number(topups[r.id] ?? 10) } }); await load() }
  catch (e) { error.value = e.message }
}
onMounted(load)
</script>

<template>
  <h2>Clients</h2>
  <form @submit.prevent="add">
    <input v-model="form.name" placeholder="Name" required>
    <input v-model="form.system_id" placeholder="SMPP system_id" required>
    <input v-model="form.password" placeholder="SMPP password" required>
    <input v-model="form.login_username" placeholder="Client login username" required>
    <input v-model="form.login_password" type="password" placeholder="Client login password (12+ chars)" required>
    <input v-model.number="form.balance" size="6" placeholder="Balance">
    <input v-model.number="form.rate_in" size="6" step="any" placeholder="Rate in">
    <input v-model.number="form.rate_out" size="6" step="any" placeholder="Rate out">
    <input v-model.number="form.payout_rate" size="7" step="any" placeholder="Payout/SMS">
    <select v-model="form.payout_period"><option>daily</option><option>weekly</option><option>monthly</option></select>
    <button>Add client</button>
  </form>
  <div v-if="error" class="err">{{ error }}</div>
  <div class="wrap"><table>
    <thead><tr><th>ID</th><th>Name</th><th>SMPP user</th><th>API key</th><th>Balance</th><th>Rate in/out</th><th>Payout rate / period</th><th>Numbers</th><th>Failed SMS view</th><th>Top up</th></tr></thead>
    <tbody>
      <tr v-for="r in rows" :key="r.id">
        <td>{{ r.id }}</td><td>{{ r.name }}</td><td>{{ r.system_id }}</td><td><code>{{ r.api_key }}</code></td>
        <td>{{ money(r.balance, 3) }}</td><td>{{ r.rate_in }}/{{ r.rate_out }}</td>
        <td>{{ money(r.payout_rate) }} / {{ r.payout_period }}</td><td>{{ r.n }}</td>
        <td><button :class="r.can_view_failed ? 'on' : 'off'" @click="toggle(r)">{{ r.can_view_failed ? 'ON' : 'OFF' }}</button></td>
        <td><form class="inline" @submit.prevent="topup(r)"><input v-model="topups[r.id]" placeholder="10" size="4"><button>+</button></form></td>
      </tr>
    </tbody>
  </table></div>
</template>
