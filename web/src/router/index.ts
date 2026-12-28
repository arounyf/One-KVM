import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { ApiError } from '@/api/request'
import { useAuthStore } from '@/stores/auth'
import { notifySessionEnd } from '@/composables/useSessionGuard'

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/LoginView.vue'),
    meta: { requiresAuth: false },
  },
  {
    path: '/setup',
    name: 'Setup',
    component: () => import('@/views/SetupView.vue'),
    meta: { requiresAuth: false },
  },
  {
    path: '/',
    name: 'Console',
    component: () => import('@/views/ConsoleView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/settings',
    name: 'Settings',
    component: () => import('@/views/SettingsView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/terminal',
    name: 'Terminal',
    component: () => import('@/views/TerminalView.vue'),
    meta: { requiresAuth: true },
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach(async (to, _from, next) => {
  const authStore = useAuthStore()

  const shouldCheckSetup = to.name === 'Setup' || !authStore.initialized
  if (shouldCheckSetup) {
    try {
      await authStore.checkSetupStatus()
    } catch {
    }
  }

  if (authStore.needsSetup) {
    if (to.name !== 'Setup') {
      return next({ name: 'Setup' })
    }
  } else if (authStore.initialized && to.name === 'Setup') {
    if (!authStore.isAuthenticated) {
      try {
        await authStore.checkAuth()
      } catch {
      }
    }

    return next({ name: authStore.isAuthenticated ? 'Console' : 'Login' })
  }

  if (to.meta.requiresAuth !== false) {
    if (!authStore.isAuthenticated) {
      try {
        await authStore.checkAuth()
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          const normalized = e.message.toLowerCase()
          const isLoggedInElsewhere = normalized.includes('logged in elsewhere')
          const isSessionExpired = normalized.includes('session expired')
          if (isLoggedInElsewhere || isSessionExpired) {
            notifySessionEnd(isLoggedInElsewhere ? 'taken_over' : 'expired')
          }
        }
      }

      if (!authStore.isAuthenticated) {
        return next({ name: 'Login', query: { redirect: to.fullPath } })
      }
    }

  }

  // router guard no longer marks active: authStore.isAuthenticated can be stale
  // after a takeover, which made "重新登录" re-arm the marker and pop again.
  next()
})

export default router
