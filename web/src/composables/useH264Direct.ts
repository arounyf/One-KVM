/**
 * H.264 直连(WebTransport/QUIC 优先,WebSocket 回退)+ WebCodecs
 *
 * 服务端:
 * - WebTransport: udp :443/video,自签 ECDSA 证书,浏览器用 serverCertificateHashes 校验;
 *   datagram 分片: [seq u32][idx u16][total u16][flags u8][rsv 3][pts i64][data]
 * - WebSocket: /api/ws/video,帧格式 [flags u8][rsv 3][pts i64][seq u64][Annex-B]
 */
import { onUnmounted, ref, type Ref } from 'vue'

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
const WT_HEADER_LEN = 20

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

  function requestKeyframe() {
    if (wtWriter) {
      wtWriter.write(new TextEncoder().encode('K')).catch(() => {})
      return
    }
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'keyframe' }))
    }
  }

  function drawFrame(frame: VideoFrame) {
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
        if (!value || value.byteLength <= WT_HEADER_LEN) continue
        const dv = new DataView(value.buffer, value.byteOffset, value.byteLength)
        const seq = dv.getUint32(0)
        const index = dv.getUint16(4)
        const total = dv.getUint16(6)
        const key = (dv.getUint8(8) & 0x01) === 0x01
        const pts = Number(dv.getBigInt64(12))
        const chunk = value.subarray(WT_HEADER_LEN)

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
    state.value = 'idle'
  }

  onUnmounted(disconnect)

  return { state, stats, connect, disconnect, requestKeyframe }
}
