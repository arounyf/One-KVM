/**
 * 共享媒体时钟：把服务端 PTS 映射到浏览器 performance.now() 时间轴。
 *
 * 视频和音频使用同一个服务端时钟，因此两者只要用同一个 offset，
 * 再叠加同一个抖动缓冲，就能保持音画同步。
 */

const WINDOW_MS = 15000
const MIN_SAMPLES = 5

/** 音视频统一的目标抖动缓冲（毫秒） */
export const DIRECT_AV_DELAY_MS = 60

type Sample = { at: number; delta: number }
let samples: Sample[] = []

export function noteTimestamp(ptsMs: number, at: number = performance.now()) {
  if (!Number.isFinite(ptsMs) || ptsMs <= 0) return
  samples.push({ at, delta: at - ptsMs })
  const cutoff = at - WINDOW_MS
  while (samples.length > 0 && samples[0]!.at < cutoff) samples.shift()
}

/** 最近窗口内的最小到达偏差 ≈ 真实时钟偏移（抵消网络/编码抖动）。 */
export function estimateOffsetMs(): number | null {
  if (samples.length < MIN_SAMPLES) return null
  let min = Number.POSITIVE_INFINITY
  for (const sample of samples) {
    if (sample.delta < min) min = sample.delta
  }
  return Number.isFinite(min) ? min : null
}

export function resetMediaClock() {
  samples = []
}
