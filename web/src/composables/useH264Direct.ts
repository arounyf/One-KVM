/**
 * H.264 直连(WebSocket + WebCodecs)
 *
 * 服务端 `/api/ws/video` 推送共享编码管线的 H.264 Annex-B 帧,
 * 这里用 `VideoDecoder` 解码后画到 canvas。不走 WebRTC/ICE/STUN/TURN。
 *
 * 帧格式: [0]标志位(bit0=关键帧) [1..8]pts i64 BE [9..16]seq u64 BE [17..]Annex-B
 */
import { onUnmounted, ref, type Ref } from 'vue'

export type H264DirectState = 'idle' | 'connecting' | 'connected' | 'failed'

export interface H264DirectStats {
  fps: number
  kbps: number
  width: number
  height: number
  dropped: number
}

const FRAME_HEADER_LEN = 17

export function isWebCodecsAvailable(): boolean {
  return typeof window !== 'undefined' && 'VideoDecoder' in window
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
  // 在 Annex-B 码流里找 SPS(NAL type 7)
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
  const stats = ref<H264DirectStats>({ fps: 0, kbps: 0, width: 0, height: 0, dropped: 0 })

  let ws: WebSocket | null = null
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
      // Chrome/Safari 支持 Annex-B 输入,省去自己拼 avcC
      avc: { format: 'annexb' },
    } as VideoDecoderConfig)
    decoderCodec = codec
  }

  function handleBinary(buffer: ArrayBuffer) {
    if (buffer.byteLength <= FRAME_HEADER_LEN) return
    const view = new DataView(buffer)
    const flags = view.getUint8(0)
    const key = (flags & 0x01) === 0x01
    const pts = Number(view.getBigInt64(1, false))
    const data = new Uint8Array(buffer, FRAME_HEADER_LEN)

    if (!decoder) {
      if (!key) return
      ensureDecoder(data)
      needKeyframe = false
    } else if (needKeyframe) {
      if (!key) return
      ensureDecoder(data)
      needKeyframe = false
    }

    // 解码队列积压时丢弃 delta 帧,并请求新的关键帧
    const dec = decoder!
    if (dec.decodeQueueSize > 6 && !key) {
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
      bytesWindow += buffer.byteLength
      framesWindow += 1
    } catch {
      needKeyframe = true
      requestKeyframe()
    }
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

  function connect() {
    if (!isWebCodecsAvailable()) {
      state.value = 'failed'
      return
    }
    disconnect()
    manualClose = false
    state.value = 'connecting'
    needKeyframe = true

    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
    ws = new WebSocket(`${proto}://${window.location.host}/api/ws/video`)
    ws.binaryType = 'arraybuffer'

    ws.onopen = () => {
      state.value = 'connected'
      startStats()
      requestKeyframe()
    }
    ws.onmessage = (event) => {
      if (typeof event.data === 'string') {
        // 服务端错误/提示
        console.warn('[h264-direct] server:', event.data)
        return
      }
      handleBinary(event.data as ArrayBuffer)
    }
    ws.onerror = () => {
      if (!manualClose) state.value = 'failed'
    }
    ws.onclose = () => {
      if (!manualClose) state.value = 'idle'
    }
  }

  function disconnect() {
    manualClose = true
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
