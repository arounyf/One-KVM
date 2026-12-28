<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { Terminal } from '@xterm/xterm'
import { FitAddon } from '@xterm/addon-fit'
import '@xterm/xterm/css/xterm.css'
import { TERMINAL_FONT, terminalTheme } from '@/lib/terminalTheme'

const containerRef = ref<HTMLDivElement | null>(null)
let terminal: Terminal | null = null
let fitAddon: FitAddon | null = null
let socket: WebSocket | null = null
let resizeObserver: ResizeObserver | null = null
let fitFrame = 0
let active = true

function socketUrl(): string {
  const scheme = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${scheme}//${window.location.host}/api/terminal/ws`
}

function sendJson(payload: Record<string, unknown>) {
  if (socket && socket.readyState === WebSocket.OPEN) {
    socket.send(JSON.stringify(payload))
  }
}

function sendResize() {
  if (!terminal) return
  sendJson({ type: 'resize', cols: terminal.cols, rows: terminal.rows })
}

function sendInput(data: string) {
  if (!data) return
  if (socket && socket.readyState === WebSocket.OPEN) {
    socket.send(new TextEncoder().encode(data))
  }
}

function fit() {
  if (!terminal || !fitAddon || !containerRef.value) return
  const { clientWidth, clientHeight } = containerRef.value
  if (clientWidth <= 0 || clientHeight <= 0) return
  try {
    fitAddon.fit()
  } catch {
  }
}

function scheduleFit() {
  if (fitFrame) cancelAnimationFrame(fitFrame)
  fitFrame = requestAnimationFrame(() => {
    fitFrame = 0
    fit()
  })
}

function closeSocket() {
  if (!socket) return
  socket.onopen = null
  socket.onmessage = null
  socket.onclose = null
  socket.onerror = null
  try {
    socket.close()
  } catch {
  }
  socket = null
}

function connect() {
  if (!terminal || !active) return
  closeSocket()
  const ws = new WebSocket(socketUrl())
  ws.binaryType = 'arraybuffer'
  socket = ws
  ws.onopen = () => {
    scheduleFit()
    sendResize()
    terminal?.focus()
  }
  ws.onmessage = (event) => {
    if (!terminal) return
    if (typeof event.data === 'string') {
      try {
        const message = JSON.parse(event.data) as { type?: string; message?: string; code?: number }
        if (message.type === 'error' && message.message) {
          terminal.write(`\r\n\x1b[31m${message.message}\x1b[0m\r\n`)
        } else if (message.type === 'exit') {
          const code = message.code === undefined || message.code === null ? '' : ` (${message.code})`
          terminal.write(`\r\n\x1b[90m[terminal exited${code}]\x1b[0m\r\n`)
        }
      } catch {
      }
    } else if (event.data instanceof ArrayBuffer) {
      terminal.write(new Uint8Array(event.data))
    }
  }
  ws.onclose = () => {
    if (socket === ws) socket = null
  }
  ws.onerror = () => {
  }
}

function restart() {
  if (!terminal) return
  closeSocket()
  terminal.reset()
  terminal.clear()
  connect()
}

function focus() {
  terminal?.focus()
}

onMounted(() => {
  if (!containerRef.value) return
  const term = new Terminal({
    theme: terminalTheme(),
    fontFamily: TERMINAL_FONT,
    fontSize: 14,
    cursorBlink: true,
    cursorStyle: 'bar',
    scrollback: 5000,
    allowTransparency: false,
  })
  const fit = new FitAddon()
  term.loadAddon(fit)
  term.open(containerRef.value)
  terminal = term
  fitAddon = fit
  term.onData((data) => sendInput(data))
  term.onResize(() => sendResize())
  term.attachCustomKeyEventHandler((event) => {
    if (event.type !== 'keydown') return true
    const modifier = event.ctrlKey || event.metaKey
    if (modifier && event.shiftKey && event.code === 'KeyC') {
      const selection = term.getSelection()
      if (selection) void navigator.clipboard.writeText(selection).catch(() => {})
      event.preventDefault()
      return false
    }
    if (modifier && event.shiftKey && event.code === 'KeyV') {
      void navigator.clipboard
        .readText()
        .then((text) => sendInput(text))
        .catch(() => {})
      event.preventDefault()
      return false
    }
    return true
  })

  containerRef.value.addEventListener('click', focus)
  if (typeof ResizeObserver !== 'undefined') {
    resizeObserver = new ResizeObserver(() => scheduleFit())
    resizeObserver.observe(containerRef.value)
  }
  window.addEventListener('resize', scheduleFit)
  scheduleFit()
  connect()
})

onBeforeUnmount(() => {
  active = false
  if (fitFrame) {
    cancelAnimationFrame(fitFrame)
    fitFrame = 0
  }
  window.removeEventListener('resize', scheduleFit)
  resizeObserver?.disconnect()
  resizeObserver = null
  closeSocket()
  terminal?.dispose()
  terminal = null
  fitAddon = null
})

defineExpose({ restart, focus })
</script>

<template>
  <div class="terminal-pane h-full min-h-0 w-full overflow-hidden bg-[#282c34]">
    <div ref="containerRef" class="h-full w-full" />
  </div>
</template>

<style scoped>
.terminal-pane :deep(.xterm) {
  height: 100%;
  padding: 6px 8px;
  box-sizing: border-box;
}

.terminal-pane :deep(.xterm-viewport) {
  background-color: #282c34 !important;
  -ms-overflow-style: none;
  scrollbar-width: none;
}

.terminal-pane :deep(.xterm-viewport::-webkit-scrollbar) {
  width: 0;
  height: 0;
  display: none;
}
</style>
