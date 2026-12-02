<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
const router = useRouter()
const numbers = ref([]), src = ref('Sender'), dst = ref(''), body = ref('Test message 123456'), result = ref(''), error = ref('')
onMounted(async () => { numbers.value = await api('/api/ui/numbers?limit=500'); dst.value = numbers.value[0]?.msisdn || '' })
async function send() {
  error.value = ''
  try { const r = await api('/api/ui/simulate', { method: 'POST', body: { src: src.value, dst: dst.value, body: body.value } }); result.value = r.status; router.push('/messages') }
  catch (e) { error.value = e.message }
}
</script>
<template>
  <h2>Inbound simulator</h2>
  <form @submit.prevent="send">
    <input v-model="src">
    <select v-model="dst"><option v-for="n in numbers" :key="n.msisdn">{{ n.msisdn }}</option></select>
    <input v-model="body" size="30">
    <button>Send inbound</button>
  </form>
  <div v-if="error" class="err">{{ error }}</div>
</template>
