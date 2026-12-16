"""诊断好网络下卡顿：基础缓冲可配置 + 等关键帧丢帧计数。

用法：
    python3 tools/one-kvm-custom/patch-direct-smooth-diag.py [仓库根目录]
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


patch("web/src/lib/mediaClock.ts", [
    (
        """/** 基础抖动缓冲（毫秒）；弱网时自动升高 */
export const DIRECT_AV_DELAY_MS = 60""",
        """/** 基础抖动缓冲（毫秒）；弱网时自动升高。可用 localStorage.h264BaseDelay 覆盖 */
function readBaseDelayMs(): number {
  try {
    const raw = localStorage.getItem('h264BaseDelay')
    if (raw !== null) {
      const value = Number.parseInt(raw, 10)
      if (Number.isFinite(value)) return Math.max(0, Math.min(150, value))
    }
  } catch {
    /* ignore */
  }
  return 0
}
export const DIRECT_AV_DELAY_MS = readBaseDelayMs()""",
    ),
], marker="h264BaseDelay")

patch("web/src/composables/useH264Direct.ts", [
    (
        """  let lastDecodedPts = -1
  let lastDecodedSeq = -1""",
        """  let lastDecodedPts = -1
  let lastDecodedSeq = -1
  let waitKeyframeDrops = 0""",
    ),
    (
        """    } else if (needKeyframe) {
      if (!key) return""",
        """    } else if (needKeyframe) {
      if (!key) {
        waitKeyframeDrops += 1
        return
      }""",
    ),
    (
        """    lossFramesWindow,
    nackTotal,""",
        """    lossFramesWindow,
    nackTotal,
    waitKeyframeDrops,""",
    ),
    (
        """    lastDecodedPts = -1
    lastDecodedSeq = -1""",
        """    lastDecodedPts = -1
    lastDecodedSeq = -1
    waitKeyframeDrops = 0""",
    ),
], marker="waitKeyframeDrops")

print("诊断补丁完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
