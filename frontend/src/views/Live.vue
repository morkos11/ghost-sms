<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { api } from '../api'
import Hero from '../components/Hero.vue'
import MessageTable from '../components/MessageTable.vue'

const rows = ref([]), total = ref(0), last60 = ref(0), rate = ref(0)
let last = 0, timer
async function tick() {
  try {
    const d = await api('/api/ui/feed?since=' + last)
    total.value = d.total; last60.value = d.last60; rate.value = (d.last5 / 5).toFixed(1)
    if (d.rows.length) {
      last = Math.max(last, ...d.rows.map(r => r.id))
      rows.value = [...d.rows, ...rows.value].slice(0, 200)
    }
  } catch { /* keep polling */ }
}
onMounted(() => { tick(); timer = setInterval(tick, 1000) })
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <Hero eyebrow="Streaming message feed" title="Live traffic">Every message mapped to its client and supplier source.</Hero>
  <div class="cards">
    <div class="card"><h3>Total</h3><p>{{ total }}</p></div>
    <div class="card"><h3>Last 60s</h3><p>{{ last60 }}</p></div>
    <div class="card"><h3>Msgs/sec (5s avg)</h3><p>{{ rate }}</p></div>
  </div>
  <MessageTable :rows="rows" />
</template>
