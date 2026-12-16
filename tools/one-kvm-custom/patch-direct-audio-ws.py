"""直连 H.264 默认改用 /api/ws/audio（可靠、有序），不再用 WT datagram 音频。

实测（12 秒 BufferSource 调度）：
- WT 音频：558 个源，平均间隔 20ms，但 14 次异常（-9ms~121ms），听感卡顿。
  datagram 丢包/抖动后没有 PLC，也没有重传。
- WS 音频：560 个源，间隔全部 20.0ms，0 次异常。

保留 WT 音频作为实验项：localStorage.h264WtAudio=1 时启用。
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

p = os.path.join(ROOT, "web/src/composables/useH264Direct.ts")
s = open(p, encoding="utf-8").read()

if "WT_AUDIO_ENABLED" in s:
    print("[SKIP] useH264Direct.ts（已打过）")
    sys.exit(0)

anchor = "export function useH264Direct(canvasRef: Ref<HTMLCanvasElement | null>) {"
decl = """// 默认不用 WebTransport 音频：datagram 丢包后没有 PLC，实测会卡顿。
// 需要对比时 localStorage.h264WtAudio=1。
const WT_AUDIO_ENABLED = (() => {
  try {
    return localStorage.getItem('h264WtAudio') === '1'
  } catch {
    return false
  }
})()

"""
if s.count(anchor) != 1:
    sys.exit(f"[FAIL] anchor 匹配 {s.count(anchor)} 次")
s = s.replace(anchor, decl + anchor, 1)

old = """        if (type === MSG_AUDIO) {
          if (value.byteLength <= WT_AUDIO_HEADER) continue"""
new = """        if (type === MSG_AUDIO) {
          if (!WT_AUDIO_ENABLED) continue
          if (value.byteLength <= WT_AUDIO_HEADER) continue"""
if s.count(old) != 1:
    sys.exit(f"[FAIL] MSG_AUDIO 匹配 {s.count(old)} 次")
s = s.replace(old, new, 1)

open(p, "w", encoding="utf-8", newline="\n").write(s)
print("[OK] 直连音频默认走 WS，WT 音频改为 h264WtAudio=1 实验项")
