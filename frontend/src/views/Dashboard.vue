<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { api, money } from '../api'
import Hero from '../components/Hero.vue'
import MessageTable from '../components/MessageTable.vue'

const data = ref({ cards: {}, rows: [] })
let timer
async function load() { data.value = await api('/api/ui/dashboard') }
onMounted(() => { load(); timer = setInterval(load, 5000) })
onUnmounted(() => clearInterval(timer))
const cards = () => {
  const c = data.value.cards
  return [['Messages', c.messages], ['Last hour', c.last_hour], ['Inbound', c.inbound], ['Outbound', c.outbound], ['Admin revenue', money(c.admin_revenue, 3)], ['Supplier cost', money(c.supplier_cost, 3)], ['Numbers', c.numbers], ['Clients', c.clients]]
}
</script>

<template>
  <Hero eyebrow="Operations overview" title="Messaging, in focus.">Live routing performance, client delivery and revenue at a glance.</Hero>
  <div class="cards"><div class="card" v-for="[k, v] in cards()" :key="k"><h3>{{ k }}</h3><p>{{ v ?? 0 }}</p></div></div>
  <h2>Live traffic</h2>
  <MessageTable :rows="data.rows" />
</template>
