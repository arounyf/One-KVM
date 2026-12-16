"""会话结束提示修复（2026-12-02）。

问题：
1. useSessionGuard 的轮询把**任何 401** 都当成“会话结束”，冷启动/未登录/主动退出
   也会弹全屏对话框（不该出的时候也出）。
2. 全屏对话框是阻塞的，而且刷新页面后轮询会立刻再次触发，所以“刷新也关不掉”。
3. 用户只想要一个提示，不希望一直挡着。

改法：
- 用 sessionStorage 标记“本标签页建立过有效会话”，只有真正的 200 → 401 才算会话结束；
  单纯未登录（Not authenticated）/冷启动一律静默，交给路由跳登录页。
- 提示一次后立刻清掉标记，刷新页面不会再弹。
- 全屏对话框换成 sonner toast（10 秒、可关闭、带“重新登录”操作），不再阻塞画面。
- 登录成功/退出登录同步标记；路由守卫不再自己弹 toast，统一走 notifySessionEnd。

用法：
    python3 tools/one-kvm-custom/patch-session-notify.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if marker in s:
        print(f"[SKIP] {rel}（已打过）")
        return
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次（需要 1 次） -> {old[:80]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


# ---- 1) 重写 useSessionGuard.ts ----
guard_path = os.path.join(ROOT, "web/src/composables/useSessionGuard.ts")
if "markSessionActive" in open(guard_path, encoding="utf-8").read():
    print("[SKIP] useSessionGuard.ts（已打过）")
else:
    open(guard_path, "w", encoding="utf-8", newline="\n").write(
        """import { ref } from 'vue'

export type SessionEndReason = 'taken_over' | 'expired'

const sessionEndReason = ref<SessionEndReason | null>(null)

// 本标签页是否建立过有效会话。
// sessionStorage 让“刷新后仍知道刚才登录过”，但真正检测到会话结束后会立刻清掉，
// 所以“被挤掉后刷新”不会再弹一次。
const ACTIVE_KEY = 'okvm.sessionActive'
let activeInMemory = false

export function markSessionActive() {
  activeInMemory = true
  try {
    sessionStorage.setItem(ACTIVE_KEY, '1')
  } catch {
    // 隐私模式/禁用 storage：退化为只在当前页面内有效
  }
}

export function markSessionInactive() {
  activeInMemory = false
  try {
    sessionStorage.removeItem(ACTIVE_KEY)
  } catch {
    // ignore
  }
}

function hasActiveSession(): boolean {
  if (activeInMemory) return true
  try {
    return sessionStorage.getItem(ACTIVE_KEY) === '1'
  } catch {
    return false
  }
}

/**
 * 会话失效（被别处登录挤掉 / 过期）时调用。
 * - 冷启动/未登录时残留的旧 cookie 返回 401 不算“会话结束”，避免刷新就弹窗
 * - 只提示一次；提示后清掉标记，刷新页面不会再出现
 */
export function notifySessionEnd(reason: SessionEndReason) {
  if (!hasActiveSession()) return
  markSessionInactive()
  if (sessionEndReason.value) return
  sessionEndReason.value = reason
}

export function clearSessionEnd() {
  sessionEndReason.value = null
}

export function useSessionGuard() {
  return { sessionEndReason, notifySessionEnd, clearSessionEnd }
}

let watchTimer: number | null = null

/**
 * 轮询 /api/auth/check：会话被别处登录挤掉（后端返回 401 + Logged in elsewhere）时提示。
 * WebSocket 不会因会话撤销而断开，所以必须主动探测。
 */
export function startSessionWatch(intervalMs = 5000) {
  if (watchTimer !== null) return
  watchTimer = window.setInterval(async () => {
    // 登录页不探测（那里的 401 只是「还没登录」）
    if (window.location.pathname.startsWith('/login')) return
    try {
      const res = await fetch('/api/auth/check', { credentials: 'include' })
      if (res.ok) {
        // 会话正常：记录标记，并收起之前的提示
        markSessionActive()
        if (sessionEndReason.value) sessionEndReason.value = null
        return
      }
      if (res.status !== 401) return

      const text = (await res.text()).toLowerCase()
      // 单纯未登录（冷启动 / 主动退出）：不算会话结束
      if (text.includes('not authenticated')) {
        markSessionInactive()
        return
      }
      if (text.includes('logged in elsewhere')) {
        notifySessionEnd('taken_over')
      } else if (text.includes('session expired')) {
        notifySessionEnd('expired')
      }
    } catch {
      // 网络抖动忽略，下一轮再试
    }
  }, intervalMs)
}
"""
    )
    print("[OK] useSessionGuard.ts 重写")

# ---- 2) App.vue：去掉全屏对话框，改成一次性 toast ----
patch("web/src/App.vue", [
    (
        "import { computed, KeepAlive, onMounted } from 'vue'",
        "import { computed, KeepAlive, onMounted, watch } from 'vue'",
    ),
    (
        "import { useTheme } from '@/composables/useTheme'\n"
        "import { startSessionWatch, useSessionGuard } from '@/composables/useSessionGuard'\n"
        "import { Button } from '@/components/ui/button'",
        "import { useTheme } from '@/composables/useTheme'\n"
        "import { startSessionWatch, useSessionGuard, markSessionActive } from '@/composables/useSessionGuard'\n"
        "import { toast } from 'vue-sonner'",
    ),
    (
        """function goToLogin() {
  clearSessionEnd()
  router.push('/login')
}""",
        """function goToLogin() {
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
})""",
    ),
    (
        """    await authStore.checkAuth()
    if (authStore.isAuthenticated) {
      await systemStore.fetchSystemInfo()
    }""",
        """    await authStore.checkAuth()
    if (authStore.isAuthenticated) {
      markSessionActive()
      await systemStore.fetchSystemInfo()
    }""",
    ),
    (
        """  <div
    v-if="sessionEndReason"
    class="fixed inset-0 z-[100] flex items-center justify-center bg-black/50 p-4 backdrop-blur-sm"
  >
    <div class="w-full max-w-sm rounded-xl border bg-background p-5 shadow-2xl">
      <h2 class="text-base font-semibold">
        {{ sessionEndReason === 'taken_over'
          ? t('auth.sessionTakenOver')
          : t('auth.sessionExpiredTitle') }}
      </h2>
      <p class="mt-2 text-sm leading-6 text-muted-foreground">
        {{ sessionEndReason === 'taken_over'
          ? t('auth.sessionTakenOverDesc')
          : t('auth.sessionExpiredDesc') }}
      </p>
      <div class="mt-4 flex justify-end">
        <Button size="sm" @click="goToLogin()">{{ t('auth.signInAgain') }}</Button>
      </div>
    </div>
  </div>
""",
        "",
    ),
], marker="watch(sessionEndReason")

# ---- 3) 路由守卫：统一走 notifySessionEnd ----
patch("web/src/router/index.ts", [
    (
        """import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { toast } from 'vue-sonner'
import i18n from '@/i18n'
import { ApiError } from '@/api/request'
import { useAuthStore } from '@/stores/auth'""",
        """import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { ApiError } from '@/api/request'
import { useAuthStore } from '@/stores/auth'
import { markSessionActive, notifySessionEnd } from '@/composables/useSessionGuard'""",
    ),
    (
        """let sessionExpiredNotified = false
// 只有本次打开页面后曾经登录成功过，才把 401 当成"会话过期"提示；
// 首次加载时残留的旧 cookie 应该静默跳登录页，不要每次刷新都弹窗。
let wasAuthenticated = false

function t(key: string, params?: Record<string, unknown>): string {
  return String(i18n.global.t(key, params as any))
}

""",
        "",
    ),
    (
        """        if (e instanceof ApiError && e.status === 401 && wasAuthenticated && !sessionExpiredNotified) {
          const normalized = e.message.toLowerCase()
          const isLoggedInElsewhere = normalized.includes('logged in elsewhere')
          const isSessionExpired = normalized.includes('session expired')
          if (isLoggedInElsewhere || isSessionExpired) {
            sessionExpiredNotified = true
            const titleKey = isLoggedInElsewhere ? 'auth.loggedInElsewhere' : 'auth.sessionExpired'
            toast.error(t(titleKey), {
              description: e.message,
              duration: 3000,
            })
          }
        }""",
        """        if (e instanceof ApiError && e.status === 401) {
          const normalized = e.message.toLowerCase()
          const isLoggedInElsewhere = normalized.includes('logged in elsewhere')
          const isSessionExpired = normalized.includes('session expired')
          if (isLoggedInElsewhere || isSessionExpired) {
            notifySessionEnd(isLoggedInElsewhere ? 'taken_over' : 'expired')
          }
        }""",
    ),
    (
        """  if (authStore.isAuthenticated) wasAuthenticated = true
  next()""",
        """  if (authStore.isAuthenticated) markSessionActive()
  next()""",
    ),
], marker="notifySessionEnd(isLoggedInElsewhere")

# ---- 4) 登录/退出同步标记 ----
patch("web/src/stores/auth.ts", [
    (
        "import { authApi, systemApi, type AuthLoginResponse } from '@/api'",
        "import { authApi, systemApi, type AuthLoginResponse } from '@/api'\n"
        "import { markSessionActive, markSessionInactive } from '@/composables/useSessionGuard'",
    ),
    (
        """      if (result.next === 'authenticated') {
        isAuthenticated.value = true
        user.value = username
        pendingUsername = null""",
        """      if (result.next === 'authenticated') {
        isAuthenticated.value = true
        user.value = username
        pendingUsername = null
        markSessionActive()""",
    ),
    (
        """    } finally {
      isAuthenticated.value = false
      user.value = null
    }""",
        """    } finally {
      isAuthenticated.value = false
      user.value = null
      markSessionInactive()
    }""",
    ),
], marker="markSessionInactive")

print("会话提示修复补丁完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
