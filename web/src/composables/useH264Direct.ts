/**
 * H.264 直连(WebTransport/QUIC 优先,WebSocket 回退)+ WebCodecs
 *
 * 服务端:
 * - WebTransport: udp :443/video,自签 ECDSA 证书,浏览器用 serverCertificateHashes 校验;
 *   datagram 分片: [seq u32][idx u16][total u16][flags u8][rsv 3][pts i64][data]
 * - WebSocket: /api/ws/video,帧格式 [flags u8][rsv 3][pts i64][seq u64][Annex-B]
 */
import { onUnmounted, ref, type Ref } from 'vue'
import { getAudioPlayer } from './useAudioPlayer'
import { setTransportAudioActive } from './useUnifiedAudio'
import { DIRECT_AV_DELAY_MS, estimateOffsetMs, noteTimestamp, resetMediaClock } from '@/lib/mediaClock'

export type H264DirectState = 'idle' | 'connecting' | 'connected' | 'failed'
export type H264Transport = 'webtransport' | 'websocket'

export interface H264DirectStats {
  fps: number
  kbps: number
  width: number
  height: number
  dropped: number
  transport: H264Transport | ''
}

const WS_HEADER_LEN = 17
const WT_VIDEO_HEADER = 21
const WT_AUDIO_HEADER = 16
const MSG_VIDEO = 0
const MSG_AUDIO = 1
const MSG_CONTROL = 2

export function isWebCodecsAvailable(): boolean {
  return typeof window !== 'undefined' && 'VideoDecoder' in window
}

export function isWebTransportAvailable(): boolean {
  return typeof window !== 'undefined' && 'WebTransport' in window
}

export function isPrivateOrOverlayHost(): boolean {
  const host = typeof window !== 'undefined' ? window.location.hostname : ''
  return (
    host === 'localhost' ||
    host === '127.0.0.1' ||
    host === '::1' ||
    host === '[::1]' ||
    /^192\.168\./.test(host) ||
    /^10\./.test(host) ||
    /^172\.(1[6-9]|2\d|3[01])\./.test(host) ||
    /^100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\./.test(host) ||
    /^169\.254\./.test(host) ||
    host.endsWith('.local') ||
    host.includes(':')
  )
}

function codecStringFromSps(data: Uint8Array): string | null {
  let i = 0
  while (i + 4 < data.length) {
    let sc = -1
    for (; i + 4 <= data.length; i++) {
      if (data[i] === 0 && data[i + 1] === 0 && data[i + 2] === 1) {
        sc = i
        break
      }
      if (data[i] === 0 && data[i + 1] === 0 && data[i + 2] === 0 && data[i + 3] === 1) {
        sc = i + 1
        break
      }
    }
    if (sc < 0) break
    const hdr = data[sc + 2] === 1 ? sc + 3 : sc + 4
    if (hdr + 3 >= data.length) break
    const nalType = (data[hdr] ?? 0) & 0x1f
    if (nalType === 7) {
      const hex = (n: number) => n.toString(16).padStart(2, '0')
      return `avc1.${hex(data[hdr + 1] as number)}${hex(data[hdr + 2] as number)}${hex(data[hdr + 3] as number)}`
    }
    i = hdr + 1
  }
  return null
}

export function useH264Direct(canvasRef: Ref<HTMLCanvasElement | null>) {
  const state = ref<H264DirectState>('idle')
  const stats = ref<H264DirectStats>({
    fps: 0,
    kbps: 0,
    width: 0,
    height: 0,
    dropped: 0,
    transport: '',
  })

  let ws: WebSocket | null = null
  let wt: WebTransport | null = null
  let wtWriter: WritableStreamDefaultWriter<Uint8Array> | null = null
  let decoder: VideoDecoder | null = null
  let decoderCodec = ''
  let needKeyframe = true
  let bytesWindow = 0
  let framesWindow = 0
  let windowStart = 0
  let dropped = 0
  let statsTimer: number | null = null
  let manualClose = false
  // WebTransport 同会话音频已生效（不再需要独立的 /api/ws/audio）
  const transportAudio = ref(false)
  type QueuedFrame = { frame: VideoFrame; ptsMs: number }
  const frameQueue: QueuedFrame[] = []
  let drawRaf: number | null = null

  function requestKeyframe() {
    if (wtWriter) {
      wtWriter.write(new TextEncoder().encode('K')).catch(() => {})
      return
    }
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'keyframe' }))
    }
  }

  function paintFrame(frame: VideoFrame) {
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
  }

  function ensureDecoder(spsData: Uint8Array) {
    const codec = codecStringFromSps(spsData) || 'avc1.42E01F'
    if (decoder && decoderCodec === codec) return

    if (decoder) {
      try {
        decoder.close()
      } catch {
        /* ignore */
      }
      decoder = null
    }

    decoder = new VideoDecoder({
      output: drawFrame,
      error: () => {
        state.value = 'failed'
        needKeyframe = true
        decoder = null
        decoderCodec = ''
        requestKeyframe()
      },
    })
    decoder.configure({
      codec,
      optimizeForLatency: true,
      hardwareAcceleration: 'prefer-hardware',
      avc: { format: 'annexb' },
    } as VideoDecoderConfig)
    decoderCodec = codec
  }

  function handleFrame(key: boolean, pts: number, data: Uint8Array) {
    noteTimestamp(pts / 1000)
    if (!decoder) {
      if (!key) return
      ensureDecoder(data)
      needKeyframe = false
    } else if (needKeyframe) {
      if (!key) return
      ensureDecoder(data)
      needKeyframe = false
    }

    const dec = decoder!
    if (dec.decodeQueueSize > 3 && !key) {
      dropped += 1
      stats.value.dropped = dropped
      needKeyframe = true
      requestKeyframe()
      return
    }

    try {
      dec.decode(
        new EncodedVideoChunk({
          type: key ? 'key' : 'delta',
          timestamp: pts,
          data,
        }),
      )
      bytesWindow += data.byteLength
      framesWindow += 1
    } catch {
      needKeyframe = true
      requestKeyframe()
    }
  }

  function handleWsBinary(buffer: ArrayBuffer) {
    if (buffer.byteLength <= WS_HEADER_LEN) return
    const view = new DataView(buffer)
    const key = (view.getUint8(0) & 0x01) === 0x01
    const pts = Number(view.getBigInt64(1, false))
    handleFrame(key, pts, new Uint8Array(buffer, WS_HEADER_LEN))
  }

  function startStats() {
    if (statsTimer !== null) return
    windowStart = performance.now()
    statsTimer = window.setInterval(() => {
      const now = performance.now()
      const seconds = Math.max((now - windowStart) / 1000, 0.001)
      stats.value.fps = Math.round((framesWindow / seconds) * 10) / 10
      stats.value.kbps = Math.round((bytesWindow * 8) / seconds / 1000)
      bytesWindow = 0
      framesWindow = 0
      windowStart = now
    }, 1000)
  }

  async function fetchJson(path: string): Promise<any | null> {
    try {
      const res = await fetch(path, { credentials: 'include' })
      if (!res.ok) return null
      return await res.json()
    } catch {
      return null
    }
  }

  async function readDatagrams() {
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
        const chunk = value.subarray(WT_VIDEO_HEADER)

        let entry = reassembly.get(seq)
        if (!entry) {
          entry = { total, parts: new Array(total), key, pts, received: 0 }
          reassembly.set(seq, entry)
        }
        if (!entry.parts[index]) {
          entry.parts[index] = chunk
          entry.received += 1
        }
        if (entry.received === entry.total) {
          let length = 0
          for (const part of entry.parts) length += part?.length ?? 0
          const data = new Uint8Array(length)
          let offset = 0
          for (const part of entry.parts) {
            if (!part) continue
            data.set(part, offset)
            offset += part.length
          }
          reassembly.delete(seq)
          handleFrame(entry.key, entry.pts, data)
        }
        if (reassembly.size > 64) {
          const oldest = reassembly.keys().next().value
          if (oldest !== undefined) reassembly.delete(oldest)
        }
      }
    } catch {
      /* closed */
    }
  }

  async function connectWebTransport(): Promise<boolean> {
    if (!isWebTransportAvailable()) return false
    const cert = await fetchJson('/api/transport/cert-hash')
    const token = await fetchJson('/api/transport/wt-token')
    if (!cert?.hash || !token?.token) return false

    const hashBytes = Uint8Array.from(atob(cert.hash), c => c.charCodeAt(0))
    const port = cert.port || 443
    const url = `https://${window.location.hostname}:${port}/video`
    try {
      wt = new WebTransport(url, {
        serverCertificateHashes: [{ algorithm: 'sha-256', value: hashBytes }],
      } as WebTransportOptions)
      await wt.ready
      wtWriter = wt.datagrams.writable.getWriter()
      await wtWriter.write(new TextEncoder().encode(token.token))
      void readDatagrams()
      stats.value.transport = 'webtransport'
      return true
    } catch (error) {
      console.warn('[h264-direct] WebTransport failed, falling back to WebSocket', error)
      try {
        wt?.close()
      } catch {
        /* ignore */
      }
      wt = null
      wtWriter = null
      return false
    }
  }

  function connectWebSocket() {
    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
    ws = new WebSocket(`${proto}://${window.location.host}/api/ws/video`)
    ws.binaryType = 'arraybuffer'
    ws.onopen = () => {
      state.value = 'connected'
      stats.value.transport = 'websocket'
      startStats()
      requestKeyframe()
    }
    ws.onmessage = (event) => {
      if (typeof event.data === 'string') {
        console.warn('[h264-direct] server:', event.data)
        return
      }
      handleWsBinary(event.data as ArrayBuffer)
    }
    ws.onerror = () => {
      if (!manualClose) state.value = 'failed'
    }
    ws.onclose = () => {
      if (!manualClose) state.value = 'idle'
    }
  }

  async function connect() {
    if (!isWebCodecsAvailable()) {
      state.value = 'failed'
      return
    }
    disconnect()
    manualClose = false
    state.value = 'connecting'
    needKeyframe = true

    const prefer = (() => {
      try {
        return localStorage.getItem('h264Transport') || 'auto'
      } catch {
        return 'auto'
      }
    })()

    if (prefer !== 'websocket') {
      const ok = await connectWebTransport()
      if (ok) {
        state.value = 'connected'
        startStats()
        requestKeyframe()
        return
      }
    }
    connectWebSocket()
  }

  function disconnect() {
    manualClose = true
    if (wtWriter) {
      try {
        wtWriter.close()
      } catch {
        /* ignore */
      }
      wtWriter = null
    }
    if (wt) {
      try {
        wt.close()
      } catch {
        /* ignore */
      }
      wt = null
    }
    if (ws) {
      try {
        ws.close()
      } catch {
        /* ignore */
      }
      ws = null
    }
    if (decoder) {
      try {
        decoder.close()
      } catch {
        /* ignore */
      }
      decoder = null
      decoderCodec = ''
    }
    if (statsTimer !== null) {
      window.clearInterval(statsTimer)
      statsTimer = null
    }
    while (frameQueue.length) frameQueue.shift()?.frame.close()
    if (drawRaf !== null) {
      cancelAnimationFrame(drawRaf)
      drawRaf = null
    }
    resetMediaClock()
    transportAudio.value = false
    setTransportAudioActive(false)
    state.value = 'idle'
  }

  onUnmounted(disconnect)

  return { state, stats, transportAudio, connect, disconnect, requestKeyframe }
}
