"""Console 页面接入 H.264 直连(WebCodecs):私有地址自动走直连,失败回落 WebRTC。"""
import pathlib
import sys

p = pathlib.Path.home() / "one-kvm/web/src/views/ConsoleView.vue"
t = p.read_text()


def repl(old, new, label):
    global t
    if new in t:
        print(f"SKIP {label}")
        return
    if old not in t:
        print(f"FAIL {label}")
        sys.exit(1)
    t = t.replace(old, new, 1)
    print(f"OK   {label}")


repl(
    "import { useWebRTC } from '@/composables/useWebRTC'",
    "import { useWebRTC } from '@/composables/useWebRTC'\n"
    "import { useH264Direct, isWebCodecsAvailable, isPrivateOrOverlayHost } from '@/composables/useH264Direct'",
    "import",
)

repl(
    "const webrtcVideoRef = ref<HTMLVideoElement | null>(null)",
    """const webrtcVideoRef = ref<HTMLVideoElement | null>(null)
const h264CanvasRef = ref<HTMLCanvasElement | null>(null)
// auto: 私有/overlay 地址走直连;h264/webrtc 可手动强制
const directTransport = ref<'auto' | 'h264' | 'webrtc'>(
  ((typeof localStorage !== 'undefined' ? localStorage.getItem('videoTransport') : null) as
    | 'auto'
    | 'h264'
    | 'webrtc'
    | null) || 'auto',
)
const useDirectH264 = computed(
  () =>
    videoMode.value !== 'mjpeg' &&
    isWebCodecsAvailable() &&
    (directTransport.value === 'h264' ||
      (directTransport.value === 'auto' && isPrivateOrOverlayHost())),
)
const h264Direct = useH264Direct(h264CanvasRef)""",
    "refs + composable",
)

repl(
    "} = useVideoScaling({ rotation: videoRotation })",
    """} = useVideoScaling({ rotation: videoRotation })

// H.264 直连:把解码尺寸同步给缩放逻辑;失败时自动回落 WebRTC
watch(
  () => [h264Direct.stats.value.width, h264Direct.stats.value.height, h264Direct.state.value],
  ([width, height, state]) => {
    if (width > 0 && height > 0) {
      videoSourceSize.value = { width, height }
    }
    if (state === 'connected') {
      videoLoading.value = false
      videoError.value = false
    }
    if (state === 'failed' && useDirectH264.value) {
      console.warn('[h264-direct] failed, falling back to WebRTC')
      directTransport.value = 'webrtc'
      void connectWebRTCSerial('h264-direct-fallback')
    }
  },
)""",
    "size sync + fallback",
)

repl(
    """  if (videoMode.value !== 'mjpeg') {
    if (webrtc.isConnecting.value) return 'connecting'
    if (webrtc.isConnected.value) return 'connected'
  }""",
    """  if (videoMode.value !== 'mjpeg') {
    if (useDirectH264.value) {
      if (h264Direct.state.value === 'connected') return 'connected'
      if (h264Direct.state.value === 'failed') return 'error'
      return 'connecting'
    }
    if (webrtc.isConnecting.value) return 'connecting'
    if (webrtc.isConnected.value) return 'connected'
  }""",
    "videoStatus",
)

repl(
    """    if (videoMode.value === 'mjpeg') {
      videoDebugLog('Discarding WebRTC connect after mode changed to MJPEG', { reason })
      return false
    }
    return webrtc.connect()""",
    """    if (videoMode.value === 'mjpeg') {
      videoDebugLog('Discarding WebRTC connect after mode changed to MJPEG', { reason })
      return false
    }
    if (useDirectH264.value) {
      videoDebugLog('Connecting via direct H.264 (WebCodecs)', { reason })
      h264Direct.connect()
      return true
    }
    return webrtc.connect()""",
    "connect",
)

repl(
    """async function stopWebRTCClientActivity() {
  cancelWebRTCRecovery()
  if (webrtcReconnectTimeout) {
    clearTimeout(webrtcReconnectTimeout)
    webrtcReconnectTimeout = null
  }
  await webrtc.disconnect()
}""",
    """async function stopWebRTCClientActivity() {
  cancelWebRTCRecovery()
  if (webrtcReconnectTimeout) {
    clearTimeout(webrtcReconnectTimeout)
    webrtcReconnectTimeout = null
  }
  h264Direct.disconnect()
  await webrtc.disconnect()
}""",
    "disconnect",
)

repl(
    """                <video
                  v-show="videoMode !== 'mjpeg'"
                  ref="webrtcVideoRef\"""",
    """                <canvas
                  v-show="videoMode !== 'mjpeg' && useDirectH264"
                  ref="h264CanvasRef"
                  class="size-full object-contain pointer-events-none select-none"
                ></canvas>
                <video
                  v-show="videoMode !== 'mjpeg' && !useDirectH264"
                  ref="webrtcVideoRef\"""",
    "template canvas",
)

p.write_text(t)
print("done")
