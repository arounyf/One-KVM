import { ref } from 'vue'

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
