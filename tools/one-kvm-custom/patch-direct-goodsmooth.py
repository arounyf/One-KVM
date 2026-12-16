"""恢复好网络下的低延迟/流畅：基础 0 缓冲、直接绘制。

此前动态抖动缓冲在好网络也会因 P90 抖动涨到 60~75ms，且所有帧都排队，
体感变卡。改为：
- P90 抖动 >50ms 才升缓冲（原来 20ms）
- 帧晚到 >40ms 才 bump（原来 15ms）
- 当前缓冲为 0 时直接绘制，不再进 rAF 队列
好网络延迟回到未优化前；丢包时缓冲仍会自动升到 150ms。

用法：
    python3 tools/one-kvm-custom/patch-direct-goodsmooth.py [仓库根目录]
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
        """  const target = p90 > 20
    ? Math.max(DIRECT_AV_DELAY_MS, Math.min(MAX_DYNAMIC_DELAY_MS, p90 + 30))
    : DIRECT_AV_DELAY_MS""",
        """  const target = p90 > 50
    ? Math.max(DIRECT_AV_DELAY_MS, Math.min(MAX_DYNAMIC_DELAY_MS, p90 + 30))
    : DIRECT_AV_DELAY_MS""",
    ),
], marker="p90 > 50")

patch("web/src/composables/useH264Direct.ts", [
    (
        """    const offset = estimateOffsetMs()
    if (offset !== null) {
      const late = performance.now() - (ptsMs + offset)
      if (late > 15) bumpPlaybackDelay(late + 40)
    }
    frameQueue.push({ frame, ptsMs })""",
        """    const offset = estimateOffsetMs()
    if (offset !== null) {
      const late = performance.now() - (ptsMs + offset)
      if (late > 40) {
        bumpPlaybackDelay(late + 40)
      } else if (playbackDelayMs() === 0) {
        // 好网络：直接绘制，保持最低延迟
        paintFrame(frame)
        return
      }
    }
    frameQueue.push({ frame, ptsMs })""",
    ),
], marker="好网络：直接绘制")

print("好网络流畅性修复补丁完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
