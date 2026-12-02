<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { session } from '../router'
import Brand from '../components/Brand.vue'
import HeroArt from '../components/HeroArt.vue'

const router = useRouter()
const username = ref(''), password = ref(''), captcha = ref('')
const nonce = ref(''), image = ref(''), error = ref(''), busy = ref(false), locked = ref(false)

async function loadCaptcha() {
  try {
    const c = await api('/api/auth/captcha')
    nonce.value = c.nonce; image.value = c.image; locked.value = false
  } catch (e) { error.value = e.message; locked.value = e.status === 429 }
}
async function submit() {
  busy.value = true; error.value = ''
  try {
    const r = await api('/api/auth/login', { method: 'POST', body: { username: username.value, password: password.value, captcha: captcha.value, nonce: nonce.value } })
    session.user = r
    router.push(r.role === 'admin' ? '/' : '/client')
  } catch (e) {
    error.value = e.message; captcha.value = ''; await loadCaptcha()
  } finally { busy.value = false }
}
onMounted(loadCaptcha)
</script>

<template>
  <div class="login-shell">
    <section class="login-copy">
      <div class="login-brand"><Brand /> Ghost SMS</div>
      <p class="eyebrow">Messaging infrastructure · live</p>
      <h1>Messages in motion.<br><span>Control in your hands.</span></h1>
      <p>Sign in to your secure routing workspace. Track suppliers, clients and message economics from one clear view.</p>
      <HeroArt />
      <p>Private operations workspace · Ghost SMS</p>
    </section>
    <section class="login-card">
      <h2>Welcome back</h2>
      <p>Sign in with your account to continue.</p>
      <form @submit.prevent="submit">
        <label for="username">Username</label>
        <input id="username" v-model="username" autocomplete="username" required>
        <label for="password">Password</label>
        <input id="password" v-model="password" type="password" autocomplete="current-password" required>
        <label>Numeric captcha</label>
        <div class="captcha"><img v-if="image" :src="image" width="170" height="54" alt="Enter the numeric challenge shown"></div>
        <input v-model="captcha" placeholder="Enter the 6-digit number" inputmode="numeric" pattern="[0-9]{6}" required>
        <div v-if="error" class="err">{{ error }}</div>
        <button type="submit" :disabled="busy || locked">Sign in →</button>
      </form>
      <p style="margin-top:18px">Protected admin and client access</p>
    </section>
  </div>
</template>
