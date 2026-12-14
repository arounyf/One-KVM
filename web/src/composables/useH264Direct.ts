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
import { bumpPlaybackDelay, estimateOffsetMs, noteTimestamp, playbackDelayMs, resetMediaClock } from '@/lib/mediaClock'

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
const MSG_KEYFRAME = 3
const MSG_FEC = 4
const KEYFRAME_HEADER = 17
const WT_FEC_HEADER = 14
const FEC_BLOCK = 4
const NACK_SWEEP_MS = 15
const NACK_FIRST_MS = 20
const NACK_TIMEOUT_MS = 400
const MAX_NACK_ATTEMPTS = 4
const KEYFRAME_THROTTLE_MS = 250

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

// 默认不用 WebTransport 音频：datagram 丢包后没有 PLC，实测会卡顿。
// 需要对比时 localStorage.h264WtAudio=1。
const WT_AUDIO_ENABLED = (() => {
  try {
    return localStorage.getItem('h264WtAudio') === '1'
  } catch {
    return false
  }
})()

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

  type WtPart = {
    total: number
    parts: (Uint8Array | undefined)[]
    key: boolean
    pts: number
    received: number
    firstSeen: number
    nacks: number
    frameLen: number
    parities: Map<number, { count: number; data: Uint8Array }>
  }
  let wtReassembly = new Map<number, WtPart>()
  let nackTimer: number | null = null
  let lastAudioSeq = -1
  let lastDecodedPts = -1
  let lastDecodedSeq = -1
  let lastFrameSeq = -1
  let lastDecodedFrameSeq = -1
  const pendingFrames: Array<{ seq: number; pts: number; data: Uint8Array }> = []
  let replayingFrames = false
  let lastReplayAt = 0
  let waitKeyframeDrops = 0

  // 自适应码率（ABR）
  let maxBitrateKbps = 0
  let targetBitrateKbps = 0
  let lossFramesWindow = 0
  let nackCountWindow = 0
  let nackTotal = 0
  let lastLossFrames = 0
  let lastDroppedFrames = 0
  let stableWindows = 0

  // 诊断用（不影响播放）：浏览器控制台执行 __h264DirectDebug()
  ;(window as any).__h264DirectDebug = () => ({
    maxBitrateKbps,
    targetBitrateKbps,
    dropped,
    lossFramesWindow,
    nackTotal,
    waitKeyframeDrops,
    transport: stats.value.transport,
    playbackDelayMs: playbackDelayMs(),
    lastDroppedFrames,
    transportAudio: transportAudio.value,
  })

  function sendControl(message: unknown) {
    if (!wtWriter) return
    try {
      const json = new TextEncoder().encode(JSON.stringify(message))
      const buffer = new Uint8Array(1 + json.length)
      buffer[0] = MSG_CONTROL
      buffer.set(json, 1)
      void wtWriter.write(buffer).catch(() => {})
    } catch {
      /* ignore */
    }
  }

  let lastKeyframeAt = -KEYFRAME_THROTTLE_MS

  function requestKeyframe() {
    const now = performance.now()
    if (now - lastKeyframeAt < KEYFRAME_THROTTLE_MS) return
    lastKeyframeAt = now
    if (wtWriter) {
      sendControl({ t: 'keyframe' })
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
      if (head.ptsMs + offset + playbackDelayMs() <= now + 2) {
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
    const offset = estimateOffsetMs()
    if (offset !== null) {
      const late = performance.now() - (ptsMs + offset)
      if (late > 40) {
        bumpPlaybackDelay(late + 40)
      } else if (playbackDelayMs() === 0) {
        // 好网络：直接绘制，保持最低延迟
        paintFrame(frame)
        return
      }
    }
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
    // 同一帧可能同时从可靠流和 datagram 到达：按 PTS 去重；
    // 但解码链已断（needKeyframe）时允许迟到的关键帧
    if (!key && pts <= lastDecodedPts) return
    // 关键帧必须接受：QUIC 可靠流通常晚于若干 datagram P 帧到达。
    // 不要 reset()：部分硬件解码器 reset 后会停止出帧。
    // H.264 IDR 本身就能重置参考链，直接喂给现有解码器即可。
    // P 帧 PTS 跳变超过约 1.5 帧（28ms）视为整帧丢失：
    // 不继续喂坏参考链，直接要关键帧。
    if (!decoder) {
      if (!key) return
      ensureDecoder(data)
      needKeyframe = false
    } else if (needKeyframe) {
      if (!key) {
        waitKeyframeDrops += 1
        return
      }
      // 硬件解码器断链后可能一直出绿帧，必须换一个新实例
      try {
        decoder?.close()
      } catch {
        /* ignore */
      }
      decoder = null
      decoderCodec = ''
      ensureDecoder(data)
      needKeyframe = false
    }

    const dec = decoder!
    // 补解缓冲帧时队列会短暂变大，不能触发限流，否则会卡到下个关键帧
    if (
      !replayingFrames &&
      performance.now() - lastReplayAt > 1000 &&
      dec.decodeQueueSize > 3 &&
      !key
    ) {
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
      lastDecodedPts = pts
      bytesWindow += data.byteLength
      framesWindow += 1
    } catch {
      needKeyframe = true
      requestKeyframe()
    }
  }

  function bufferWtFrame(seq: number, pts: number, data: Uint8Array) {
    pendingFrames.push({ seq, pts, data })
    while (pendingFrames.length > 300) {
      pendingFrames.shift()
      needKeyframe = true
    }
    if (!needKeyframe) {
      needKeyframe = true
      requestKeyframe()
    }
  }

  function drainPendingFrames() {
    pendingFrames.sort((a, b) => a.seq - b.seq)
    replayingFrames = true
    lastReplayAt = performance.now()
    try {
      while (pendingFrames.length) {
        const f = pendingFrames[0]!
        if (f.seq <= lastDecodedFrameSeq) {
          pendingFrames.shift()
          continue
        }
        if (f.seq !== lastDecodedFrameSeq + 1) break
        pendingFrames.shift()
        handleFrame(false, f.pts, f.data)
        lastDecodedFrameSeq = f.seq
      }
    } finally {
      replayingFrames = false
    }
    if (pendingFrames.length && pendingFrames[0]!.seq !== lastDecodedFrameSeq + 1) {
      // 缓冲里仍有缺口：继续等关键帧，不能从这里接着解
      needKeyframe = true
      requestKeyframe()
    }
  }

  function queueWtFrame(seq: number, pts: number, data: Uint8Array) {
    if (lastDecodedFrameSeq < 0) {
      bufferWtFrame(seq, pts, data)
      return
    }
    if (seq <= lastDecodedFrameSeq) return
    if (seq !== lastDecodedFrameSeq + 1) {
      bufferWtFrame(seq, pts, data)
      return
    }
    handleFrame(false, pts, data)
    lastDecodedFrameSeq = seq
    drainPendingFrames()
  }

  function queueWtKeyframe(seq: number, pts: number, data: Uint8Array) {
    // 参考链正常时，迟到的旧关键帧直接忽略，避免把解码位置倒回去。
    // 断链时旧关键帧也修不了，只能等一个 seq 更新的关键帧。
    if (decoder && seq <= lastDecodedFrameSeq) return
    // 只保留关键帧之后的帧；关键帧之前的已被它覆盖
    for (let i = pendingFrames.length - 1; i >= 0; i--) {
      if (pendingFrames[i]!.seq <= seq) pendingFrames.splice(i, 1)
    }
    handleFrame(true, pts, data)
    lastDecodedFrameSeq = seq
    needKeyframe = false
    drainPendingFrames()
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

      // ABR：丢包 -> 每秒减半；连续 2 秒无丢包 -> 每秒 ×1.5 回升
      if (maxBitrateKbps > 0 && targetBitrateKbps > 0) {
        const lost = lossFramesWindow - lastLossFrames
        const nacks = nackCountWindow
        lastLossFrames = lossFramesWindow
        lastDroppedFrames = stats.value.dropped
        nackCountWindow = 0

        let next = targetBitrateKbps
        if (lost > 0) {
          next = Math.max(300, Math.round(targetBitrateKbps * 0.5))
          stableWindows = 0
        } else if (nacks > 8) {
          // 重传放大：适度降码率，帧更小 -> 丢片更少、补齐更快
          next = Math.max(300, Math.round(targetBitrateKbps * 0.7))
          stableWindows = 0
        } else {
          stableWindows += 1
          if (stableWindows >= 2) {
            next = Math.min(maxBitrateKbps, Math.round(targetBitrateKbps * 1.5))
            stableWindows = 0
          }
        }
        if (next !== targetBitrateKbps) {
          targetBitrateKbps = next
          sendControl({ t: 'bitrate', kbps: next })
        }
      }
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

  async function readKeyframeStream(stream: ReadableStream<Uint8Array>) {
    const reader = stream.getReader()
    const parts: Uint8Array[] = []
    let total = 0
    try {
      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        if (value) {
          parts.push(value)
          total += value.byteLength
        }
      }
    } catch {
      return
    }
    if (total < KEYFRAME_HEADER) return
    const data = new Uint8Array(total)
    let offset = 0
    for (const part of parts) {
      data.set(part, offset)
      offset += part.byteLength
    }
    if (data[0] !== MSG_KEYFRAME) return
    const dv = new DataView(data.buffer, data.byteOffset, data.byteLength)
    const seq = dv.getUint32(1)
    const pts = Number(dv.getBigInt64(5))
    const length = dv.getUint32(13)
    if (length === 0 || KEYFRAME_HEADER + length > data.byteLength) return
    if (seq > lastFrameSeq) lastFrameSeq = seq
    queueWtKeyframe(seq, pts, data.subarray(KEYFRAME_HEADER, KEYFRAME_HEADER + length))
  }

  async function readKeyframeStreams() {
    if (!wt) return
    const reader = wt.incomingUnidirectionalStreams.getReader()
    try {
      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        if (value) void readKeyframeStream(value)
      }
    } catch {
      /* closed */
    }
  }

  function sweepNack() {
    const now = performance.now()
    for (const [seq, entry] of wtReassembly) {
      if (entry.received === entry.total) continue
      // 该帧已经通过可靠流/其他路径解码：冗余 datagram 副本直接丢弃
      if (entry.pts > 0 && entry.pts <= lastDecodedPts) {
        wtReassembly.delete(seq)
        continue
      }
      const age = now - entry.firstSeen
      if (age > NACK_TIMEOUT_MS) {
        // 参考链已断：丢掉这一帧，立刻要关键帧
        wtReassembly.delete(seq)
        dropped += 1
        lossFramesWindow += 1
        stats.value.dropped = dropped
        needKeyframe = true
        requestKeyframe()
        continue
      }
      const firstNackMs = entry.parities.size > 0 ? 60 : NACK_FIRST_MS
      if (age > firstNackMs && entry.nacks < MAX_NACK_ATTEMPTS) {
        const missing: number[] = []
        for (let i = 0; i < entry.total; i++) {
          if (!entry.parts[i]) missing.push(i)
        }
        if (missing.length) {
          entry.nacks += 1
          nackCountWindow += 1
          nackTotal += 1
          sendControl({ t: 'nack', seq, idx: missing })
        }
      }
    }
  }

  function xorInto(target: Uint8Array, source: Uint8Array) {
    for (let i = 0; i < source.length && i < target.length; i++) {
      target[i]! ^= source[i]!
    }
  }

  /** 尝试用校验片恢复每个块里的单丢片；返回该帧是否已完整。 */
  function tryRecover(entry: WtPart): boolean {
    for (const [block, parity] of entry.parities) {
      const startIndex = block * FEC_BLOCK
      const missing: number[] = []
      for (let offset = 0; offset < parity.count; offset++) {
        const index = startIndex + offset
        if (index < entry.total && !entry.parts[index]) missing.push(index)
      }
      if (missing.length !== 1 || entry.frameLen <= 0) continue
      const index = missing[0]!
      const recovered = new Uint8Array(parity.data)
      for (let offset = 0; offset < parity.count; offset++) {
        const other = startIndex + offset
        if (other === index) continue
        const part = entry.parts[other]
        if (part) xorInto(recovered, part)
      }
      const start = index * 1100
      const length = Math.max(0, Math.min(1100, entry.frameLen - start))
      entry.parts[index] = recovered.subarray(0, length)
      entry.received += 1
    }
    return entry.received === entry.total
  }

  function startNackSweep() {
    if (nackTimer !== null) return
    nackTimer = window.setInterval(sweepNack, NACK_SWEEP_MS)
  }

  function stopNackSweep() {
    if (nackTimer !== null) {
      window.clearInterval(nackTimer)
      nackTimer = null
    }
    wtReassembly.clear()
  }

  async function readDatagrams() {
    if (!wt) return
    const reader = wt.datagrams.readable.getReader()
    try {
      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        if (!value || value.byteLength < 1) continue

        const type = value[0]
        if (type === MSG_AUDIO) {
          if (!WT_AUDIO_ENABLED) continue
          if (value.byteLength <= WT_AUDIO_HEADER) continue
          const audioView = new DataView(value.buffer, value.byteOffset, value.byteLength)
          const seq = audioView.getUint32(1)
          if (seq === lastAudioSeq) continue
          lastAudioSeq = seq
          const ptsUs = Number(audioView.getBigInt64(5))
          if (!transportAudio.value) {
            transportAudio.value = true
            setTransportAudioActive(true)
          }
          getAudioPlayer().pushDirectPacket(value.subarray(WT_AUDIO_HEADER), ptsUs)
          continue
        }
        if (type === MSG_FEC) {
          if (value.byteLength <= WT_FEC_HEADER) continue
          const fv = new DataView(value.buffer, value.byteOffset, value.byteLength)
          const seq = fv.getUint32(1)
          if (seq <= lastDecodedSeq) continue
          const block = fv.getUint16(5)
          const count = fv.getUint8(7)
          const total = fv.getUint16(8)
          const frameLen = fv.getUint32(10)
          let entry = wtReassembly.get(seq)
          if (!entry) {
            entry = {
              total,
              parts: new Array(total),
              key: false,
              pts: 0,
              received: 0,
              firstSeen: performance.now(),
              nacks: 0,
              frameLen,
              parities: new Map(),
            }
            wtReassembly.set(seq, entry)
          }
          entry.parities.set(block, { count, data: value.subarray(WT_FEC_HEADER) })
          if (tryRecover(entry) && entry.pts > 0) {
            let length = 0
            for (const part of entry.parts) length += part?.length ?? 0
            const full = new Uint8Array(length)
            let offset = 0
            for (const part of entry.parts) {
              if (!part) continue
              full.set(part, offset)
              offset += part.length
            }
            wtReassembly.delete(seq)
            lastDecodedSeq = seq
            handleFrame(entry.key, entry.pts, full)
          }
          continue
        }
        if (type === MSG_CONTROL) {
          try {
            const message = JSON.parse(new TextDecoder().decode(value.subarray(1)))
            if (message?.t === 'maxbitrate' && Number(message.kbps) > 0) {
              maxBitrateKbps = Number(message.kbps)
              if (targetBitrateKbps === 0 || targetBitrateKbps > maxBitrateKbps) {
                targetBitrateKbps = maxBitrateKbps
              }
            }
          } catch {
            /* ignore */
          }
          continue
        }
        if (type !== MSG_VIDEO || value.byteLength <= WT_VIDEO_HEADER) continue

        const dv = new DataView(value.buffer, value.byteOffset, value.byteLength)
        const seq = dv.getUint32(1)
        const index = dv.getUint16(5)
        const total = dv.getUint16(7)
        const key = (dv.getUint8(9) & 0x01) === 0x01
        const frameLen = (dv.getUint8(10) << 16) | (dv.getUint8(11) << 8) | dv.getUint8(12)
        const pts = Number(dv.getBigInt64(13))
        const chunk = value.subarray(WT_VIDEO_HEADER)

        let entry = wtReassembly.get(seq)
        if (!entry) {
          entry = {
            total,
            parts: new Array(total),
            key,
            pts,
            received: 0,
            firstSeen: performance.now(),
            nacks: 0,
            frameLen,
            parities: new Map(),
          }
          wtReassembly.set(seq, entry)
        } else {
          entry.pts = entry.pts || pts
          entry.frameLen = frameLen
        }
        if (!entry.parts[index]) {
          entry.parts[index] = chunk
          entry.received += 1
        }
        if (tryRecover(entry)) {
          let length = 0
          for (const part of entry.parts) length += part?.length ?? 0
          const data = new Uint8Array(length)
          let offset = 0
          for (const part of entry.parts) {
            if (!part) continue
            data.set(part, offset)
            offset += part.length
          }
          wtReassembly.delete(seq)
          lastDecodedSeq = seq
          if (seq > lastFrameSeq) lastFrameSeq = seq
          queueWtFrame(seq, entry.pts, data)
        }
        if (wtReassembly.size > 64) {
          const oldest = wtReassembly.keys().next().value
          if (oldest !== undefined) wtReassembly.delete(oldest)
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
      startNackSweep()
      void readDatagrams()
      void readKeyframeStreams()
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
    stopNackSweep()
    resetMediaClock()
    lastAudioSeq = -1
    lastDecodedPts = -1
    lastDecodedSeq = -1
    waitKeyframeDrops = 0
    maxBitrateKbps = 0
    targetBitrateKbps = 0
    lossFramesWindow = 0
    nackCountWindow = 0
    nackTotal = 0
    lastLossFrames = 0
    lastDroppedFrames = 0
    stableWindows = 0
    transportAudio.value = false
    setTransportAudioActive(false)
    state.value = 'idle'
  }

  onUnmounted(disconnect)

  return { state, stats, transportAudio, connect, disconnect, requestKeyframe }
}
