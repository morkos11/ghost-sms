<script setup>
import { ref, onMounted } from 'vue'
import { api, money, stamp } from '../api'
import Status from '../components/Status.vue'
const data = ref({ client: '', rows: [] })
onMounted(async () => { data.value = await api('/api/ui/client/messages') })
</script>
<template>
  <h2>Client messages · {{ data.client }}</h2>
  <table>
    <thead><tr><th>Time</th><th>Direction</th><th>From</th><th>To</th><th>Message</th><th>Status</th><th>Client charge</th><th>Earnings</th></tr></thead>
    <tbody><tr v-for="(m, i) in data.rows" :key="i"><td>{{ stamp(m.ts) }}</td><td>{{ m.direction }}</td><td>{{ m.src }}</td><td>{{ m.dst }}</td><td>{{ m.body }}</td><td><Status :value="m.status" /></td><td>{{ money(m.charge) }}</td><td>{{ money(m.client_payout) }}</td></tr></tbody>
  </table>
</template>
