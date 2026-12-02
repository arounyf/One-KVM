import { ref, watch } from 'vue'
import { OpusDecoder } from 'opus-decoder'
import { buildWsUrl } from '@/types/websocket'
import { DIRECT_AV_DELAY_MS, estimateOffsetMs, noteTimestamp } from '@/lib/mediaClock'


export function useAudioPlayer() {
  const connected = ref(false)
  const playing = ref(false)
  const volume = ref(0) // Default to 0, user must adjust to enable audio (browser autoplay policy)
  const error = ref<string | null>(null)

  let ws: WebSocket | null = null
  let audioContext: AudioContext | null = null
  let gainNode: GainNode | null = null
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  let decoder: any = null
  let nextPlayTime = 0
  let isConnecting = false // Prevent concurrent connection attempts
  let reconnectTimer: number | null = null
  let shouldReconnect = false

  function clearReconnectTimer() {
    if (reconnectTimer !== null) {
      clearTimeout(reconnectTimer)
      reconnectTimer = null
    }
  }

  function scheduleReconnect() {
    if (!shouldReconnect || volume.value <= 0 || reconnectTimer !== null) {
      return
    }

    reconnectTimer = window.setTimeout(() => {
      reconnectTimer = null
      if (!shouldReconnect || volume.value <= 0) {
        return
      }
      connect().catch(() => {
        scheduleReconnect()
      })
    }, 1000)
  }

  async function initDecoder() {
    const opusDecoder = new OpusDecoder({
      channels: 2,
      sampleRate: 48000,
    })
    await opusDecoder.ready
    decoder = opusDecoder
  }

  function initAudioContext() {
    audioContext = new AudioContext({ sampleRate: 48000 })
    gainNode = audioContext.createGain()
    gainNode.connect(audioContext.destination)
    updateVolume()
  }

  let directReady: Promise<void> | null = null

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
    shouldReconnect = true

    // Prevent concurrent connection attempts (critical fix for multiple WS connections)
    if (isConnecting) {
      return
    }

    if (ws) {
      if (ws.readyState === WebSocket.OPEN) {
        return
      }
      if (ws.readyState === WebSocket.CONNECTING) {
        return
      }
      // CLOSING or CLOSED - close and reconnect
      ws.close()
      ws = null
    }

    isConnecting = true
    clearReconnectTimer()

    try {
      if (!decoder) await initDecoder()
      if (!audioContext) initAudioContext()

      // 不要 await resume()：没有用户手势时它会一直 pending，阻塞后面的 WebSocket 建立。
      // 音频包到达时 handleAudioPacket 还会再尝试 resume。
      if (audioContext?.state === 'suspended') {
        void audioContext.resume()
      }

      const url = buildWsUrl('/api/ws/audio')

      ws = new WebSocket(url)
      ws.binaryType = 'arraybuffer'

      ws.onopen = () => {
        isConnecting = false
        connected.value = true
        playing.value = true
        error.value = null
        clearReconnectTimer()
        nextPlayTime = audioContext!.currentTime
      }

      ws.onmessage = (event) => {
        if (event.data instanceof ArrayBuffer) {
          handleAudioPacket(event.data)
        }
      }

      ws.onclose = () => {
        isConnecting = false
        ws = null
        connected.value = false
        playing.value = false
        scheduleReconnect()
      }

      ws.onerror = () => {
        isConnecting = false
        error.value = 'WebSocket connection failed'
      }
    } catch (e) {
      isConnecting = false
      error.value = e instanceof Error ? e.message : 'Failed to initialize audio'
      scheduleReconnect()
    }
  }

  function disconnect() {
    shouldReconnect = false
    clearReconnectTimer()
    if (ws) {
      ws.close()
      ws = null
    }
    connected.value = false
    playing.value = false
  }

  // Handle audio packet
  function handleAudioPacket(buffer: ArrayBuffer) {
    if (!decoder || !audioContext || !gainNode) {
      return
    }
    if (audioContext.state !== 'running') {
      audioContext.resume()
    }

    try {
      // Parse Opus data (skip 15 bytes header)
      const opusData = new Uint8Array(buffer, 15)

      // Decode Opus -> PCM
      const decoded = decoder.decodeFrame(opusData)
      if (!decoded || !decoded.channelData || decoded.channelData.length === 0) {
        return
      }

      const samplesPerChannel = decoded.samplesDecoded
      const channels = decoded.channelData.length

      const audioBuffer = audioContext.createBuffer(
        channels,
        samplesPerChannel,
        48000
      )

      for (let ch = 0; ch < channels; ch++) {
        const channelData = audioBuffer.getChannelData(ch)
        const sourceData = decoded.channelData[ch]
        if (sourceData) {
          channelData.set(sourceData)
        }
      }

      const source = audioContext.createBufferSource()
      source.buffer = audioBuffer
      source.connect(gainNode)

      const now = audioContext.currentTime
      const scheduledAhead = nextPlayTime - now

      if (nextPlayTime < now) {
        nextPlayTime = now + 0.02 // Start 20ms ahead
      }

      if (scheduledAhead > 0.5) {
        nextPlayTime = now + 0.05 // Keep 50ms buffer
      }

      source.start(nextPlayTime)
      nextPlayTime += audioBuffer.duration
    } catch {
    }
  }

  function updateVolume() {
    if (gainNode) {
      gainNode.gain.value = volume.value
    }
  }

  function setVolume(v: number) {
    volume.value = Math.max(0, Math.min(1, v))
    updateVolume()
    if (volume.value <= 0) {
      clearReconnectTimer()
    } else if (shouldReconnect && !connected.value && !isConnecting) {
      scheduleReconnect()
    }
  }

  watch(volume, updateVolume)

  return {
    connected,
    playing,
    volume,
    error,
    connect,
    disconnect,
    setVolume,
    pushDirectPacket,
  }
}

// Singleton export
let instance: ReturnType<typeof useAudioPlayer> | null = null

export function getAudioPlayer() {
  if (!instance) {
    instance = useAudioPlayer()
  }
  return instance
}
