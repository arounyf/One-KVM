"""修复切换视频模式时音频双通道(旧通道没关,声音叠在一起)。"""
import pathlib
import sys

ROOT = pathlib.Path.home() / "one-kvm"
p = ROOT / "web/src/composables/useUnifiedAudio.ts"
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


# 1) 设置元素:非 webrtc 模式强制静音
repl(
    """      webrtcVideoElement = el
      el.volume = volume.value
      const shouldMute = muted.value || volume.value === 0
      el.muted = shouldMute""",
    """      webrtcVideoElement = el
      el.volume = volume.value
      // 只有 WebRTC 音频模式才允许出声,避免和 WS 音频叠加
      const shouldMute = muted.value || volume.value === 0 || audioMode.value !== 'webrtc'
      el.muted = shouldMute""",
    "setWebRTCElement mute guard",
)

# 2) 切换模式:离开 WebRTC 时静音旧通道
repl(
    """    if (audioMode.value === 'ws') {
      wsPlayer.disconnect()
    }
    // WebRTC audio doesn't need manual disconnect, handled by video element""",
    """    if (audioMode.value === 'ws') {
      wsPlayer.disconnect()
    } else if (webrtcVideoElement) {
      // 离开 WebRTC:必须静音视频元素,否则旧的 WebRTC 音频会和 WS 音频同时出声
      webrtcVideoElement.muted = true
    }""",
    "switchMode mute old channel",
)

# 3) 音量/静音:同样只在 webrtc 模式解除静音
repl(
    """    // Sync to WebRTC video element
    if (webrtcVideoElement) {
      const shouldMute = muted.value || newVolume === 0
      webrtcVideoElement.volume = newVolume
      webrtcVideoElement.muted = shouldMute
    }""",
    """    // Sync to WebRTC video element
    if (webrtcVideoElement) {
      const shouldMute = muted.value || newVolume === 0 || audioMode.value !== 'webrtc'
      webrtcVideoElement.volume = newVolume
      webrtcVideoElement.muted = shouldMute
    }""",
    "setVolume mute guard",
)

repl(
    """    // WebRTC video element
    if (webrtcVideoElement) {
      webrtcVideoElement.muted = m || volume.value === 0
    }""",
    """    // WebRTC video element
    if (webrtcVideoElement) {
      webrtcVideoElement.muted = m || volume.value === 0 || audioMode.value !== 'webrtc'
    }""",
    "setMuted mute guard",
)

p.write_text(t)
print("done")
