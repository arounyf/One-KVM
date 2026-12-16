"""修复 H.264 直连模式没有声音（2026-12-03）。

两个叠加原因：
1. `connectWebRTCOnly` / `switchToWebRTC` 连接成功后无条件调用
   `unifiedAudio.switchMode('webrtc')`。直连模式没有 WebRTC 音轨，这行会把刚建立的
   `/api/ws/audio` 连上又立刻断开 —— 直连一直没声音，WebRTC 正常。
2. `useAudioPlayer.connect()` 在建 WebSocket 之前 `await audioContext.resume()`；
   浏览器自动播放策略下没有用户手势时该 Promise 会一直 pending，
   导致 WebSocket 根本建不起来（页面日志里完全没有 /api/ws/audio）。

改法：
- 连接成功后按 `useDirectH264` 分支：直连保持 'ws' 并确保连接；WebRTC 才切 'webrtc'
- resume() 改为不 await，WebSocket 先建，音频包到达时再 resume

用法：
    python3 tools/one-kvm-custom/patch-direct-audio-fix.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"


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


# 两个连接入口都要改
patch("web/src/views/ConsoleView.vue", [
    (
        """      videoLoading.value = false
      videoMode.value = codec
      unifiedAudio.switchMode('webrtc')""",
        """      videoLoading.value = false
      videoMode.value = codec
      if (useDirectH264.value) {
        // 直连没有 WebRTC 音轨，音频必须留在 /api/ws/audio
        await unifiedAudio.switchMode('ws')
        await unifiedAudio.connect()
      } else {
        await unifiedAudio.switchMode('webrtc')
      }""",
    ),
    (
        """      videoLoading.value = false

      unifiedAudio.switchMode('webrtc')""",
        """      videoLoading.value = false

      if (useDirectH264.value) {
        // 直连没有 WebRTC 音轨，音频必须留在 /api/ws/audio
        await unifiedAudio.switchMode('ws')
        await unifiedAudio.connect()
      } else {
        await unifiedAudio.switchMode('webrtc')
      }""",
    ),
], marker="直连没有 WebRTC 音轨")

patch("web/src/composables/useAudioPlayer.ts", [
    (
        """      // Resume AudioContext (browser autoplay policy)
      if (audioContext?.state === 'suspended') {
        await audioContext.resume()
      }""",
        """      // 不要 await resume()：没有用户手势时它会一直 pending，阻塞后面的 WebSocket 建立。
      // 音频包到达时 handleAudioPacket 还会再尝试 resume。
      if (audioContext?.state === 'suspended') {
        void audioContext.resume()
      }""",
    ),
], marker="不要 await resume()")

print("直连音频修复补丁完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
