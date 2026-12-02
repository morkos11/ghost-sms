<script setup>
import { ref, onMounted, watch } from 'vue'
import { api, money, stamp } from '../api'
import Hero from '../components/Hero.vue'
const clients = ref([]), cid = ref(''), period = ref('weekly')
const p = ref(null), hist = ref([]), error = ref('')
async function refresh() {
  error.value = ''
  if (!cid.value) { p.value = null; hist.value = []; return }
  p.value = await api(`/api/ui/settlements/preview?client_id=${cid.value}&period=${period.value}`)
  hist.value = await api('/api/ui/settlements?client_id=' + cid.value)
}
async function pay() {
  error.value = ''
  try { await api(`/api/ui/settlements?client_id=${cid.value}&period=${period.value}`, { method: 'POST' }) } catch (e) { error.value = e.message }
  await refresh()
}
watch([cid, period], refresh)
onMounted(async () => { clients.value = await api('/api/ui/clients'); if (clients.value.length) cid.value = clients.value[0].id })
</script>
<template>
  <Hero eyebrow="Client payout tracking" title="Settlements">Review unpaid earnings, record payouts and check paid history. Weekly admin reporting follows Friday to Friday.</Hero>
  <form @submit.prevent="refresh">
    <label>Client <select v-model="cid"><option v-for="c in clients" :key="c.id" :value="c.id">{{ c.name }}</option></select></label>
    <label>Period <select v-model="period"><option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option></select></label>
    <button type="submit">Refresh preview</button>
  </form>
  <div v-if="p" class="cards">
    <div class="card"><h3>Date range</h3><p style="font-size:17px">{{ p.from_date }} → {{ p.to_date }}</p></div>
    <div class="card"><h3>Messages</h3><p>{{ p.sms_count }}</p></div>
    <div class="card"><h3>Earnings</h3><p>{{ money(p.earnings) }}</p></div>
    <div class="card"><h3>Already paid</h3><p>{{ money(p.settled) }}</p></div>
    <div class="card"><h3>Unpaid</h3><p>{{ money(p.unpaid) }}</p></div>
    <div class="card"><h3>Admin profit</h3><p>{{ money(p.admin_profit) }}</p></div>
  </div>
  <div v-else class="card"><h3>No clients</h3><p>—</p></div>
  <button :disabled="!p || p.unpaid <= 0" @click="pay">Mark displayed amount paid</button>
  <div v-if="error" class="err">{{ error }}</div>
  <h2>Paid history</h2>
  <table v-if="hist.length">
    <thead><tr><th>Paid at</th><th>Period</th><th>Amount</th><th>Status</th></tr></thead>
    <tbody><tr v-for="x in hist" :key="x.id"><td>{{ stamp(x.created_at) }}</td><td>{{ x.from_date }} → {{ x.to_date }}</td><td>{{ x.currency }} {{ Number(x.amount).toFixed(4) }}</td><td><span class="ok">{{ x.status }}</span></td></tr></tbody>
  </table>
  <p v-else>No paid settlements yet.</p>
</template>
