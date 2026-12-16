"""绿屏修复调优：关键帧后 3 帧内不做 PTS 缺口判断。

不调优时，迟到关键帧被接受后 lastDecodedPts 回退，
紧接着的 P 帧 PTS 跳变会再次触发要关键帧，形成风暴
（实测 20 秒解了 76 个关键帧，带宽爆炸）。
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

p = os.path.join(ROOT, "web/src/composables/useH264Direct.ts")
s = open(p, encoding="utf-8").read()

if "framesAfterKey" in s:
    print("[SKIP] useH264Direct.ts（已调优）")
    sys.exit(0)

s = s.replace(
    "  let lastDecodedSeq = -1\n  let waitKeyframeDrops = 0",
    "  let lastDecodedSeq = -1\n  let framesAfterKey = 0\n  let waitKeyframeDrops = 0",
    1,
)

s = s.replace(
    """    if (!key && lastDecodedPts > 0 && pts > lastDecodedPts + 28000) {
      needKeyframe = true
      requestKeyframe()
      return
    }""",
    """    if (key) framesAfterKey = 0
    // 关键帧后先让 3 个 P 帧过去：迟到关键帧会把 lastDecodedPts 拉回去，
    // 立刻判缺口会反复请求关键帧。
    if (!key && framesAfterKey >= 3 && lastDecodedPts > 0 && pts > lastDecodedPts + 28000) {
      needKeyframe = true
      requestKeyframe()
      return
    }""",
    1,
)

s = s.replace(
    """      lastDecodedPts = pts
      bytesWindow += data.byteLength""",
    """      lastDecodedPts = pts
      if (!key) framesAfterKey += 1
      bytesWindow += data.byteLength""",
    1,
)

if "framesAfterKey" not in s or "framesAfterKey >= 3" not in s:
    sys.exit("[FAIL] 调优替换失败")

open(p, "w", encoding="utf-8", newline="\n").write(s)
print("[OK] 绿屏修复调优完成")
