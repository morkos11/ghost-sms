import { createRouter, createWebHistory } from 'vue-router'
import { api } from './api'
import Login from './views/Login.vue'
import Dashboard from './views/Dashboard.vue'
import Clients from './views/Clients.vue'
import Live from './views/Live.vue'
import Failed from './views/Failed.vue'
import Suppliers from './views/Suppliers.vue'
import Ranges from './views/Ranges.vue'
import Numbers from './views/Numbers.vue'
import Messages from './views/Messages.vue'
import Settlements from './views/Settlements.vue'
import Simulator from './views/Simulator.vue'
import ClientPortal from './views/ClientPortal.vue'

export const session = { user: null }

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', component: Login, meta: { public: true } },
    { path: '/', component: Dashboard },
    { path: '/clients', component: Clients },
    { path: '/live', component: Live },
    { path: '/failed', component: Failed },
    { path: '/suppliers', component: Suppliers },
    { path: '/ranges', component: Ranges },
    { path: '/numbers', component: Numbers },
    { path: '/messages', component: Messages },
    { path: '/settlements', component: Settlements },
    { path: '/simulate', component: Simulator },
    { path: '/client', component: ClientPortal, meta: { client: true } },
    { path: '/:pathMatch(.*)*', redirect: '/' }
  ]
})

router.beforeEach(async to => {
  if (to.meta.public) return true
  try { session.user = await api('/api/auth/me') } catch { session.user = null; return '/login' }
  if (session.user.role === 'client' && !to.meta.client) return '/client'
  if (session.user.role === 'admin' && to.meta.client) return '/'
  return true
})

export default router
