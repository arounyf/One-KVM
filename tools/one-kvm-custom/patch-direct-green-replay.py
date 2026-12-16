"""修复缓冲重排后的启动卡顿：补解缓冲帧时不要触发 decodeQueueSize 限流。

实测：首帧 842ms 出现，之后 1.96 秒无输出。缓冲区补解到第 4 帧时，
`dec.decodeQueueSize > 3` 触发 needKeyframe，停止解码；下一个关键帧约 2 秒后才到，
表现为画面卡住 1-2 秒再动。

修复：补解期间（以及补解后 1 秒内）跳过队列限流。
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

p = os.path.join(ROOT, "web/src/composables/useH264Direct.ts")
s = open(p, encoding="utf-8").read()

if "replayingFrames" in s:
    print("[SKIP] useH264Direct.ts（已打过）")
    sys.exit(0)

s = s.replace(
    "  const pendingFrames: Array<{ seq: number; pts: number; data: Uint8Array }> = []\n",
    "  const pendingFrames: Array<{ seq: number; pts: number; data: Uint8Array }> = []\n"
    "  let replayingFrames = false\n  let lastReplayAt = 0\n",
    1,
)

s = s.replace(
    """  function drainPendingFrames() {
    pendingFrames.sort((a, b) => a.seq - b.seq)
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
    }""",
    """  function drainPendingFrames() {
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
    }""",
    1,
)

s = s.replace(
    """    const dec = decoder!
    if (dec.decodeQueueSize > 3 && !key) {""",
    """    const dec = decoder!
    // 补解缓冲帧时队列会短暂变大，不能触发限流，否则会卡到下个关键帧
    if (
      !replayingFrames &&
      performance.now() - lastReplayAt > 1000 &&
      dec.decodeQueueSize > 3 &&
      !key
    ) {""",
    1,
)

for marker in ("replayingFrames", "lastReplayAt", "补解缓冲帧时"):
    if marker not in s:
        sys.exit(f"[FAIL] 缺少 {marker}")

open(p, "w", encoding="utf-8", newline="\n").write(s)
print("[OK] 补解期间跳过队列限流")
