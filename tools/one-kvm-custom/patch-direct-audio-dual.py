"""直连 H.264 音频卡顿：WT 音频和 /api/ws/audio 同时播放。

页面进入直连时 `ensureDirectAudio()` 先连了 WS 音频；
随后 WebTransport 自带音频包到达，`setTransportAudioActive(true)` 只是阻止
“以后”再连 WS，并没有断开已经连上的 WS。
两路 Opus（各 50 包/秒）同时解码、共享同一个 nextPlayTime 调度，
造成重叠、跳变和卡顿（实测 12 秒起了 1137 个 BufferSource，约 95/秒）。

修复：WT 音频激活时立刻断开 WS 音频。
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

p = os.path.join(ROOT, "web/src/composables/useUnifiedAudio.ts")
s = open(p, encoding="utf-8").read()

if "getAudioPlayer().disconnect()" in s:
    print("[SKIP] useUnifiedAudio.ts（已打过）")
    sys.exit(0)

old = """export function setTransportAudioActive(active: boolean) {
  transportAudioActive = active
}"""
new = """export function setTransportAudioActive(active: boolean) {
  if (active && !transportAudioActive) {
    // WT 已经带音频：断开可能已经连上的 /api/ws/audio，
    // 否则两路 Opus 会同时解码、抢占同一个 nextPlayTime 调度。
    getAudioPlayer().disconnect()
  }
  transportAudioActive = active
}"""
if s.count(old) != 1:
    sys.exit(f"[FAIL] 匹配 {s.count(old)} 次")
open(p, "w", encoding="utf-8", newline="\n").write(s.replace(old, new, 1))
print("[OK] WT 音频激活时断开 WS 音频")
