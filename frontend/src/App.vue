<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from './api'
import { session } from './router'
import Brand from './components/Brand.vue'

const route = useRoute()
const router = useRouter()
const links = [['/', 'Dashboard'], ['/clients', 'Clients'], ['/live', 'Live traffic'], ['/failed', 'Failed SMS'], ['/suppliers', 'Suppliers'], ['/ranges', 'Ranges'], ['/numbers', 'Numbers'], ['/messages', 'Messages'], ['/settlements', 'Settlements'], ['/simulate', 'Simulator']]
const showNav = computed(() => route.path !== '/login' && session.user)
const isAdmin = computed(() => session.user && session.user.role === 'admin')

async function logout() {
  await api('/api/auth/logout', { method: 'POST' })
  session.user = null
  router.push('/login')
}
</script>

<template>
  <nav v-if="showNav">
    <b><Brand /> Ghost SMS</b>
    <template v-if="isAdmin">
      <router-link v-for="[to, label] in links" :key="to" :to="to">{{ label }}</router-link>
      <a href="/docs" target="_blank">API docs</a>
    </template>
    <button class="plain" @click="logout">Sign out</button>
  </nav>
  <main v-if="route.path !== '/login'"><router-view /></main>
  <router-view v-else />
</template>
