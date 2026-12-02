<script setup>
import { ref, onMounted } from 'vue'
import { api, clock, stamp } from '../api'
import Status from '../components/Status.vue'
const data = ref({ top: [], rows: [] })
onMounted(async () => { data.value = await api('/api/ui/failed') })
</script>
<template>
  <h2>Failed SMS <small style="color:#94a3b8;font-size:13px">admin only</small></h2>
  <p>Messages that reached the switch but could not be delivered to any client, with the supplier channel and the IP the provider sent them from.</p>
  <h3>Most hit numbers</h3>
  <table>
    <thead><tr><th>Number</th><th>Reason</th><th>Count</th><th>Last seen</th><th>Source</th><th>Sender IP</th></tr></thead>
    <tbody><tr v-for="r in data.top" :key="r.dst + r.status"><td>{{ r.dst }}</td><td>{{ r.reason }}</td><td>{{ r.n }}</td><td>{{ stamp(r.last) }}</td><td>{{ r.via || '-' }}</td><td>{{ r.ip || '-' }}</td></tr></tbody>
  </table>
  <h3>Latest</h3>
  <table>
    <thead><tr><th>Time</th><th>Client</th><th>From</th><th>To</th><th>Message</th><th>Reason</th><th>Source</th><th>Sender IP</th></tr></thead>
    <tbody><tr v-for="m in data.rows" :key="m.id"><td>{{ clock(m.ts) }}</td><td>{{ m.client_name }}</td><td>{{ m.src }}</td><td>{{ m.dst }}</td><td>{{ m.body }}</td><td><Status :value="m.status" /></td><td>{{ m.via || '-' }}</td><td>{{ m.source_ip || '-' }}</td></tr></tbody>
  </table>
</template>
