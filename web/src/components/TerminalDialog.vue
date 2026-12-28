<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ExternalLink, Terminal, Trash2, X } from 'lucide-vue-next'
import { Button } from '@/components/ui/button'
import { useConsoleAppearance } from '@/composables/useConsoleAppearance'
import TerminalPane from '@/components/TerminalPane.vue'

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
const paneRef = ref<InstanceType<typeof TerminalPane> | null>(null)

async function clearTerminal() {
  if (!window.confirm(t('extensions.ttyd.clearConfirm'))) return
  try {
    await fetch('/api/terminal/reset', {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
    })
  } catch {
  }
  paneRef.value?.restart()
}

function openTerminalInNewTab() {
  window.open('/terminal', '_blank', 'noopener')
}

/* ---------------------------------------------------------------------------
 * 浮动拖拽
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
  }
  return null
}

function savePosition() {
  try {
    localStorage.setItem(POSITION_STORAGE_KEY, JSON.stringify(currentPosition))
  } catch {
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

  try {
    ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
  } catch {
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
    window.setTimeout(() => paneRef.value?.focus(), 50)
  } else {
    handleDragEnd()
  }
}, { flush: 'post' })

onMounted(() => {
  if (props.open) {
    void placePanel()
    window.setTimeout(() => paneRef.value?.focus(), 50)
  }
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
    <TerminalPane v-if="props.open" ref="paneRef" />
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
        <div
          class="min-h-0 flex-1 overflow-hidden bg-[#282c34]"
          :style="{ pointerEvents: isDragging ? 'none' : undefined }"
        >
          <TerminalPane v-if="props.open" ref="paneRef" />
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
  user-select: none;
}

.terminal-window__header {
  user-select: none;
}

.terminal-window--dragging .terminal-window__header,
.terminal-window__header:active {
  cursor: grabbing;
}

.terminal-window-fade-enter-active,
.terminal-window-fade-leave-active {
  transition: opacity 0.15s ease, transform 0.15s ease;
}

.terminal-window-fade-enter-from,
.terminal-window-fade-leave-to {
  opacity: 0;
}
</style>
