<script setup lang="ts">
import 'vue-sonner/style.css'
import '@/sonner-overrides.css'
import { computed, KeepAlive, onMounted, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterView, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useSystemStore } from '@/stores/system'
import { Toaster } from '@/components/ui/sonner'
import { useTheme } from '@/composables/useTheme'
import { startSessionWatch, useSessionGuard, markSessionActive } from '@/composables/useSessionGuard'
import { toast } from 'vue-sonner'

const { t } = useI18n()

/** Defaults merged into every toast; duration also set on `<Toaster>` for clarity */
const toasterToastOptions = computed(() => ({
  closeButtonAriaLabel: t('toast.closeNotification'),
  classes: {
    title: 'text-sm font-semibold leading-snug tracking-tight text-popover-foreground',
    description: 'text-sm leading-relaxed text-muted-foreground',
  },
}))

const router = useRouter()
const authStore = useAuthStore()
const systemStore = useSystemStore()
const { isDark } = useTheme()
const { sessionEndReason, clearSessionEnd } = useSessionGuard()

function goToLogin() {
  clearSessionEnd()
  router.push('/login')
}

// 会话结束：只弹一次不阻塞的提示，刷新页面不会重复出现
watch(sessionEndReason, (reason) => {
  if (!reason) return
  toast.error(
    reason === 'taken_over' ? t('auth.sessionTakenOver') : t('auth.sessionExpiredTitle'),
    {
      description: reason === 'taken_over'
        ? t('auth.sessionTakenOverDesc')
        : t('auth.sessionExpiredDesc'),
      duration: 10000,
      action: {
        label: t('auth.signInAgain'),
        onClick: goToLogin,
      },
    },
  )
  clearSessionEnd()
})
onMounted(async () => {
  // 会话被别处登录挤掉 / 过期时弹「重新登录」，WebSocket 不会因此断开，必须主动轮询
  startSessionWatch()
  try {
    await authStore.checkSetupStatus()
    if (authStore.needsSetup) {
      router.push('/setup')
      return
    }
  } catch {
  }

  try {
    await authStore.checkAuth()
    if (authStore.isAuthenticated) {
      markSessionActive()
      await systemStore.fetchSystemInfo()
    }
  } catch {
  }
})
</script>

<template>
  <RouterView v-slot="{ Component, route }">
    <KeepAlive v-if="authStore.isAuthenticated">
      <component :is="Component" v-if="route.name === 'Console'" />
    </KeepAlive>
    <component :is="Component" v-if="route.name !== 'Console' || !authStore.isAuthenticated" />
  </RouterView>
  <Toaster
    rich-colors
    close-button
    expand
    position="top-center"
    close-button-position="top-right"
    :theme="isDark ? 'dark' : 'light'"
    :duration="4000"
    :gap="14"
    :offset="{ top: '1rem', right: '1rem', left: '1rem', bottom: '1rem' }"
    :mobile-offset="{ top: 'max(1rem, env(safe-area-inset-top))', bottom: 'max(1rem, env(safe-area-inset-bottom))', left: '1rem', right: '1rem' }"
    :toast-options="toasterToastOptions"
    :container-aria-label="t('toast.notificationsRegion')"
  />
</template>
