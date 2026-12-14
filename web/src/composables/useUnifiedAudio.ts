// Manages audio playback across different video modes (MJPEG/WebSocket and H264/WebRTC)
// Provides a single interface for volume control and audio source switching

import { ref, watch } from 'vue'
import { getAudioPlayer } from './useAudioPlayer'

export type AudioMode = 'ws' | 'webrtc'

// 直连 WebTransport 自带音频通道时置 true，阻止再开 /api/ws/audio
let transportAudioActive = false
export function setTransportAudioActive(active: boolean) {
  if (active && !transportAudioActive) {
    // WT 已经带音频：断开可能已经连上的 /api/ws/audio，
    // 否则两路 Opus 会同时解码、抢占同一个 nextPlayTime 调度。
    getAudioPlayer().disconnect()
  }
  transportAudioActive = active
}

export function useUnifiedAudio() {
  const audioMode = ref<AudioMode>('ws')
  const volume = ref(0) // 0-1, default muted (browser autoplay policy)
  const muted = ref(false)
  const connected = ref(false)
  const playing = ref(false)
  const error = ref<string | null>(null)

  const wsPlayer = getAudioPlayer()
  let webrtcVideoElement: HTMLVideoElement | null = null


  /**
   * Set the WebRTC video element reference
   * This is needed to control WebRTC audio volume
   */
  function setWebRTCElement(el: HTMLVideoElement | null) {
    // Only update if element is provided (don't clear on null to preserve reference)
    if (el) {
      webrtcVideoElement = el
      el.volume = volume.value
      // 只有 WebRTC 音频模式才允许出声,避免和 WS 音频叠加
      const shouldMute = muted.value || volume.value === 0 || audioMode.value !== 'webrtc'
      el.muted = shouldMute
    }
  }

  /**
   * Switch audio mode between WebSocket and WebRTC
   * Automatically handles connection state
   */
  async function switchMode(mode: AudioMode) {
    if (mode === audioMode.value) return

    const wasConnected = connected.value
    const wasPlaying = playing.value

    if (audioMode.value === 'ws') {
      wsPlayer.disconnect()
    } else if (webrtcVideoElement) {
      // 离开 WebRTC:必须静音视频元素,否则旧的 WebRTC 音频会和 WS 音频同时出声
      webrtcVideoElement.muted = true
    }

    audioMode.value = mode

    if ((wasConnected || wasPlaying) && volume.value > 0) {
      await connect()
    }

    updateConnectionState()
  }

  /**
   * Set volume (0-1)
   * Applies to both WS and WebRTC audio
   */
  function setVolume(v: number) {
    const newVolume = Math.max(0, Math.min(1, v))
    volume.value = newVolume

    wsPlayer.setVolume(newVolume)

    // Sync to WebRTC video element
    if (webrtcVideoElement) {
      const shouldMute = muted.value || newVolume === 0 || audioMode.value !== 'webrtc'
      webrtcVideoElement.volume = newVolume
      webrtcVideoElement.muted = shouldMute
    }
  }

  /**
   * Set muted state
   */
  function setMuted(m: boolean) {
    muted.value = m

    if (audioMode.value === 'ws') {
      wsPlayer.setVolume(m ? 0 : volume.value)
    }

    // WebRTC video element
    if (webrtcVideoElement) {
      webrtcVideoElement.muted = m || volume.value === 0 || audioMode.value !== 'webrtc'
    }
  }

  /**
   * Toggle muted state
   */
  function toggleMute() {
    setMuted(!muted.value)
  }

  /**
   * Connect audio based on current mode
   */
  async function connect() {
    error.value = null

    if (audioMode.value === 'ws') {
      if (transportAudioActive) {
        connected.value = true
        playing.value = true
        return
      }
      try {
        await wsPlayer.connect()
        connected.value = wsPlayer.connected.value
        playing.value = wsPlayer.playing.value
      } catch (e) {
        error.value = e instanceof Error ? e.message : 'WS audio connect failed'
      }
    } else {
      // WebRTC audio is automatically connected via video track
      if (webrtcVideoElement) {
        webrtcVideoElement.muted = muted.value || volume.value === 0
        connected.value = true
        playing.value = !webrtcVideoElement.muted
      }
    }
  }

  /**
   * Disconnect audio
   */
  function disconnect() {
    if (audioMode.value === 'ws') {
      wsPlayer.disconnect()
    }

    // WebRTC audio: mute but don't disconnect (follows video element)
    if (webrtcVideoElement) {
      webrtcVideoElement.muted = true
    }

    connected.value = false
    playing.value = false
  }

  /**
   * Update connection state based on current mode
   */
  function updateConnectionState() {
    if (audioMode.value === 'ws') {
      connected.value = wsPlayer.connected.value
      playing.value = wsPlayer.playing.value
    } else {
      // WebRTC mode: check if video element has audio and is not muted
      connected.value = webrtcVideoElement !== null
      playing.value = webrtcVideoElement !== null && !webrtcVideoElement.muted
    }
  }

  watch(() => wsPlayer.connected.value, (newConnected) => {
    if (audioMode.value === 'ws') {
      connected.value = newConnected
    }
  })

  watch(() => wsPlayer.playing.value, (newPlaying) => {
    if (audioMode.value === 'ws') {
      playing.value = newPlaying
    }
  })

  watch(() => wsPlayer.error.value, (newError) => {
    if (audioMode.value === 'ws') {
      error.value = newError
    }
  })

  return {
    audioMode,
    volume,
    muted,
    connected,
    playing,
    error,

    setWebRTCElement,
    switchMode,
    setVolume,
    setMuted,
    toggleMute,
    connect,
    disconnect,
  }
}

// Singleton instance
let instance: ReturnType<typeof useUnifiedAudio> | null = null

/**
 * Get the singleton unified audio manager instance
 */
export function getUnifiedAudio() {
  if (!instance) {
    instance = useUnifiedAudio()
  }
  return instance
}
