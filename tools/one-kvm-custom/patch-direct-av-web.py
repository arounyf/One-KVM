"""直连 H.264 阶段 1（前端）：音频并入 WebTransport + 音画同步。

- 新增 `web/src/lib/mediaClock.ts`：把服务端 PTS 映射到 performance.now()
- `useAudioPlayer`：新增 `pushDirectPacket()`，解码同会话 Opus 并按共享 PTS 调度
- `useH264Direct`：解析 v2 datagram（type 0 视频 / 1 音频 / 2 控制），
  视频帧按 PTS + 偏移 + 固定抖动缓冲排程绘制
- `ConsoleView`：WebTransport 模式下不再另开 /api/ws/audio，避免双声道

用法：
    python3 tools/one-kvm-custom/patch-direct-av-web.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"


def write(rel, content, marker):
    path = os.path.join(ROOT, rel)
    if os.path.exists(path) and marker in open(path, encoding="utf-8").read():
        print(f"[SKIP] {rel}（已打过）")
        return
    open(path, "w", encoding="utf-8", newline="\n").write(content)
    print(f"[WRITE] {rel}")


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


# ---- 1) 共享媒体时钟 ----
write("web/src/lib/mediaClock.ts", """/**
 * 共享媒体时钟：把服务端 PTS 映射到浏览器 performance.now() 时间轴。
 *
 * 视频和音频使用同一个服务端时钟，因此两者只要用同一个 offset，
 * 再叠加同一个抖动缓冲，就能保持音画同步。
 */

const WINDOW_MS = 15000
const MIN_SAMPLES = 5

/** 音视频统一的目标抖动缓冲（毫秒） */
export const DIRECT_AV_DELAY_MS = 60

type Sample = { at: number; delta: number }
let samples: Sample[] = []

export function noteTimestamp(ptsMs: number, at: number = performance.now()) {
  if (!Number.isFinite(ptsMs) || ptsMs <= 0) return
  samples.push({ at, delta: at - ptsMs })
  const cutoff = at - WINDOW_MS
  while (samples.length > 0 && samples[0]!.at < cutoff) samples.shift()
}

/** 最近窗口内的最小到达偏差 ≈ 真实时钟偏移（抵消网络/编码抖动）。 */
export function estimateOffsetMs(): number | null {
  if (samples.length < MIN_SAMPLES) return null
  let min = Number.POSITIVE_INFINITY
  for (const sample of samples) {
    if (sample.delta < min) min = sample.delta
  }
  return Number.isFinite(min) ? min : null
}

export function resetMediaClock() {
  samples = []
}
""", "export function estimateOffsetMs")

# ---- 2) useAudioPlayer：解码并调度同会话 Opus ----
patch("web/src/composables/useAudioPlayer.ts", [
    (
        "import { buildWsUrl } from '@/types/websocket'",
        "import { buildWsUrl } from '@/types/websocket'\n"
        "import { DIRECT_AV_DELAY_MS, estimateOffsetMs, noteTimestamp } from '@/lib/mediaClock'",
    ),
    (
        """  async function connect() {
    shouldReconnect = true""",
        """  let directReady: Promise<void> | null = null

  async function ensureDirectReady() {
    if (!directReady) {
      directReady = (async () => {
        if (!decoder) await initDecoder()
        if (!audioContext) initAudioContext()
      })()
    }
    try {
      await directReady
    } catch (error) {
      directReady = null
      throw error
    }
  }

  /** 播放 WebTransport 同会话送来的 Opus 帧（按共享 PTS 调度）。 */
  function pushDirectPacket(data: Uint8Array, ptsUs: number) {
    const ptsMs = ptsUs / 1000
    noteTimestamp(ptsMs)
    void (async () => {
      try {
        await ensureDirectReady()
      } catch {
        return
      }
      if (!decoder || !audioContext || !gainNode) return
      if (audioContext.state !== 'running') {
        void audioContext.resume()
        return
      }
      try {
        const decoded = decoder.decodeFrame(data)
        if (!decoded || !decoded.channelData || decoded.channelData.length === 0) return
        const buffer = audioContext.createBuffer(
          decoded.channelData.length,
          decoded.samplesDecoded,
          48000,
        )
        for (let ch = 0; ch < decoded.channelData.length; ch++) {
          const sourceData = decoded.channelData[ch]
          if (sourceData) buffer.getChannelData(ch).set(sourceData)
        }

        const offset = estimateOffsetMs()
        let when: number
        if (offset === null) {
          when = audioContext.currentTime + 0.02
        } else {
          const delayMs = ptsMs + offset + DIRECT_AV_DELAY_MS - performance.now()
          if (delayMs < -300) return
          when = audioContext.currentTime + Math.max(0, delayMs / 1000)
        }
        if (when < nextPlayTime - 0.05) when = nextPlayTime

        const source = audioContext.createBufferSource()
        source.buffer = buffer
        source.connect(gainNode)
        source.start(when)
        nextPlayTime = when + buffer.duration
      } catch {
        // 丢包/坏包忽略
      }
    })()
  }

  async function connect() {
    shouldReconnect = true""",
    ),
    (
        """    connect,
    disconnect,
    setVolume,
  }""",
        """    connect,
    disconnect,
    setVolume,
    pushDirectPacket,
  }""",
    ),
], marker="pushDirectPacket")

# ---- 3) useH264Direct：v2 协议 + 音频 + 排程绘制 ----
patch("web/src/composables/useH264Direct.ts", [
    (
        "import { onUnmounted, ref, type Ref } from 'vue'",
        "import { onUnmounted, ref, type Ref } from 'vue'\n"
        "import { getAudioPlayer } from './useAudioPlayer'\n"
        "import { setTransportAudioActive } from './useUnifiedAudio'\n"
        "import { DIRECT_AV_DELAY_MS, estimateOffsetMs, noteTimestamp, resetMediaClock } from '@/lib/mediaClock'",
    ),
    (
        """const WS_HEADER_LEN = 17
const WT_HEADER_LEN = 20""",
        """const WS_HEADER_LEN = 17
const WT_VIDEO_HEADER = 21
const WT_AUDIO_HEADER = 16
const MSG_VIDEO = 0
const MSG_AUDIO = 1
const MSG_CONTROL = 2""",
    ),
    (
        """  let manualClose = false""",
        """  let manualClose = false
  // WebTransport 同会话音频已生效（不再需要独立的 /api/ws/audio）
  const transportAudio = ref(false)
  type QueuedFrame = { frame: VideoFrame; ptsMs: number }
  const frameQueue: QueuedFrame[] = []
  let drawRaf: number | null = null""",
    ),
    (
        """  function drawFrame(frame: VideoFrame) {
    const canvas = canvasRef.value
    if (canvas) {
      if (canvas.width !== frame.displayWidth) canvas.width = frame.displayWidth
      if (canvas.height !== frame.displayHeight) canvas.height = frame.displayHeight
      const ctx = canvas.getContext('2d')
      if (ctx) ctx.drawImage(frame, 0, 0)
      stats.value.width = frame.displayWidth
      stats.value.height = frame.displayHeight
    }
    frame.close()
  }""",
        """  function paintFrame(frame: VideoFrame) {
    const canvas = canvasRef.value
    if (canvas) {
      if (canvas.width !== frame.displayWidth) canvas.width = frame.displayWidth
      if (canvas.height !== frame.displayHeight) canvas.height = frame.displayHeight
      const ctx = canvas.getContext('2d')
      if (ctx) ctx.drawImage(frame, 0, 0)
      stats.value.width = frame.displayWidth
      stats.value.height = frame.displayHeight
    }
    frame.close()
  }

  function pumpDraw() {
    drawRaf = null
    if (!frameQueue.length) return

    const now = performance.now()
    const offset = estimateOffsetMs()
    if (offset === null) {
      // 还没估计出偏移：先画最新的，避免延迟堆积
      while (frameQueue.length > 1) frameQueue.shift()?.frame.close()
      const item = frameQueue.shift()
      if (item) paintFrame(item.frame)
      return
    }

    let due: QueuedFrame | null = null
    while (frameQueue.length) {
      const head = frameQueue[0]
      if (!head) break
      if (head.ptsMs + offset + DIRECT_AV_DELAY_MS <= now + 2) {
        if (due) due.frame.close()
        due = frameQueue.shift() ?? null
      } else {
        break
      }
    }
    if (due) paintFrame(due.frame)
    if (frameQueue.length) scheduleDraw()
  }

  function scheduleDraw() {
    if (drawRaf !== null) return
    drawRaf = requestAnimationFrame(pumpDraw)
  }

  function drawFrame(frame: VideoFrame) {
    const ptsMs = frame.timestamp / 1000
    noteTimestamp(ptsMs)
    frameQueue.push({ frame, ptsMs })
    if (frameQueue.length > 8) {
      frameQueue.shift()?.frame.close()
    }
    scheduleDraw()
  }""",
    ),
    (
        """  function handleFrame(key: boolean, pts: number, data: Uint8Array) {
    if (!decoder) {""",
        """  function handleFrame(key: boolean, pts: number, data: Uint8Array) {
    noteTimestamp(pts / 1000)
    if (!decoder) {""",
    ),
    (
        """  async function readDatagrams() {
    if (!wt) return
    const reader = wt.datagrams.readable.getReader()
    const reassembly = new Map<
      number,
      { total: number; parts: (Uint8Array | undefined)[]; key: boolean; pts: number; received: number }
    >()
    try {
      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        if (!value || value.byteLength <= WT_HEADER_LEN) continue
        const dv = new DataView(value.buffer, value.byteOffset, value.byteLength)
        const seq = dv.getUint32(0)
        const index = dv.getUint16(4)
        const total = dv.getUint16(6)
        const key = (dv.getUint8(8) & 0x01) === 0x01
        const pts = Number(dv.getBigInt64(12))
        const chunk = value.subarray(WT_HEADER_LEN)""",
        """  async function readDatagrams() {
    if (!wt) return
    const reader = wt.datagrams.readable.getReader()
    const reassembly = new Map<
      number,
      { total: number; parts: (Uint8Array | undefined)[]; key: boolean; pts: number; received: number }
    >()
    try {
      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        if (!value || value.byteLength < 1) continue

        const type = value[0]
        if (type === MSG_AUDIO) {
          if (value.byteLength <= WT_AUDIO_HEADER) continue
          const audioView = new DataView(value.buffer, value.byteOffset, value.byteLength)
          const ptsUs = Number(audioView.getBigInt64(5))
          if (!transportAudio.value) {
            transportAudio.value = true
            setTransportAudioActive(true)
          }
          getAudioPlayer().pushDirectPacket(value.subarray(WT_AUDIO_HEADER), ptsUs)
          continue
        }
        if (type === MSG_CONTROL) continue
        if (type !== MSG_VIDEO || value.byteLength <= WT_VIDEO_HEADER) continue

        const dv = new DataView(value.buffer, value.byteOffset, value.byteLength)
        const seq = dv.getUint32(1)
        const index = dv.getUint16(5)
        const total = dv.getUint16(7)
        const key = (dv.getUint8(9) & 0x01) === 0x01
        const pts = Number(dv.getBigInt64(13))
        const chunk = value.subarray(WT_VIDEO_HEADER)""",
    ),
    (
        """    state.value = 'idle'
  }

  onUnmounted(disconnect)""",
        """    while (frameQueue.length) frameQueue.shift()?.frame.close()
    if (drawRaf !== null) {
      cancelAnimationFrame(drawRaf)
      drawRaf = null
    }
    resetMediaClock()
    transportAudio.value = false
    setTransportAudioActive(false)
    state.value = 'idle'
  }

  onUnmounted(disconnect)""",
    ),
    (
        "  return { state, stats, connect, disconnect, requestKeyframe }",
        "  return { state, stats, transportAudio, connect, disconnect, requestKeyframe }",
    ),
], marker="transportAudio")

# ---- 3.5) 直连音频生效时阻止 WS 音频重连 ----
patch("web/src/composables/useUnifiedAudio.ts", [
    (
        "export type AudioMode = 'ws' | 'webrtc'",
        "export type AudioMode = 'ws' | 'webrtc'\n\n"
        "// 直连 WebTransport 自带音频通道时置 true，阻止再开 /api/ws/audio\n"
        "let transportAudioActive = false\n"
        "export function setTransportAudioActive(active: boolean) {\n"
        "  transportAudioActive = active\n"
        "}",
    ),
    (
        """    if (audioMode.value === 'ws') {
      try {
        await wsPlayer.connect()""",
        """    if (audioMode.value === 'ws') {
      if (transportAudioActive) {
        connected.value = true
        playing.value = true
        return
      }
      try {
        await wsPlayer.connect()""",
    ),
], marker="transportAudioActive")

# ---- 4) ConsoleView：WebTransport 时不要另开 WS 音频 ----
path = os.path.join(ROOT, "web/src/views/ConsoleView.vue")
s = open(path, encoding="utf-8").read()

if "async function ensureDirectAudio()" not in s:
    anchor = "async function connectWebRTCSerial(reason: string): Promise<boolean> {"
    if s.count(anchor) != 1:
        sys.exit("[FAIL] ConsoleView connectWebRTCSerial 锚点")
    s = s.replace(anchor, """async function ensureDirectAudio() {
  await unifiedAudio.switchMode('ws')
  // WebTransport 自带音频通道时，关掉独立的 /api/ws/audio，避免双声道
  if (h264Direct.stats.value.transport === 'webtransport') {
    unifiedAudio.disconnect()
  } else {
    await unifiedAudio.connect()
  }
}

""" + anchor, 1)
    print("[OK] ConsoleView ensureDirectAudio")

old_direct = """      h264Direct.connect()
      // 直连没有 WebRTC 音频轨道,音频走 /api/ws/audio(Opus)
      await unifiedAudio.switchMode('ws')
      await unifiedAudio.connect()
      return true"""
new_direct = """      await h264Direct.connect()
      await ensureDirectAudio()
      return true"""
if old_direct in s:
    s = s.replace(old_direct, new_direct, 1)
    print("[OK] ConsoleView direct connect audio")

old_switch = """      if (useDirectH264.value) {
        // 直连没有 WebRTC 音轨，音频必须留在 /api/ws/audio
        await unifiedAudio.switchMode('ws')
        await unifiedAudio.connect()
      } else {
        await unifiedAudio.switchMode('webrtc')
      }"""
new_switch = """      if (useDirectH264.value) {
        await ensureDirectAudio()
      } else {
        await unifiedAudio.switchMode('webrtc')
      }"""
n = s.count(old_switch)
if n:
    s = s.replace(old_switch, new_switch)
    print(f"[OK] ConsoleView mode-switch audio ×{n}")

open(path, "w", encoding="utf-8", newline="\n").write(s)

print("直连音视频同会话（前端阶段 1）补丁完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
