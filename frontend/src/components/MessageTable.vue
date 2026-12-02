<script setup>
import { clock, money } from '../api'
import Status from './Status.vue'
defineProps({ rows: Array, id: String })
</script>
<template>
  <table :id="id">
    <thead><tr><th>Time</th><th>Dir</th><th>Client</th><th>Supplier / Via</th><th>From</th><th>To</th><th>Body</th><th>Status</th><th>Admin revenue</th><th>Client payout</th></tr></thead>
    <tbody>
      <tr v-for="m in rows" :key="m.id">
        <td>{{ clock(m.ts) }}</td><td>{{ m.direction }}</td><td>{{ m.client_name }}</td><td>{{ m.supplier_name }}</td>
        <td>{{ m.src }}</td><td>{{ m.dst }}</td><td>{{ (m.body || '').slice(0, 80) }}</td>
        <td><Status :value="m.status" /></td><td>{{ money(m.admin_revenue) }}</td><td>{{ money(m.client_payout) }}</td>
      </tr>
    </tbody>
  </table>
</template>
