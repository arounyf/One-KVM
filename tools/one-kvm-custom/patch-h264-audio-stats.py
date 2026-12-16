"""直连 H.264:接音频(复用 /api/ws/audio)、补 fps/码率统计、降低解码队列延迟。"""
import pathlib
import sys

ROOT = pathlib.Path.home() / "one-kvm"


def patch(rel, old, new, label):
    p = ROOT / rel
    t = p.read_text()
    if new in t:
        print(f"SKIP {label}")
        return
    if old not in t:
        print(f"FAIL {label}")
        sys.exit(1)
    p.write_text(t.replace(old, new, 1))
    print(f"OK   {label}")


# 1) 统计:fps 回填 backendFps
patch(
    "web/src/views/ConsoleView.vue",
    """    if (state === 'failed' && useDirectH264.value) {""",
    """    if (state === 'failed' && useDirectH264.value) {""",
    "noop",
)

p = ROOT / "web/src/views/ConsoleView.vue"
t = p.read_text()
if "h264Direct.stats.value.fps, (fps)" not in t:
    anchor = """    if (state === 'failed' && useDirectH264.value) {
      console.warn('[h264-direct] failed, falling back to WebRTC')
      directTransport.value = 'webrtc'
      void connectWebRTCSerial('h264-direct-fallback')
    }
  },
)"""
    add = anchor + """

watch(
  () => h264Direct.stats.value.fps,
  (fps) => {
    if (useDirectH264.value) backendFps.value = fps
  },
)"""
    if anchor not in t:
        print("FAIL fps watch anchor")
        sys.exit(1)
    t = t.replace(anchor, add, 1)
    p.write_text(t)
    print("OK   fps watch")
else:
    print("SKIP fps watch")

# 2) 格式标注 + 码率
patch(
    "web/src/views/ConsoleView.vue",
    "  const outputFmt = videoMode.value === 'mjpeg' ? 'MJPEG' : `${videoMode.value.toUpperCase()} (WebRTC)`",
    "  const outputFmt = videoMode.value === 'mjpeg' ? 'MJPEG' : useDirectH264.value ? 'H264 (Direct)' : `${videoMode.value.toUpperCase()} (WebRTC)`",
    "format label",
)

patch(
    "web/src/views/ConsoleView.vue",
    """    { label: t('statusCard.fpsActual'), value: actualFpsValue, status: actualStatus },
  ]

  return details""",
    """    { label: t('statusCard.fpsActual'), value: actualFpsValue, status: actualStatus },
  ]

  if (useDirectH264.value) {
    details.push({ label: 'Bitrate', value: `${h264Direct.stats.value.kbps} kbps` })
  }

  return details""",
    "bitrate detail",
)

# 3) 直连时音频走 ws(Opus)
patch(
    "web/src/views/ConsoleView.vue",
    """    if (useDirectH264.value) {
      videoDebugLog('Connecting via direct H.264 (WebCodecs)', { reason })
      h264Direct.connect()
      return true
    }""",
    """    if (useDirectH264.value) {
      videoDebugLog('Connecting via direct H.264 (WebCodecs)', { reason })
      h264Direct.connect()
      // 直连没有 WebRTC 音频轨道,音频走 /api/ws/audio(Opus)
      await unifiedAudio.switchMode('ws')
      await unifiedAudio.connect()
      return true
    }""",
    "audio wiring",
)

# 4) 解码队列阈值 6 -> 3(约 50ms@60fps)
patch(
    "web/src/composables/useH264Direct.ts",
    "    if (dec.decodeQueueSize > 6 && !key) {",
    "    if (dec.decodeQueueSize > 3 && !key) {",
    "decode queue threshold",
)

print("done")
