"""直连弱网阶段 2.3：自适应抖动缓冲。

实测：20% 丢包时 decode 仍 ~60/s，但 draw 只有 ~35fps —— 帧没丢，是成批晚到，
固定 60ms 的播放缓冲不够，晚到帧被主动丢弃。

改法：
- `mediaClock.ts` 统计最近 3 秒的到达抖动（lateness 的 P90）
- 播放延迟在 60ms 基础上自适应升高（最高 150ms），丢包结束后按每帧 1ms 回落
- 视频绘制和音频调度使用同一个 `playbackDelayMs()`，保持音画同步

用法：
    python3 tools/one-kvm-custom/patch-direct-jitter.py [仓库根目录]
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
        """/** 音视频统一的目标抖动缓冲（毫秒） */
export const DIRECT_AV_DELAY_MS = 60""",
        """/** 基础抖动缓冲（毫秒）；弱网时自动升高 */
export const DIRECT_AV_DELAY_MS = 60
const MAX_DYNAMIC_DELAY_MS = 150
let dynamicDelayMs = DIRECT_AV_DELAY_MS

/** 当前播放缓冲（视频和音频必须用同一个值） */
export function playbackDelayMs(): number {
  return dynamicDelayMs
}

function updateDelay(now: number) {
  const cutoff = now - 3000
  let min = Number.POSITIVE_INFINITY
  let count = 0
  for (const sample of samples) {
    if (sample.at < cutoff) continue
    count += 1
    if (sample.delta < min) min = sample.delta
  }
  if (count < 10 || !Number.isFinite(min)) return

  const lateness: number[] = []
  for (const sample of samples) {
    if (sample.at >= cutoff) lateness.push(sample.delta - min)
  }
  lateness.sort((a, b) => a - b)
  const p90 = lateness[Math.floor(lateness.length * 0.9)] ?? 0
  const target = Math.max(DIRECT_AV_DELAY_MS, Math.min(MAX_DYNAMIC_DELAY_MS, p90 + 30))
  if (target > dynamicDelayMs) {
    dynamicDelayMs = target
  } else {
    dynamicDelayMs = Math.max(DIRECT_AV_DELAY_MS, dynamicDelayMs - 1)
  }
}""",
    ),
    (
        """  samples.push({ at, delta: at - ptsMs })
  const cutoff = at - WINDOW_MS
  while (samples.length > 0 && samples[0]!.at < cutoff) samples.shift()""",
        """  samples.push({ at, delta: at - ptsMs })
  const cutoff = at - WINDOW_MS
  while (samples.length > 0 && samples[0]!.at < cutoff) samples.shift()
  updateDelay(at)""",
    ),
    (
        """export function resetMediaClock() {
  samples = []
}""",
        """export function resetMediaClock() {
  samples = []
  dynamicDelayMs = DIRECT_AV_DELAY_MS
}""",
    ),
], marker="playbackDelayMs")

patch("web/src/composables/useH264Direct.ts", [
    (
        "import { DIRECT_AV_DELAY_MS, estimateOffsetMs, noteTimestamp, resetMediaClock } from '@/lib/mediaClock'",
        "import { estimateOffsetMs, noteTimestamp, playbackDelayMs, resetMediaClock } from '@/lib/mediaClock'",
    ),
    (
        """    lossFramesWindow,
    nackTotal,""",
        """    lossFramesWindow,
    nackTotal,
    playbackDelayMs: playbackDelayMs(),""",
    ),
    (
        "      if (head.ptsMs + offset + DIRECT_AV_DELAY_MS <= now + 2) {",
        "      if (head.ptsMs + offset + playbackDelayMs() <= now + 2) {",
    ),
], marker="playbackDelayMs()")

patch("web/src/composables/useAudioPlayer.ts", [
    (
        "import { DIRECT_AV_DELAY_MS, estimateOffsetMs, noteTimestamp } from '@/lib/mediaClock'",
        "import { estimateOffsetMs, noteTimestamp, playbackDelayMs } from '@/lib/mediaClock'",
    ),
    (
        "          const delayMs = ptsMs + offset + DIRECT_AV_DELAY_MS - performance.now()",
        "          const delayMs = ptsMs + offset + playbackDelayMs() - performance.now()",
    ),
], marker="playbackDelayMs()")

print("自适应抖动缓冲（阶段 2.3）补丁完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
