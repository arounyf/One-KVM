<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ExternalLink, Terminal, Trash2, X } from 'lucide-vue-next'
import { Button } from '@/components/ui/button'
import { useConsoleAppearance } from '@/composables/useConsoleAppearance'
import { terminalTheme, terminalUrl } from '@/lib/terminalTheme'

const props = defineProps<{
  open: boolean
  /** 渲染成可停靠面板（控制台右侧栏），而不是浮窗 */
  docked?: boolean
}>()

const emit = defineEmits<{
  (e: 'update:open', value: boolean): void
}>()

const { t } = useI18n()
const consoleAppearance = useConsoleAppearance()

// 首次打开后保持 iframe 挂载：关闭弹窗不断开会话，下次打开继续原任务
const terminalFrame = ref<HTMLIFrameElement | null>(null)

async function clearTerminal() {
  if (!window.confirm(t('extensions.ttyd.clearConfirm'))) return
  try {
    await fetch('/api/terminal/reset', {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
    })
  } catch {
    // 接口失败时仍然重载，避免弹窗卡住
  }
  const frame = terminalFrame.value
  window.setTimeout(() => {
    try {
      frame?.contentWindow?.location.reload()
    } catch {
      if (frame) frame.src = frame.src
    }
  }, 300)
}

// 终端固定使用深色主题，不跟随应用明暗切换
const terminalSrc = terminalUrl()
const terminalBackground = terminalTheme().background

function openTerminalInNewTab() {
  window.open(terminalSrc, '_blank', 'noopener')
}

function hideFrameScrollbars(event: Event) {
  const frame = event.currentTarget as HTMLIFrameElement | null
  try {
    const doc = frame?.contentDocument
    if (!doc) return
    const pageBackground = terminalBackground

    const styleId = 'one-kvm-terminal-scrollbar-style'
    let style = doc.getElementById(styleId) as HTMLStyleElement | null
    if (!style) {
      style = doc.createElement('style')
      style.id = styleId
      const parent = doc.head || doc.documentElement
      parent.appendChild(style)
    }

    style.textContent = `
      html,
      body,
      .xterm,
      .xterm-viewport,
      .xterm-screen {
        background: ${pageBackground} !important;
        -ms-overflow-style: none !important;
        scrollbar-width: none !important;
      }
      .xterm-viewport {
        -ms-overflow-style: none !important;
        scrollbar-width: none !important;
      }

      html::-webkit-scrollbar,
      body::-webkit-scrollbar,
      .xterm-viewport::-webkit-scrollbar {
        width: 0 !important;
        height: 0 !important;
        display: none !important;
      }
    `

    // 双击终端空白处（没有选中文字）在新标签页打开
    const hookedDoc = doc as Document & { __oneKvmTerminalNewTab?: boolean }
    if (!hookedDoc.__oneKvmTerminalNewTab) {
      hookedDoc.__oneKvmTerminalNewTab = true
      doc.addEventListener('dblclick', () => {
        const selection = doc.getSelection?.()?.toString() ?? ''
        if (selection) return
        openTerminalInNewTab()
      })
    }
  } catch {
    // The terminal is served from the same origin; keep the dialog usable if a browser blocks access.
  }
}

/* ---------------------------------------------------------------------------
 * 浮动拖拽
 *
 * 参考 VirtualKeyboard 的浮动实现，但针对 iframe 做了两处关键处理：
 * 1. 位置只写 transform: translate3d()，不改 left/top，避免每帧触发布局；
 * 2. 拖拽时把 iframe 设为 pointer-events: none 并 setPointerCapture，
 *    否则鼠标移到 iframe 上后 mousemove 会被 iframe 吞掉，拖动会顿/断。
 * ------------------------------------------------------------------------- */

const POSITION_STORAGE_KEY = 'one-kvm-terminal-position'
const EDGE_MARGIN = 8

const panelRef = ref<HTMLDivElement | null>(null)
const isDragging = ref(false)

let currentPosition = { x: 0, y: 0 }
let dragState: {
  pointerId: number
  startX: number
  startY: number
  originX: number
  originY: number
} | null = null
let pendingPosition = { x: 0, y: 0 }
let rafId = 0

function clampToViewport(x: number, y: number) {
  const el = panelRef.value
  if (!el) return { x, y }
  const maxX = Math.max(EDGE_MARGIN, window.innerWidth - el.offsetWidth - EDGE_MARGIN)
  const maxY = Math.max(EDGE_MARGIN, window.innerHeight - el.offsetHeight - EDGE_MARGIN)
  return {
    x: Math.min(Math.max(x, EDGE_MARGIN), maxX),
    y: Math.min(Math.max(y, EDGE_MARGIN), maxY),
  }
}

function applyPosition(x: number, y: number) {
  currentPosition = { x, y }
  const el = panelRef.value
  if (el) {
    el.style.transform = `translate3d(${Math.round(x)}px, ${Math.round(y)}px, 0)`
  }
}

function readSavedPosition(): { x: number; y: number } | null {
  try {
    const raw = localStorage.getItem(POSITION_STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as { x?: unknown; y?: unknown }
    if (
      typeof parsed.x === 'number' && Number.isFinite(parsed.x)
      && typeof parsed.y === 'number' && Number.isFinite(parsed.y)
    ) {
      return { x: parsed.x, y: parsed.y }
    }
  } catch {
    // 隐私模式或存储被禁用时忽略
  }
  return null
}

function savePosition() {
  try {
    localStorage.setItem(POSITION_STORAGE_KEY, JSON.stringify(currentPosition))
  } catch {
    // 忽略存储失败
  }
}

async function placePanel() {
  await nextTick()
  const el = panelRef.value
  if (!el) return

  const saved = readSavedPosition()
  const start = saved ?? {
    x: (window.innerWidth - el.offsetWidth) / 2,
    y: (window.innerHeight - el.offsetHeight) / 2,
  }
  const clamped = clampToViewport(start.x, start.y)
  applyPosition(clamped.x, clamped.y)
}

function setFramePointerEvents(enabled: boolean) {
  const frame = terminalFrame.value
  if (frame) frame.style.pointerEvents = enabled ? '' : 'none'
}

function handleDragStart(event: PointerEvent) {
  if (event.pointerType === 'mouse' && event.button !== 0) return

  const target = event.target as HTMLElement | null
  if (target?.closest('button, a, input, select, textarea, [data-no-drag]')) return
  if (!panelRef.value) return

  dragState = {
    pointerId: event.pointerId,
    startX: event.clientX,
    startY: event.clientY,
    originX: currentPosition.x,
    originY: currentPosition.y,
  }
  pendingPosition = { ...currentPosition }
  isDragging.value = true
  setFramePointerEvents(false)

  try {
    ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
  } catch {
    // 部分浏览器/触屏不支持捕获，窗口级监听仍可兜底
  }
  event.preventDefault()
}

function handleDragMove(event: PointerEvent) {
  if (!dragState || event.pointerId !== dragState.pointerId) return

  const next = clampToViewport(
    dragState.originX + event.clientX - dragState.startX,
    dragState.originY + event.clientY - dragState.startY,
  )
  pendingPosition = next

  if (rafId) return
  rafId = window.requestAnimationFrame(() => {
    rafId = 0
    applyPosition(pendingPosition.x, pendingPosition.y)
  })
}

function handleDragEnd(event?: PointerEvent) {
  if (!dragState) return
  if (event && event.pointerId !== dragState.pointerId) return

  dragState = null
  isDragging.value = false
  setFramePointerEvents(true)

  if (rafId) {
    window.cancelAnimationFrame(rafId)
    rafId = 0
  }
  applyPosition(pendingPosition.x, pendingPosition.y)
  savePosition()
}

function handleViewportResize() {
  if (!panelRef.value) return
  const clamped = clampToViewport(currentPosition.x, currentPosition.y)
  applyPosition(clamped.x, clamped.y)
}

function close() {
  emit('update:open', false)
}

watch(() => props.open, (open) => {
  if (open) {
    void placePanel()
  } else {
    handleDragEnd()
  }
}, { flush: 'post' })

onMounted(() => {
  if (props.open) void placePanel()
  window.addEventListener('pointermove', handleDragMove)
  window.addEventListener('pointerup', handleDragEnd)
  window.addEventListener('pointercancel', handleDragEnd)
  window.addEventListener('resize', handleViewportResize)
})

onUnmounted(() => {
  window.removeEventListener('pointermove', handleDragMove)
  window.removeEventListener('pointerup', handleDragEnd)
  window.removeEventListener('pointercancel', handleDragEnd)
  window.removeEventListener('resize', handleViewportResize)
  if (rafId) {
    window.cancelAnimationFrame(rafId)
    rafId = 0
  }
})
</script>

<template>
  <div
    v-if="props.docked"
    class="h-full min-h-0 w-full overflow-hidden bg-background"
  >
    <iframe
      v-if="props.open"
      ref="terminalFrame"
      :src="terminalSrc"
      :style="{ backgroundColor: terminalBackground }"
      class="block h-full w-full border-0"
      allow="clipboard-read; clipboard-write"
      scrolling="no"
      @load="hideFrameScrollbars"
    />
  </div>
  <Teleport v-else to="body">
    <Transition name="terminal-window-fade">
      <div
        v-if="props.open"
        ref="panelRef"
        data-slot="dialog-content"
        :data-console-layout="consoleAppearance"
        role="dialog"
        :aria-label="t('extensions.ttyd.title')"
        class="terminal-window fixed top-0 left-0 z-50 flex h-[80dvh] max-h-[720px] w-[92vw] max-w-5xl flex-col gap-0 overflow-hidden rounded-lg border bg-background shadow-lg"
        :class="{ 'terminal-window--dragging': isDragging }"
      >
        <div
          class="terminal-window__header shrink-0 border-b px-3 py-1 sm:px-4"
          @pointerdown="handleDragStart"
          @lostpointercapture="handleDragEnd"
        >
          <div class="flex h-8 items-center justify-between">
            <div class="flex min-w-0 items-center gap-2">
              <Terminal class="size-4 shrink-0" />
              <span class="truncate text-sm font-semibold">{{ t('extensions.ttyd.title') }}</span>
            </div>
            <div class="flex shrink-0 items-center gap-1" data-no-drag @pointerdown.stop>
              <Button
                variant="ghost"
                size="icon-sm"
                @click="clearTerminal"
                :aria-label="t('extensions.ttyd.clear')"
                :title="t('extensions.ttyd.clear')"
              >
                <Trash2 class="size-3.5" />
              </Button>
              <Button
                variant="ghost"
                size="icon-sm"
                @click="openTerminalInNewTab"
                :aria-label="t('extensions.ttyd.openInNewTab')"
                :title="t('extensions.ttyd.openInNewTab')"
              >
                <ExternalLink class="size-3.5" />
              </Button>
              <Button variant="ghost" size="icon-sm" @click="close" aria-label="Close">
                <X class="size-3.5" />
                <span class="sr-only">Close</span>
              </Button>
            </div>
          </div>
        </div>
        <div class="min-h-0 flex-1">
          <iframe
            v-if="props.open"
            ref="terminalFrame"
            :src="terminalSrc"
            :style="{ backgroundColor: terminalBackground }"
            class="block h-full w-full border-0"
            allow="clipboard-read; clipboard-write"
            scrolling="no"
            @load="hideFrameScrollbars"
          />
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.terminal-window {
  transform: translate3d(0, 0, 0);
  touch-action: manipulation;
}

.terminal-window--dragging {
  will-change: transform;
  user-select: none;
}

/* 拖拽期间不要抢指针事件，否则 pointermove 会断在 iframe 上 */
.terminal-window--dragging iframe {
  pointer-events: none;
}

.terminal-window__header {
  cursor: grab;
  touch-action: none;
  user-select: none;
}

.terminal-window--dragging .terminal-window__header,
.terminal-window__header:active {
  cursor: grabbing;
}

.terminal-window-fade-enter-active {
  transition: opacity 0.18s ease-out;
}

.terminal-window-fade-leave-active {
  transition: opacity 0.12s ease-in;
}

.terminal-window-fade-enter-from,
.terminal-window-fade-leave-to {
  opacity: 0;
}
</style>
